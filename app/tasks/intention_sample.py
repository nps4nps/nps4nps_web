import json
import logging
from datetime import UTC, datetime

from app.core.celery_app import celery
from app.core.config import settings
from app.schemas.intention_sample import IntentionSample
from app.services.formatting_services import format_query_results
from app.services.intention_sample import prepare_mapping
from app.services.query_service import nanopub_query

logger = logging.getLogger(__name__)


@celery.task(name="app.tasks.intention_sample.rfrsh_smpl_intntns")
def rfrsh_smpl_intntns():
    """Refreshes sample intention doc"""
    logger.info("Refreshing default sampling map")
    try:
        sampling_intention = IntentionSample()
        query_results = nanopub_query(sampling_intention.query)
        formatted_results, format_msg = format_query_results(
            query_results, sampling_intention.headers
        )
        logger.info(format_msg)
        logger.info("Resolving URIs to labels, prepare mapping")
        formatted_results, format_msg = prepare_mapping(formatted_results)
        logger.info(format_msg)

        settings.smpl_intntn_dir.mkdir(parents=True, exist_ok=True)
        temp_json_file = (
            settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.json.tmp"
        )
        final_json_file = (
            settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.json"
        )
        temp_csv_file = (
            settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.csv.tmp"
        )
        final_csv_file = (
            settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.csv"
        )

        temp_json_file.write_text(
            json.dumps({"last_updated": datetime.now(UTC).isoformat()}),
            encoding="utf-8",
        )
        temp_json_file.replace(final_json_file)

        formatted_results.to_csv(temp_csv_file, index=False)
        temp_csv_file.replace(final_csv_file)

        logger.info("Sampling intentions refreshed successfully")
        return "Sampling intentions refreshed successfully"

    except Exception:
        logger.exception("Sampling intentions refresh failed")
        raise


@celery.task(name="app.tasks.intention_sample.init_smpl_intntns")
def init_smpl_intntns():
    """Generate sample map if not exists"""
    dflt_json = settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.json"
    dflt_csv = settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.csv"

    logger.info(f"{dflt_json} is {dflt_json.exists()}")
    logger.info(f"{dflt_csv} is {dflt_csv.exists()}")

    if dflt_json.exists() and dflt_csv.exists():
        logger.info("Sample intention files already exists. Skipping initialization.")
        return

    logger.info("No sampling intention files found. Starting init")

    rfrsh_smpl_intntns.delay()
