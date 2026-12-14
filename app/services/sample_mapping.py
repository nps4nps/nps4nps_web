import logging
from typing import Any

import pandas as pd

from app.services.formatting_services import (
    parse_date,
    parse_iso_coordinates,
    parse_label,
)

logger = logging.getLogger(__name__)


def filter_df(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    """Filter based on input of params"""

    if params["material_id"]:
        df = df[df["material_id"].astype(str) == params["material_id"]]

    if params["contact_orcid"]:
        df = df[df["contact_orcid"].str.contains(params["contact_orcid"])]

    return df


def prepare_mapping(
    df: pd.DataFrame, params: dict | None = None
) -> tuple[pd.DataFrame, str]:
    """Format raw SPARQL result into data appropriate for mapping"""

    def _run_date(v: str) -> Any | None:
        try:
            return parse_date(v)
        except ValueError as exc:
            logger.warning(f"Date formatting raised error: {exc!s}")
            return None

    def _run_label(v: str) -> str | None:
        try:
            return parse_label(v)
        except ValueError as exc:
            logger.warning(f"Label formatting raised error: {exc!s}")
            return None

    rows = []

    for _, row in df.iterrows():
        try:
            lat, lng, alt = parse_iso_coordinates(row["coordinates"])
        except ValueError as e:
            logger.warning(f"Coordinate formatting raised error: {e!s}")
            logger.warning(
                f"Nanopublication {row["np"]} has no usable coordinates and will be dropped."
            )
            continue

        try:
            date = _run_date(row["timepoint"])
        except ValueError as e:
            logger.warning(f"Timepoint formatting raised error: {e!s}")
            logger.warning(
                f"Nanopublication {row["np"]} has no usable timepoint and will be dropped."
            )
            continue

        new_row = {
            "np": row["np"],
            "label": row["label"],
            "date": date,
            "timepoint": row["timepoint"],
            "lat": lat,
            "lng": lng,
            "altitude": alt,
            "ecosystem": row["ecosystem"],
            "ecosystem_label": _run_label(row["ecosystem_label"]),
            "ecosystem_description": row["ecosystem_label"],
            "material": row["material"],
            "material_label": _run_label(row["material_label"]),
            "material_description": row["material_label"],
            "purpose": row["purpose"],
            "purpose_label": _run_label(row["purpose_label"]),
            "material_id": row["material_id"],
            "contact_orcid": row["contact_orcid"],
        }
        rows.append(new_row)

    formatted = pd.DataFrame(rows)

    formatted["ecosystem_label"] = formatted["ecosystem_label"].fillna("unknown biome")

    if params:
        formatted = filter_df(formatted, params)

    return (
        formatted,
        f"Formatting of {len(formatted)} sample nanopublications was validated.",
    )
