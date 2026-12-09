from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.core.config import settings

if TYPE_CHECKING:
    from pathlib import Path

ALLOWED_QUERY_NAMES: frozenset[str] = frozenset(
    {
        "samples",
        "sampling_intentions",
        "microorganisms",
        "extracts",
        "dereplications",
    }
)

_IRI_RE = re.compile(r'^https?://[^\s<>"{}|\\^`;]+$')
_ORCID_RE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")
_DRAFT_LINE = (
    "FILTER NOT EXISTS { ?np npx:hasNanopubType npx:DraftNanopub . } # {{DRAFT_FILTER}}"
)


def escape_sparql_iri(uri: str) -> str:
    """Validate an HTTP(S) IRI and wrap it safely in angle brackets for SPARQL."""
    if not isinstance(uri, str):
        raise ValueError("IRI must be a string")
    cleaned = uri.strip()
    if not cleaned or not _IRI_RE.match(cleaned):
        raise ValueError(f"Invalid or unsafe SPARQL IRI: {uri!r}")
    return f"<{cleaned}>"


def escape_sparql_literal(value: str) -> str:
    """Escape a Python string into a safe SPARQL double-quoted literal."""
    if not isinstance(value, str):
        raise ValueError("Literal value must be a string")
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def normalize_orcid(value: str) -> tuple[str, str]:
    """Validate an ORCID iD or URL and return (bare_orcid, https_orcid_url)."""
    if not isinstance(value, str):
        raise ValueError("ORCID must be a string")
    cleaned = value.strip()
    for prefix in ("https://orcid.org/", "http://orcid.org/"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
            break
    cleaned = cleaned.upper()
    if not _ORCID_RE.match(cleaned):
        raise ValueError(f"Invalid ORCID identifier: {value!r}")
    return cleaned, f"https://orcid.org/{cleaned}"


def validate_year(year: int | str) -> int:
    """Validate a 4-digit year integer in [1900, 2100]."""
    if isinstance(year, bool):
        raise ValueError(f"Invalid year: {year!r}")
    try:
        parsed = int(year)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid year: {year!r}") from exc
    if not (1900 <= parsed <= 2100):
        raise ValueError(f"Year out of valid range [1900, 2100]: {parsed}")
    return parsed


def validate_limit(limit: int | str | None) -> int | None:
    """Validate an optional positive SPARQL LIMIT in [1, 10000]."""
    if limit is None:
        return None
    if isinstance(limit, bool):
        raise ValueError(f"Invalid limit: {limit!r}")
    try:
        parsed = int(limit)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid limit: {limit!r}") from exc
    if not (1 <= parsed <= 10000):
        raise ValueError(f"Limit out of valid range [1, 10000]: {parsed}")
    return parsed


@dataclass(frozen=True)
class SparqlFilterParams:
    """Validated query parameters injected safely into standalone .rq templates."""

    year_min: int | None = None
    year_max: int | None = None
    ecosystem_uri: str | None = None
    material_uri: str | None = None
    orcid: str | None = None
    taxon_uri: str | None = None
    compound_uri: str | None = None
    search: str | None = None
    include_drafts: bool = False
    limit: int | None = None


def load_sparql_template(
    query_name: str,
    sparql_dir: Path | None = None,
) -> str:
    """Read a standalone .rq SPARQL query template from disk."""
    if query_name not in ALLOWED_QUERY_NAMES:
        raise ValueError(
            f"Unknown SPARQL query {query_name!r}; expected one of {sorted(ALLOWED_QUERY_NAMES)}"
        )
    base_dir = sparql_dir or settings.sparql_dir
    rq_path = base_dir / f"{query_name}.rq"
    if not rq_path.is_file():
        raise FileNotFoundError(f"SPARQL query file not found: {rq_path}")
    return rq_path.read_text(encoding="utf-8")


def build_sparql_query(
    query_name: str,
    params: SparqlFilterParams | None = None,
    sparql_dir: Path | None = None,
) -> str:
    """Render a standalone .rq query with safe parameterized SPARQL filters."""
    raw = load_sparql_template(query_name, sparql_dir=sparql_dir)
    p = params or SparqlFilterParams()

    if p.include_drafts:
        rendered = raw.replace(_DRAFT_LINE, "# Draft nanopublications included")
    else:
        rendered = raw.replace(
            _DRAFT_LINE,
            "FILTER NOT EXISTS { ?np npx:hasNanopubType npx:DraftNanopub . }",
        )

    filters: list[str] = []

    if p.orcid:
        _, orcid_url = normalize_orcid(p.orcid)
        orcid_iri = escape_sparql_iri(orcid_url)
        filters.append(
            f"FILTER(?creator = {orcid_iri} || COALESCE(?attributed_to = {orcid_iri}, false))"
        )

    if p.ecosystem_uri:
        eco_iri = escape_sparql_iri(p.ecosystem_uri)
        filters.append(f"FILTER(?ecosystem = {eco_iri})")

    if p.material_uri:
        mat_iri = escape_sparql_iri(p.material_uri)
        filters.append(f"FILTER(?material = {mat_iri})")

    if p.taxon_uri:
        taxon_iri = escape_sparql_iri(p.taxon_uri)
        filters.append(f"FILTER(?taxon = {taxon_iri})")

    if p.compound_uri:
        compound_iri = escape_sparql_iri(p.compound_uri)
        filters.append(f"FILTER(?compound_iri = {compound_iri})")

    year_expr = {
        "samples": "?timepoint",
        "sampling_intentions": "COALESCE(?start_time, ?created)",
    }.get(query_name, "?created")

    if p.year_min is not None:
        ymin = validate_year(p.year_min)
        filters.append(
            f"FILTER(BOUND({year_expr}) && xsd:integer(SUBSTR(STR({year_expr}), 1, 4)) >= {ymin})"
        )

    if p.year_max is not None:
        ymax = validate_year(p.year_max)
        filters.append(
            f"FILTER(BOUND({year_expr}) && xsd:integer(SUBSTR(STR({year_expr}), 1, 4)) <= {ymax})"
        )

    if p.search and p.search.strip():
        lit = escape_sparql_literal(p.search.strip())
        filters.append(
            "FILTER("
            f'CONTAINS(LCASE(COALESCE(STR(?label), "")), LCASE({lit})) || '
            f'CONTAINS(LCASE(COALESCE(STR(?comment), "")), LCASE({lit}))'
            ")"
        )

    filter_block = (
        "\n    ".join(filters) if filters else "# No additional filters applied"
    )
    rendered = rendered.replace("# {{FILTERS}}", filter_block)

    validated_limit = validate_limit(p.limit)
    limit_clause = f"LIMIT {validated_limit}" if validated_limit is not None else ""
    rendered = rendered.replace("# {{LIMIT}}", limit_clause)

    return rendered.strip() + "\n"
