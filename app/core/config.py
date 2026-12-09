import logging
import os
import pathlib
import re
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)

_APP_DIR = Path(__file__).resolve().parent.parent
_REPO_ROOT = _APP_DIR.parent


def _default_data_dir() -> Path:
    """Use Docker /data volume when writable, else repo-local .local_data."""
    docker_data = Path("/data")
    if docker_data.exists() and os.access(docker_data, os.W_OK):
        return docker_data
    return _REPO_ROOT / ".local_data"


class Settings(BaseSettings):
    """Set up centralized configuration.

    Attributes:
        secret: Secret key to sign HMAC.
        geonames_username: Optional GeoNames username to query API.
        static_dir: Path to static assets and Jinja2 templates.
        sparql_dir: Path to standalone SPARQL .rq query files.
        data_dir: Directory for SQLite database and cached artifacts.
        nanopub_db_path: Optional override path for the SQLite nanopub DB.
        nanopub_endpoint: Default SPARQL endpoint URL.
        redis_host: Redis hostname for Celery/cache.
        redis_port: Redis port for Celery/cache.
    """

    secret: str = "dev"
    static_dir: Path = Field(default_factory=lambda: _APP_DIR / "static")
    sparql_dir: Path = Field(default_factory=lambda: _REPO_ROOT / "sparql")
    data_dir: Path = Field(default_factory=_default_data_dir)
    nanopub_db_path: Path | None = None
    nanopub_endpoint: str = "https://query.nanopub.univie.ac.at/repo/full"
    geonames_username: str | None = None
    redis_host: str = "redis"
    redis_port: int = 6379

    @model_validator(mode="after")
    def check_secret(self):
        if self.secret == "dev":
            logger.warning("Secret key not set - do not use in production!")
        return self

    @model_validator(mode="after")
    def check_geonames(self):
        if not self.geonames_username:
            logger.warning("GeoNames username not set - GeoNames API lookup disabled.")
        return self

    @property
    def repo_name(self) -> str:
        return "nps4nps/nps4nps_web"

    @property
    def app_name(self) -> str:
        return "NPs4NPs-Web"

    @property
    def broker_url(self) -> str:
        return f"redis://{self.redis_host}:{self.redis_port}/0"

    @property
    def backend_url(self) -> str:
        return f"redis://{self.redis_host}:{self.redis_port}/1"

    @property
    def task_time_limit(self) -> int:
        """Celery task time limit in seconds"""
        return 240

    @property
    def max_retries(self) -> int:
        """Celery task max retries"""
        return 3

    @property
    def celery_tasks_import(self) -> list[str]:
        """Location to discover celery tasks"""
        return ["app.tasks.intention_sample", "app.tasks.sampling"]

    @property
    def nanopublication_endpoint(self) -> str:
        """URL to send SPARQL query to"""
        return self.nanopub_endpoint

    @property
    def request_timeout(self) -> int:
        """Max time in seconds to wait for an API call"""
        return 20

    @property
    def coordinates_re(self) -> re.Pattern:
        """ISO 6709 style coordinates, e.g. +46.575707+14.395198+740"""
        return re.compile(
            r"^([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)?/?$"
        )

    @property
    def time_update_defaults(self) -> int:
        """Time in seconds to update maps from live sources"""
        return 1800

    @property
    def db_path(self) -> pathlib.Path:
        """Path to local SQLite nanopublication store"""
        if self.nanopub_db_path is not None:
            return self.nanopub_db_path
        return self.data_dir / "nanopubs.sqlite3"

    @property
    def map_dir(self) -> pathlib.Path:
        """Location of stored default maps"""
        return self.data_dir / "maps"

    @property
    def dflt_sample_map_name(self) -> str:
        """Name of stored default sample map"""
        return "defaultSampleMap"

    @property
    def smpl_intntn_dir(self) -> pathlib.Path:
        """Location of stored default sampling intention file"""
        return self.data_dir / "smpl_intntn"

    @property
    def dflt_smpl_intntn_file(self) -> str:
        """Name of stored default sampling intention file"""
        return "defaultSamplingIntention"


settings = Settings()
