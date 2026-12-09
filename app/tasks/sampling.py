import json
import logging
from datetime import UTC, datetime

import pandas as pd

from app.core.celery_app import celery
from app.core.config import settings
from app.db.sqlite_store import NanopubStore
from app.services.formatting_services import format_query_results
from app.services.plotting_service import create_sampling_map
from app.services.query_service import nanopub_query
from app.services.sample_mapping import prepare_mapping
from app.services.sync_service import sync_all_nanopubs

logger = logging.getLogger(__name__)


def _samples_to_dataframe(samples: list[dict]) -> pd.DataFrame:
    if not samples:
        return pd.DataFrame()
    rows = []
    for s in samples:
        rows.append(
            {
                "np": s["nanopub_uri"],
                "sample": s.get("entity_uri"),
                "label": s.get("label") or "Sample",
                "sample_id": s.get("sample_id"),
                "date": pd.to_datetime(s.get("timepoint"), errors="coerce"),
                "timepoint": s.get("timepoint"),
                "year": s.get("sample_year"),
                "lat": s["lat"],
                "lng": s["lng"],
                "altitude": s.get("altitude"),
                "ecosystem": s.get("ecosystem_uri"),
                "ecosystem_label": s.get("ecosystem_label") or "unknown biome",
                "ecosystem_description": s.get("ecosystem_description"),
                "material": s.get("material_uri"),
                "material_label": s.get("material_label"),
                "material_description": s.get("material_description"),
                "purpose": s.get("purpose_uri"),
                "purpose_label": s.get("purpose_label"),
                "creator_orcid": s.get("creator_orcid"),
                "creator_orcid_uri": s.get("creator_orcid_uri"),
                "creator_name": s.get("creator_name"),
                "resolved_intention_np": s.get("resolved_intention_np"),
            }
        )
    return pd.DataFrame(rows)


@celery.task(
    bind=True,
    max_retries=settings.max_retries,
    name="app.tasks.sampling.sample_mapping",
)
def sample_mapping(self, query: str, headers: list) -> dict:
    """Generate a sampling map directly from a parameterized SPARQL query."""

    def update(msg: str) -> None:
        self.update_state(state="PROGRESS", meta={"message": msg})

    try:
        update("Querying the nanopublication network for samples")
        query_results = nanopub_query(query)
        formatted_results, format_msg = format_query_results(query_results, headers)
        update(format_msg)

        update("Validating coordinates and labels")
        formatted_results, format_msg = prepare_mapping(formatted_results)
        update(format_msg)

        update("Rendering the map")
        return {
            "html": create_sampling_map(formatted_results),
            "csv": formatted_results.to_csv(index=False),
            "query": query,
        }
    except Exception as e:
        logger.exception(
            "Error while generating sampling map (attempt %s/%s)",
            self.request.retries + 1,
            self.max_retries,
        )
        if self.request.retries < self.max_retries:
            raise self.retry(
                exc=e,
                countdown=2**self.request.retries,
            ) from e
        raise


@celery.task(name="app.tasks.sampling.rfrsh_dflt_sample_map")
def rfrsh_dflt_sample_map():
    """Sync all Nanopublications into SQLite and refresh cached default map artifacts."""
    logger.info("Refreshing SQLite nanopub cache and default sampling map")
    try:
        report = sync_all_nanopubs()
        store = NanopubStore(settings.db_path)
        samples_df = _samples_to_dataframe(store.get_samples())
        html = create_sampling_map(samples_df)

        settings.map_dir.mkdir(parents=True, exist_ok=True)
        temp_file = settings.map_dir / f"{settings.dflt_sample_map_name}.tmp"
        final_file = settings.map_dir / f"{settings.dflt_sample_map_name}.html"
        temp_json_file = settings.map_dir / f"{settings.dflt_sample_map_name}.json.tmp"
        final_json_file = settings.map_dir / f"{settings.dflt_sample_map_name}.json"
        temp_csv_file = settings.map_dir / f"{settings.dflt_sample_map_name}.csv.tmp"
        final_csv_file = settings.map_dir / f"{settings.dflt_sample_map_name}.csv"

        temp_file.write_text(html, encoding="utf-8")
        temp_file.replace(final_file)

        temp_json_file.write_text(
            json.dumps(
                {"last_updated": report.synced_at or datetime.now(UTC).isoformat()}
            ),
            encoding="utf-8",
        )
        temp_json_file.replace(final_json_file)

        samples_df.to_csv(temp_csv_file, index=False)
        temp_csv_file.replace(final_csv_file)

        logger.info(
            "Default sampling map and SQLite cache refreshed: %s", report.counts
        )
        return "Map refreshed successfully"
    except Exception:
        logger.exception("Failed to refresh default sampling map")
        raise


@celery.task(name="app.tasks.sampling.init_dft_sample_map")
def init_dft_sample_map():
    """Initialize SQLite store and default sample map if missing."""
    store = NanopubStore(settings.db_path)
    dflt_map = settings.map_dir / f"{settings.dflt_sample_map_name}.html"
    if store.has_data() and dflt_map.exists():
        logger.info(
            "Nanopub SQLite store and map already exist. Skipping initialization."
        )
        return
    logger.info("No local nanopub cache found. Running initial sync.")
    rfrsh_dflt_sample_map.delay()
