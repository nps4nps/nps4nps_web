import logging
from datetime import date

import pandas as pd

from app.services.cache import get_or_fetch_no_expiration
from app.services.formatting_services import parse_geoname, parse_label, parse_xsd_date

logger = logging.getLogger(__name__)


def prepare_mapping(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Format raw SPARQL result into data appropriate for mapping"""

    def _run_label(v: str) -> str | None:
        try:
            return parse_label(v)
        except ValueError as exc:
            logger.warning(f"Label formatting raised error: {exc!s}")
            return None

    def _run_time(v: str) -> str | None:
        try:
            return parse_xsd_date(v)
        except ValueError as exc:
            logger.warning(f"Date formatting raised error: {exc!s}")
            return None

    def _run_orcid(v: str) -> str | None:
        try:
            return v.split("https://orcid.org/")[1]
        except IndexError as exc:
            logger.warning(f"Date formatting raised error: {exc!s}")
            return None

    def _run_geonames(v: str) -> dict:
        data = {"geoID": None, "toponym": None, "lat": None, "lng": None}
        try:
            geo_id = v.split("/")[-2]
            return get_or_fetch_no_expiration(
                f"geoname:{geo_id}", lambda: parse_geoname(geo_id)
            )
        except Exception as exc:
            logger.warning(f"Geonames lookup failed: {exc!s}")
            return data

    rows = []

    for _, row in df.iterrows():
        start_time = _run_time(row["startTime"])
        end_time = _run_time(row["endTime"])

        if not end_time or end_time < date.today():
            continue

        geodata = _run_geonames(row["geoID"])

        new_row = {
            "np": row["np"],
            "purpose": row["purpose"],
            "purpose_label": _run_label(row["purpose_label"]),
            "startTime": start_time,
            "endTime": end_time,
            "geoID_URL": row["geoID"],
            "geoID_label": geodata["toponym"],
            "geoID_lat": geodata["lat"],
            "geoID_lng": geodata["lng"],
            "ecoID": row["ecoID"],
            "ecoIDLabel": _run_label(row["ecoIDLabel"]),
            "materialID": row["materialID"],
            "materialIDLabel": _run_label(row["materialIDLabel"]),
            "orcid_URL": row["orcid"],
            "orcid": _run_orcid(row["orcid"]),
        }
        rows.append(new_row)

    formatted = pd.DataFrame(rows)

    formatted = formatted.dropna(subset=["geoID_URL"])
    formatted = formatted.sort_values(by="startTime")

    return (
        formatted,
        f"Formatting of {len(formatted)} sampling intention nanopublications was validated.",
    )
