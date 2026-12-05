import logging
from datetime import datetime
from typing import Any

import pandas as pd
import requests

from app.core.config import settings

logger = logging.getLogger(__name__)


def format_query_results(results: dict, columns: list) -> tuple[pd.DataFrame, str]:
    """Formats the raw sample nanopub results into a df usable for plotting"""
    rows = []

    for result in results["results"]["bindings"]:
        row = {}
        for column in columns:
            row[column] = result.get(column, {}).get("value")
        rows.append(row)

    df = pd.DataFrame(rows)
    return (
        df,
        f"Query retrieved {len(df)} rows, {df['np'].nunique()} distinct nanopublications.",
    )


def parse_iso_coordinates(value: str) -> tuple:
    """Split '+lat+lng+alt' into three numbers. Returns None for missing parts.

    Raises:
        ValueError: No coordinates or do not match RegExp
    """
    if pd.isna(value):
        raise ValueError("No coordinates found")

    match = settings.coordinates_re.match(str(value).strip())
    if match is None:
        raise ValueError(f"Malformed coordinates: '{value}'")

    return (
        float(match.group(1)),
        float(match.group(2)),
        float(match.group(3)) if match.group(3) else None,
    )


def parse_date(value: str) -> Any:
    """'2026-05-02T12:00:00Z' -> '2026-05-02'

    Raises:
        ValueError: Incorrectly formatted date or None
    """
    if pd.isna(value):
        raise ValueError("No date found")

    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue

    raise ValueError(f"Incorrectly formatted date: {value}")


def parse_label(value: str) -> str:
    """'moor - A wetland found in ...' -> 'moor'

    Raises:
        ValueError: None

    """
    if pd.isna(value):
        raise ValueError("No label found")

    return str(value).split(" - ", 1)[0].strip()


def parse_xsd_date(value: str) -> Any:
    """'"2026-07-01"^^xsd:date' -> '2026-07-01'

    Raises:
        ValueError: Incorrectly formatted date or None
    """
    if pd.isna(value):
        raise ValueError("No date found")

    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as e:
        raise ValueError(f"Incorrectly formatted date: {value}") from e


def parse_geoname(geoname_id: str, user: str = settings.geonames_username) -> dict:
    """Query the GeoNames API for a Geoname ID, return name, lat, lng"""
    if not user:
        raise ValueError("GeoNames username not set")

    try:
        logger.info(f"Calling GeoNames API for {geoname_id}")
        rsps_meta = requests.get(
            f"http://api.geonames.org/getJSON?geonameId={geoname_id}&username={user}",
            timeout=settings.request_timeout,
        )
        rsps_meta.raise_for_status()
        data = rsps_meta.json()
        return {
            "geoID": geoname_id,
            "toponym": data.get("toponymName"),
            "lat": data.get("lat"),
            "lng": data.get("lng"),
        }
    except Exception as e:
        raise ValueError(f"GeoNames API request failed: {e}") from e
