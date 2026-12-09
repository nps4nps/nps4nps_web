from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.db.sqlite_store import NanopubStore
from app.services.formatting_services import parse_iso_coordinates, parse_label
from app.services.query_service import nanopub_query
from app.services.sparql_loader import (
    SparqlFilterParams,
    build_sparql_query,
    normalize_orcid,
)

logger = logging.getLogger(__name__)

QueryRunner = Callable[[str, str], dict[str, Any]]

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CHEBI_RE = re.compile(r"CHEBI_(\d+)")
_WIKIDATA_RE = re.compile(r"/(Q\d+)$")
_PUBCHEM_CID_RE = re.compile(r"pubchem\.ncbi\.nlm\.nih\.gov/compound/(\d+)")
_MSI_LEVEL_RE = re.compile(r"annotationLevel(\d+)CAWG")
_GEONAMES_ID_RE = re.compile(r"geonames\.org/(\d+)/?")
_YEAR_RE = re.compile(r"^(\d{4})")
_GENERIC_COMPOUND_LABELS = frozenset(
    {
        "siderophore",
        "dipeptide",
        "diketopiperazine",
        "2,5-diketopiperazines",
        "natural product",
        "secondary metabolite",
        "alkaloid",
        "peptide",
    }
)


@dataclass
class SyncReport:
    """Summary returned after syncing Nanopublications into SQLite."""

    synced_at: str
    endpoint: str
    db_path: str
    dry_run: bool
    include_drafts: bool
    counts: dict[str, int]
    diagnostics: dict[str, Any]


def _val(binding: dict[str, Any], key: str) -> str | None:
    entry = binding.get(key)
    if not isinstance(entry, dict):
        return None
    val = entry.get("value")
    if val is None:
        return None
    cleaned = str(val).strip()
    return cleaned if cleaned else None


def _strip_html(text: str | None) -> str | None:
    if not text:
        return None
    return _HTML_TAG_RE.sub("", text).strip()


def _split_term_label(
    raw: str | None, fallback_uri: str | None = None
) -> tuple[str | None, str | None]:
    if raw:
        cleaned = _strip_html(raw)
        if cleaned:
            try:
                short = parse_label(cleaned)
            except ValueError:
                short = cleaned
            return short, cleaned
    if fallback_uri:
        tail = fallback_uri.rstrip("/").split("/")[-1].split("#")[-1]
        return tail or fallback_uri, None
    return None, None


def _extract_orcid(
    creator_uri: str | None,
    attributed_uri: str | None,
) -> tuple[str | None, str | None]:
    for candidate in (creator_uri, attributed_uri):
        if not candidate:
            continue
        try:
            return normalize_orcid(candidate)
        except ValueError:
            continue
    return None, creator_uri or attributed_uri


def _extract_year(ts: str | None) -> int | None:
    if not ts:
        return None
    match = _YEAR_RE.match(ts.strip())
    if not match:
        return None
    year = int(match.group(1))
    return year if 1900 <= year <= 2100 else None


def _normalize_ref(uri: str | None) -> str | None:
    if not uri:
        return None
    return uri.strip().rstrip("/")


