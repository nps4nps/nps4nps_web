import json
import logging
from datetime import UTC, datetime

from app.core.celery_app import celery
from app.core.config import settings
from app.db.sqlite_store import NanopubStore
from app.services.sync_service import sync_all_nanopubs

logger = logging.getLogger(__name__)


@celery.task(name="app.tasks.intention_sample.rfrsh_smpl_intntns")
def rfrsh_smpl_intntns():
    """Refresh sampling intentions from the Nanopub-only SQLite sync pipeline."""
    logger.info("Refreshing sampling intentions from Nanopublications")
    try:
        store = NanopubStore(settings.db_path)
        if not store.has_data():
            sync_all_nanopubs()
        intentions = store.get_sampling_intentions()
        meta = store.get_sync_metadata() or {}
        synced_at = meta.get("synced_at") or datetime.now(UTC).isoformat()

        settings.smpl_intntn_dir.mkdir(parents=True, exist_ok=True)
        temp_json_file = (
            settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.json.tmp"
        )
        final_json_file = (
            settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.json"
        )
        temp_json_file.write_text(
            json.dumps({"last_updated": synced_at, "count": len(intentions)}),
            encoding="utf-8",
        )
        temp_json_file.replace(final_json_file)
        logger.info("Sampling intentions refreshed (%d records)", len(intentions))
        return "Sampling intentions refreshed successfully"
    except Exception:
        logger.exception("Sampling intentions refresh failed")
        raise


@celery.task(name="app.tasks.intention_sample.init_smpl_intntns")
def init_smpl_intntns():
    """Initialize sampling intentions if SQLite store is not yet populated."""
    store = NanopubStore(settings.db_path)
    if store.has_data():
        logger.info("Nanopub SQLite store already populated. Skipping intention init.")
        return
    logger.info("No sampling intention data found. Starting sync.")
    rfrsh_smpl_intntns.delay()
