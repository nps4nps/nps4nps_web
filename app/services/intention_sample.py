import logging
import re
from typing import Any

import pandas as pd

from app.core.config import settings
from app.services.cache import get_or_fetch_no_expiration
from app.services.formatting_services import parse_geoname, parse_label, parse_xsd_date
from app.services.sparql_loader import normalize_orcid

logger = logging.getLogger(__name__)

_GEONAMES_ID_RE = re.compile(r"geonames\.org/(\d+)/?")


def prepare_mapping(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Format raw SPARQL intention results without dropping historical campaigns."""
    if df.empty:
        return pd.DataFrame(), "No sampling intention nanopublications found."

    def _run_label(v: Any) -> str | None:
        if not v or pd.isna(v):
            return None
        try:
            return parse_label(v)
        except ValueError:
            return None

    def _run_time(v: Any) -> Any | None:
        if not v or pd.isna(v):
            return None
        try:
            return parse_xsd_date(v)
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

    def _run_geonames(v: Any) -> dict[str, Any]:
        default = {"geoID": None, "toponym": None, "lat": None, "lng": None}
        if not v or pd.isna(v):
            return default
        match = _GEONAMES_ID_RE.search(str(v))
        if not match:
            return default
        geo_id = match.group(1)
        if not settings.geonames_username:
            return {
                "geoID": geo_id,
                "toponym": f"GeoNames {geo_id}",
                "lat": None,
                "lng": None,
            }
        try:
            return get_or_fetch_no_expiration(
                f"geoname:{geo_id}", lambda: parse_geoname(geo_id)
            )
        except Exception as exc:
            logger.warning("Geonames lookup failed for %s: %s", geo_id, exc)
            return {
                "geoID": geo_id,
                "toponym": f"GeoNames {geo_id}",
                "lat": None,
                "lng": None,
            }

    rows = []
    seen_nps: set[str] = set()
    for _, row in df.iterrows():
        np_uri = str(row.get("np") or "")
        if not np_uri or np_uri in seen_nps:
            continue
        seen_nps.add(np_uri)

        geo_url = row.get("geo_id") or row.get("geo_id_direct") or row.get("geoID")
        geodata = _run_geonames(geo_url)
        orcid, orcid_url = _run_orcid(
            row.get("creator") or row.get("orcid"),
            row.get("attributed_to"),
        )
        eco_uri = row.get("ecosystem") or row.get("ecoID")
        eco_lbl = _run_label(row.get("ecosystem_label") or row.get("ecoIDLabel"))
        mat_uri = row.get("material") or row.get("materialID")
        mat_lbl = _run_label(row.get("material_label") or row.get("materialIDLabel"))

        rows.append(
            {
                "np": np_uri,
                "startTime": _run_time(row.get("start_time") or row.get("startTime")),
                "endTime": _run_time(row.get("end_time") or row.get("endTime")),
                "geoID_URL": geo_url if geo_url and not pd.isna(geo_url) else None,
                "geoID_label": geodata.get("toponym"),
                "geoID_lat": geodata.get("lat"),
                "geoID_lng": geodata.get("lng"),
                "ecoID": eco_uri if eco_uri and not pd.isna(eco_uri) else None,
                "ecoIDLabel": eco_lbl,
                "materialID": mat_uri if mat_uri and not pd.isna(mat_uri) else None,
                "materialIDLabel": mat_lbl,
                "orcid_URL": orcid_url,
                "orcid": orcid,
            }
        )

    formatted = pd.DataFrame(rows)
    if not formatted.empty and "startTime" in formatted.columns:
        formatted = formatted.sort_values(
            by="startTime", ascending=False, na_position="last"
        )

    return (
        formatted,
        f"Formatting of {len(formatted)} sampling intention nanopublications was validated.",
    )