def _parse_intentions(bindings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_np: dict[str, dict[str, Any]] = {}
    for row in bindings:
        np_uri = _val(row, "np")
        if not np_uri:
            continue
        rec = by_np.get(np_uri)
        if rec is None:
            orcid, orcid_uri = _extract_orcid(
                _val(row, "creator"), _val(row, "attributed_to")
            )
            geo_url = _val(row, "geo_id") or _val(row, "geo_id_direct")
            geo_match = _GEONAMES_ID_RE.search(geo_url) if geo_url else None
            eco_uri = _val(row, "ecosystem")
            eco_label, _ = _split_term_label(_val(row, "ecosystem_label"), eco_uri)
            rec = {
                "nanopub_uri": np_uri,
                "entity_uri": _val(row, "intention"),
                "supersedes_uris": [],
                "label": _val(row, "label"),
                "created_at": _val(row, "created"),
                "creator_orcid": orcid,
                "creator_orcid_uri": orcid_uri,
                "creator_name": _val(row, "creator_name"),
                "template_uri": _val(row, "template"),
                "start_date": _val(row, "start_time"),
                "end_date": _val(row, "end_time"),
                "geo_id": geo_match.group(1) if geo_match else None,
                "geo_url": geo_url,
                "ecosystem_uri": eco_uri,
                "ecosystem_label": eco_label,
                "materials": [],
                "purposes": [],
                "comment": _val(row, "comment"),
                "_sup_seen": set(),
                "_mat_seen": set(),
                "_purp_seen": set(),
            }
            by_np[np_uri] = rec

        sup = _val(row, "supersedes")
        if sup and sup not in rec["_sup_seen"]:
            rec["_sup_seen"].add(sup)
            rec["supersedes_uris"].append(sup)

        mat_uri = _val(row, "material")
        if mat_uri and mat_uri not in rec["_mat_seen"]:
            rec["_mat_seen"].add(mat_uri)
            mat_label, _ = _split_term_label(_val(row, "material_label"), mat_uri)
            rec["materials"].append({"uri": mat_uri, "label": mat_label})

        purp_uri = _val(row, "purpose")
        if purp_uri and purp_uri not in rec["_purp_seen"]:
            rec["_purp_seen"].add(purp_uri)
            purp_label, _ = _split_term_label(_val(row, "purpose_label"), purp_uri)
            rec["purposes"].append({"uri": purp_uri, "label": purp_label})

    for rec in by_np.values():
        rec.pop("_sup_seen", None)
        rec.pop("_mat_seen", None)
        rec.pop("_purp_seen", None)
    return list(by_np.values())


def _parse_samples(
    bindings: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    by_np: dict[str, dict[str, Any]] = {}
    invalid_nps: set[str] = set()
    for row in bindings:
        np_uri = _val(row, "np")
        if not np_uri or np_uri in invalid_nps:
            continue
        if np_uri not in by_np:
            coords_raw = _val(row, "coordinates")
            try:
                lat, lng, alt = parse_iso_coordinates(coords_raw)
            except ValueError as exc:
                logger.warning(
                    "Dropping sample %s due to invalid coordinates: %s",
                    np_uri,
                    exc,
                )
                invalid_nps.add(np_uri)
                continue

            orcid, orcid_uri = _extract_orcid(
                _val(row, "creator"), _val(row, "attributed_to")
            )
            eco_uri = _val(row, "ecosystem")
            eco_label, eco_desc = _split_term_label(
                _val(row, "ecosystem_label"), eco_uri
            )
            mat_uri = _val(row, "material")
            mat_label, mat_desc = _split_term_label(
                _val(row, "material_label"), mat_uri
            )
            purp_uri = _val(row, "purpose")
            purp_label, _ = _split_term_label(_val(row, "purpose_label"), purp_uri)
            timepoint = _val(row, "timepoint")

            by_np[np_uri] = {
                "nanopub_uri": np_uri,
                "entity_uri": _val(row, "sample"),
                "supersedes_uris": [],
                "label": _val(row, "label"),
                "sample_id": _val(row, "sample_id"),
                "created_at": _val(row, "created"),
                "timepoint": timepoint,
                "sample_year": _extract_year(timepoint),
                "lat": lat,
                "lng": lng,
                "altitude": alt,
                "coordinates_raw": coords_raw,
                "ecosystem_uri": eco_uri,
                "ecosystem_label": eco_label or "unknown biome",
                "ecosystem_description": eco_desc,
                "material_uri": mat_uri,
                "material_label": mat_label,
                "material_description": mat_desc,
                "purpose_uri": purp_uri,
                "purpose_label": purp_label,
                "intention_ref_uri": _val(row, "relates_to"),
                "resolved_intention_np": None,
                "creator_orcid": orcid,
                "creator_orcid_uri": orcid_uri,
                "creator_name": _val(row, "creator_name"),
                "template_uri": _val(row, "template"),
                "comment": _val(row, "comment"),
                "_sup_seen": set(),
            }

        rec = by_np[np_uri]
        if not rec.get("sample_id") and _val(row, "sample_id"):
            rec["sample_id"] = _val(row, "sample_id")
        if not rec.get("material_uri") and _val(row, "material"):
            mat_uri = _val(row, "material")
            mat_label, mat_desc = _split_term_label(
                _val(row, "material_label"), mat_uri
            )
            rec["material_uri"] = mat_uri
            rec["material_label"] = mat_label
            rec["material_description"] = mat_desc
        if not rec.get("purpose_uri") and _val(row, "purpose"):
            purp_uri = _val(row, "purpose")
            purp_label, _ = _split_term_label(_val(row, "purpose_label"), purp_uri)
            rec["purpose_uri"] = purp_uri
            rec["purpose_label"] = purp_label
        if not rec.get("intention_ref_uri") and _val(row, "relates_to"):
            rec["intention_ref_uri"] = _val(row, "relates_to")

        sup = _val(row, "supersedes")
        if sup and sup not in rec["_sup_seen"]:
            rec["_sup_seen"].add(sup)
            rec["supersedes_uris"].append(sup)

    for rec in by_np.values():
        rec.pop("_sup_seen", None)
    return list(by_np.values()), len(invalid_nps)


def _parse_microorganisms(bindings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_np: dict[str, dict[str, Any]] = {}
    for row in bindings:
        np_uri = _val(row, "np")
        if not np_uri:
            continue
        rec = by_np.get(np_uri)
        if rec is None:
            orcid, orcid_uri = _extract_orcid(
                _val(row, "creator"), _val(row, "attributed_to")
            )
            taxon_uri = _val(row, "taxon")
            taxon_label, _ = _split_term_label(_val(row, "taxon_label"), taxon_uri)
            rec = {
                "nanopub_uri": np_uri,
                "entity_uri": _val(row, "microorganism"),
                "supersedes_uris": [],
                "label": _val(row, "label"),
                "strain_id": _val(row, "strain_id"),
                "created_at": _val(row, "created"),
                "taxon_uri": taxon_uri,
                "taxon_label": taxon_label,
                "collection_uri": _val(row, "collection"),
                "source_ref_uri": _val(row, "source_ref"),
                "resolved_sample_np": None,
                "sequences": [],
                "cultivation_temp": _val(row, "cultivation_temp"),
                "cultivation_medium": _val(row, "cultivation_medium"),
                "creator_orcid": orcid,
                "creator_orcid_uri": orcid_uri,
                "creator_name": _val(row, "creator_name"),
                "template_uri": _val(row, "template"),
                "comment": _val(row, "comment"),
                "_sup_seen": set(),
                "_seq_seen": set(),
            }
            by_np[np_uri] = rec

        sup = _val(row, "supersedes")
        if sup and sup not in rec["_sup_seen"]:
            rec["_sup_seen"].add(sup)
            rec["supersedes_uris"].append(sup)

        seq = _val(row, "sequence_uri")
        if seq and seq not in rec["_seq_seen"]:
            rec["_seq_seen"].add(seq)
            rec["sequences"].append(seq)

    for rec in by_np.values():
        rec.pop("_sup_seen", None)
        rec.pop("_seq_seen", None)
    return list(by_np.values())


def _parse_extracts(bindings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_np: dict[str, dict[str, Any]] = {}
    for row in bindings:
        np_uri = _val(row, "np")
        if not np_uri:
            continue
        rec = by_np.get(np_uri)
        if rec is None:
            orcid, orcid_uri = _extract_orcid(
                _val(row, "creator"), _val(row, "attributed_to")
            )
            ext_type_uri = _val(row, "extract_type")
            ext_type_label, _ = _split_term_label(
                _val(row, "extract_type_label"), ext_type_uri
            )
            assay_uri = _val(row, "assay_target")
            assay_label, _ = _split_term_label(
                _val(row, "assay_target_label"), assay_uri
            )
            storage_uri = _val(row, "storage")
            storage_label, _ = _split_term_label(
                _val(row, "storage_label"), storage_uri
            )
            rec = {
                "nanopub_uri": np_uri,
                "entity_uri": _val(row, "extract"),
                "supersedes_uris": [],
                "label": _val(row, "label"),
                "extract_id": _val(row, "extract_id"),
                "created_at": _val(row, "created"),
                "extract_type_uri": ext_type_uri,
                "extract_type_label": ext_type_label,
                "assay_target_uri": assay_uri,
                "assay_target_label": assay_label,
                "protocol_uri": _val(row, "protocol"),
                "storage_uri": storage_uri,
                "storage_label": storage_label,
                "source_ref_uri": _val(row, "source_ref"),
                "resolved_parent_kind": None,
                "resolved_parent_np": None,
                "creator_orcid": orcid,
                "creator_orcid_uri": orcid_uri,
                "creator_name": _val(row, "creator_name"),
                "template_uri": _val(row, "template"),
                "comment": _val(row, "comment"),
                "_sup_seen": set(),
            }
            by_np[np_uri] = rec

        sup = _val(row, "supersedes")
        if sup and sup not in rec["_sup_seen"]:
            rec["_sup_seen"].add(sup)
            rec["supersedes_uris"].append(sup)

    for rec in by_np.values():
        rec.pop("_sup_seen", None)
    return list(by_np.values())


def _build_compound_display_name(
    compound_label: str | None,
    comment: str | None,
) -> str:
    base = compound_label or "Unnamed compound"
    if (
        comment
        and base.lower() in _GENERIC_COMPOUND_LABELS
        and len(comment) <= 80
        and comment.lower() not in base.lower()
    ):
        return f"{comment} ({base})"
    return base


def _parse_dereplications(bindings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_np: dict[str, dict[str, Any]] = {}
    for row in bindings:
        np_uri = _val(row, "np")
        if not np_uri:
            continue
        rec = by_np.get(np_uri)
        if rec is None:
            orcid, orcid_uri = _extract_orcid(
                _val(row, "creator"), _val(row, "attributed_to")
            )
            compound_iri = _val(row, "compound_iri")
            comp_label, comp_desc = _split_term_label(
                _val(row, "compound_label"), compound_iri
            )
            chebi_match = _CHEBI_RE.search(compound_iri) if compound_iri else None
            chebi_id = chebi_match.group(1) if chebi_match else None
            wd_match = _WIKIDATA_RE.search(compound_iri) if compound_iri else None
            wikidata_id = wd_match.group(1) if wd_match else None

            same_as = _val(row, "same_as")
            cid_match = _PUBCHEM_CID_RE.search(same_as) if same_as else None
            pubchem_cid = cid_match.group(1) if cid_match else None

            if pubchem_cid:
                struct_url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{pubchem_cid}/PNG"
            elif chebi_id:
                struct_url = (
                    f"https://www.ebi.ac.uk/chebi/backend/api/public/compound/{chebi_id}"
                    "/structure/?width=300&height=240"
                )
            else:
                struct_url = None

            taxon_uri = _val(row, "taxon")
            taxon_label, _ = _split_term_label(_val(row, "taxon_label"), taxon_uri)
            src_type_uri = _val(row, "source_type")
            src_type_label, _ = _split_term_label(
                _val(row, "source_type_label"), src_type_uri
            )

            conf_iri = _val(row, "confidence_iri")
            msi_match = _MSI_LEVEL_RE.search(conf_iri) if conf_iri else None
            msi_level = f"MSI level {msi_match.group(1)}" if msi_match else None

            comment = _val(row, "comment")
            rec = {
                "nanopub_uri": np_uri,
                "entity_uri": _val(row, "molecule"),
                "supersedes_uris": [],
                "label": _val(row, "label"),
                "created_at": _val(row, "created"),
                "compound_iri": compound_iri,
                "compound_label": comp_label,
                "compound_display_name": _build_compound_display_name(
                    comp_label, comment
                ),
                "compound_description": comp_desc,
                "chebi_id": chebi_id,
                "wikidata_id": wikidata_id,
                "pubchem_url": same_as,
                "pubchem_cid": pubchem_cid,
                "structure_image_url": struct_url,
                "taxon_uri": taxon_uri,
                "taxon_label": taxon_label,
                "source_type_uri": src_type_uri,
                "source_type_label": src_type_label,
                "msi_level": msi_level,
                "evidences": [],
                "source_refs": [],
                "reference_doi": _val(row, "reference_doi"),
                "creator_orcid": orcid,
                "creator_orcid_uri": orcid_uri,
                "creator_name": _val(row, "creator_name"),
                "template_uri": _val(row, "template"),
                "comment": comment,
                "_sup_seen": set(),
                "_ev_seen": set(),
                "_src_seen": set(),
            }
            by_np[np_uri] = rec

        sup = _val(row, "supersedes")
        if sup and sup not in rec["_sup_seen"]:
            rec["_sup_seen"].add(sup)
            rec["supersedes_uris"].append(sup)

        ev_type = _val(row, "evidence_type")
        ev_coll = _val(row, "evidence_collection")
        if ev_type or ev_coll:
            ev_key = (ev_type or "", ev_coll or "")
            if ev_key not in rec["_ev_seen"]:
                rec["_ev_seen"].add(ev_key)
                ev_label, _ = _split_term_label(_val(row, "evidence_label"), ev_type)
                rec["evidences"].append(
                    {
                        "type_uri": ev_type,
                        "label": ev_label,
                        "collection_uri": ev_coll,
                    }
                )

        src_ref = _val(row, "source_ref")
        if src_ref and src_ref not in rec["_src_seen"]:
            rec["_src_seen"].add(src_ref)
            rec["source_refs"].append(src_ref)

    for rec in by_np.values():
        rec.pop("_sup_seen", None)
        rec.pop("_ev_seen", None)
        rec.pop("_src_seen", None)
    return list(by_np.values())


def _resolve_cross_links(
    intentions: list[dict[str, Any]],
    samples: list[dict[str, Any]],
    microorganisms: list[dict[str, Any]],
    extracts: list[dict[str, Any]],
    dereplications: list[dict[str, Any]],
) -> dict[str, int]:
    """Resolve cross-nanopub references across intentions, samples, strains, extracts, and compounds."""
    index: dict[str, tuple[str, dict[str, Any]]] = {}

    def _register(kind: str, rec: dict[str, Any]) -> None:
        np_norm = _normalize_ref(rec.get("nanopub_uri"))
        if np_norm:
            index[np_norm] = (kind, rec)
        ent_norm = _normalize_ref(rec.get("entity_uri"))
        if ent_norm:
            index[ent_norm] = (kind, rec)
        for sup in rec.get("supersedes_uris", []):
            sup_norm = _normalize_ref(sup)
            if sup_norm:
                index[sup_norm] = (kind, rec)

    for item in intentions:
        _register("intention", item)
    for item in samples:
        _register("sample", item)
    for item in microorganisms:
        _register("microorganism", item)
    for item in extracts:
        _register("extract", item)

    unresolved_refs = 0

    for s in samples:
        ref = _normalize_ref(s.get("intention_ref_uri"))
        if ref and ref in index and index[ref][0] == "intention":
            s["resolved_intention_np"] = index[ref][1]["nanopub_uri"]

    for m in microorganisms:
        ref = _normalize_ref(m.get("source_ref_uri"))
        if ref and ref in index and index[ref][0] == "sample":
            m["resolved_sample_np"] = index[ref][1]["nanopub_uri"]

    for e in extracts:
        ref = _normalize_ref(e.get("source_ref_uri"))
        if ref and ref in index:
            kind, target = index[ref]
            e["resolved_parent_kind"] = kind
            e["resolved_parent_np"] = target["nanopub_uri"]

    for d in dereplications:
        resolved_list: list[dict[str, Any]] = []
        for raw_ref in d.get("source_refs", []):
            norm_ref = _normalize_ref(raw_ref)
            hit = index.get(norm_ref) if norm_ref else None
            if hit:
                kind, target = hit
                display_lbl = (
                    target.get("strain_id")
                    or target.get("extract_id")
                    or target.get("sample_id")
                    or target.get("label")
                    or target["nanopub_uri"]
                )
                resolved_list.append(
                    {
                        "ref_uri": raw_ref,
                        "kind": kind,
                        "resolved_np": target["nanopub_uri"],
                        "resolved_label": display_lbl,
                        "note": None,
                    }
                )
            else:
                unresolved_refs += 1
                resolved_list.append(
                    {
                        "ref_uri": raw_ref,
                        "kind": "unresolved",
                        "resolved_np": None,
                        "resolved_label": None,
                        "note": (
                            "Reference points to an ontology class or unpublished nanopub "
                            "not present in the live registry."
                        ),
                    }
                )
        d["source_refs"] = resolved_list

    return {"unresolved_dereplication_refs": unresolved_refs}


def sync_all_nanopubs(
    *,
    db_path: Path | str | None = None,
    endpoint: str | None = None,
    query_runner: QueryRunner | None = None,
    limit: int | None = None,
    include_drafts: bool = False,
    dry_run: bool = False,
    save_json_dir: Path | str | None = None,
    sparql_dir: Path | str | None = None,
) -> SyncReport:
    """Query all 5 NPs4NPs templates via SPARQL and populate the SQLite NanopubStore."""
    target_db = Path(db_path) if db_path else settings.db_path
    target_endpoint = endpoint or settings.nanopublication_endpoint
    sparql_base = Path(sparql_dir) if sparql_dir else settings.sparql_dir

    def _default_runner(query: str, ep: str) -> dict[str, Any]:
        return nanopub_query(query, endpoint=ep)

    runner = query_runner or _default_runner
    params = SparqlFilterParams(include_drafts=include_drafts, limit=limit)

    raw_payloads: dict[str, dict[str, Any]] = {}
    for qname in (
        "sampling_intentions",
        "samples",
        "microorganisms",
        "extracts",
        "dereplications",
    ):
        rq_sql = build_sparql_query(qname, params=params, sparql_dir=sparql_base)
        logger.info("Executing SPARQL query '%s' against %s", qname, target_endpoint)
        payload = runner(rq_sql, target_endpoint)
        raw_payloads[qname] = payload
        if save_json_dir:
            out_dir = Path(save_json_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{qname}_live.json").write_text(
                json.dumps(payload, indent=2),
                encoding="utf-8",
            )

    intentions = _parse_intentions(
        raw_payloads["sampling_intentions"].get("results", {}).get("bindings", [])
    )
    samples, dropped_coords = _parse_samples(
        raw_payloads["samples"].get("results", {}).get("bindings", [])
    )
    microorganisms = _parse_microorganisms(
        raw_payloads["microorganisms"].get("results", {}).get("bindings", [])
    )
    extracts = _parse_extracts(
        raw_payloads["extracts"].get("results", {}).get("bindings", [])
    )
    dereplications = _parse_dereplications(
        raw_payloads["dereplications"].get("results", {}).get("bindings", [])
    )

    link_diag = _resolve_cross_links(
        intentions, samples, microorganisms, extracts, dereplications
    )

    counts = {
        "sampling_intentions": len(intentions),
        "samples": len(samples),
        "microorganisms": len(microorganisms),
        "extracts": len(extracts),
        "dereplications": len(dereplications),
    }
    diagnostics = {
        "dropped_invalid_coordinates": dropped_coords,
        "linked_samples_to_intentions": sum(
            1 for s in samples if s.get("resolved_intention_np")
        ),
        "linked_microorganisms_to_samples": sum(
            1 for m in microorganisms if m.get("resolved_sample_np")
        ),
        "linked_extracts_to_parents": sum(
            1 for e in extracts if e.get("resolved_parent_np")
        ),
        **link_diag,
    }
    synced_at = datetime.now(UTC).isoformat()

    if not dry_run:
        store = NanopubStore(target_db)
        store.replace_all(
            synced_at=synced_at,
            endpoint=target_endpoint,
            include_drafts=include_drafts,
            counts=counts,
            intentions=intentions,
            samples=samples,
            microorganisms=microorganisms,
            extracts=extracts,
            dereplications=dereplications,
        )
        logger.info("Synced %s into SQLite DB %s", counts, target_db)
    else:
        logger.info("Dry-run sync parsed %s (DB write skipped)", counts)

    return SyncReport(
        synced_at=synced_at,
        endpoint=target_endpoint,
        db_path=str(target_db),
        dry_run=dry_run,
        include_drafts=include_drafts,
        counts=counts,
        diagnostics=diagnostics,
    )
