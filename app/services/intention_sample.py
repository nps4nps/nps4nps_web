import logging
from datetime import date

import pandas as pd

from app.services.formatting_services import (
    parse_label,
    parse_xsd_date,
)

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

    def _run_geonames(v: str) -> str | None:
        try:
            return v  # TODO: implement properly
        except ValueError as exc:
            logger.warning(f"Geonames formatting raised error: {exc!s}")
            return None

    rows = []

    for _, row in df.iterrows():
        start_time = _run_time(row["startTime"])
        end_time = _run_time(row["endTime"])

        if not end_time or end_time < date.today():
            continue

        new_row = {
            "np": row["np"],
            "purpose": row["purpose"],
            "purpose_label": _run_label(row["purpose_label"]),
            "startTime": start_time,
            "endTime": end_time,
            "geoID_URL": row["geoID"],
            "geoID_label": _run_geonames(row["geoID"]),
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
