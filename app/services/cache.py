import json
import logging

from app.core.redis_client import redis_client

logger = logging.getLogger(__name__)


def get_or_fetch_no_expiration(key: str, fetch_function) -> dict:
    """Retrieve value from cache or fetch new"""
    cached_value = redis_client.get(key)

    if cached_value is not None:
        logger.debug(f"Retrieving {key} from cache")
        return json.loads(cached_value)

    logger.debug(f"{key} not found in cache - calling API.")
    value = fetch_function()

    redis_client.set(key, json.dumps(value))

    return value
