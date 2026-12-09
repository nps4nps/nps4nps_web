import logging
from typing import Any

import pandas as pd

from app.services.formatting_services import (
    parse_date,
    parse_iso_coordinates,
    parse_label,
)
from app.services.sparql_loader import normalize_orcid

logger = logging.getLogger(__name__)


def _opt_col(row: pd.Series, key: str) -> Any:
    return row[key] if key in row.index else None


def prepare_mapping(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Format raw SPARQL result into validated data appropriate for mapping."""
    if df.empty:
        empty = pd.DataFrame(
            columns=[
                "np",
                "sample",
                "label",
                "sample_id",
                "date",
                "timepoint",
                "year",
                "lat",
                "lng",
                "altitude",
                "ecosystem",
                "ecosystem_label",
                "ecosystem_description",
                "material",
                "material_label",
                "material_description",
                "purpose",
                "purpose_label",
                "creator_orcid",
                "creator_orcid_uri",
                "creator_name",
                "relates_to",
            ]
        )
        return empty, "No sample nanopublications matched the query."

    def _run_date(v: Any) -> Any | None:
        try:
            return parse_date(v)
        except ValueError as exc:
            logger.warning("Date formatting raised error: %s", exc)
            return None

    def _run_label(v: Any) -> str | None:
        try:
            return parse_label(v)
        except ValueError:
            return None

    def _run_orcid(v: Any, fallback: Any) -> tuple[str | None, str | None]:
        for cand in (v, fallback):
            if not cand or pd.isna(cand):
                continue
            try:
                return normalize_orcid(str(cand))
            except ValueError:
                continue
        return None, None

    rows = []
    seen_nps: set[str] = set()

    for _, row in df.iterrows():
        np_uri = str(_opt_col(row, "np") or "")
        if not np_uri or np_uri in seen_nps:
            continue

        try:
            lat, lng, alt = parse_iso_coordinates(_opt_col(row, "coordinates"))
        except ValueError as exc:
            logger.warning(
                "Nanopublication %s has no usable coordinates and will be dropped: %s",
                np_uri,
                exc,
            )
            continue

        seen_nps.add(np_uri)
        dt = _run_date(_opt_col(row, "timepoint"))
        orcid, orcid_uri = _run_orcid(
            _opt_col(row, "creator"), _opt_col(row, "attributed_to")
        )
        eco_desc = _opt_col(row, "ecosystem_label")
        mat_desc = _opt_col(row, "material_label")

        rows.append(
            {
                "np": np_uri,
                "sample": _opt_col(row, "sample"),
                "label": _opt_col(row, "label"),
                "sample_id": _opt_col(row, "sample_id"),
                "date": dt,
                "timepoint": _opt_col(row, "timepoint"),
                "year": int(dt.year) if dt is not None else None,
                "lat": lat,
                "lng": lng,
                "altitude": alt,
                "ecosystem": _opt_col(row, "ecosystem"),
                "ecosystem_label": _run_label(eco_desc) or "unknown biome",
                "ecosystem_description": eco_desc,
                "material": _opt_col(row, "material"),
                "material_label": _run_label(mat_desc),
                "material_description": mat_desc,
                "purpose": _opt_col(row, "purpose"),
                "purpose_label": _run_label(_opt_col(row, "purpose_label")),
                "creator_orcid": orcid,
                "creator_orcid_uri": orcid_uri,
                "creator_name": _opt_col(row, "creator_name"),
                "relates_to": _opt_col(row, "relates_to"),
            }
        )

    formatted = pd.DataFrame(rows)
    if formatted.empty:
        return prepare_mapping(pd.DataFrame())

    formatted["ecosystem_label"] = formatted["ecosystem_label"].fillna("unknown biome")
    return (
        formatted,
        f"Formatting of {len(formatted)} sample nanopublications was validated.",
    )
