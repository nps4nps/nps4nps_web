import json
from pathlib import Path
from typing import Any

import pytest

from app.core.config import settings
from app.services.sync_service import sync_all_nanopubs

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "sparql"


def pytest_addoption(parser):
    parser.addoption(
        "--network",
        action="store_true",
        default=False,
        help="included running (slow) network calls",
    )


def pytest_configure(config):
    config.addinivalue_line("markers", "network: mark test as performing network calls")


def pytest_runtest_setup(item):
    if "network" in item.keywords and not item.config.getoption("--network"):
        pytest.skip("test requires '--network' option to run")


@pytest.fixture(autouse=True)
def block_live_network(request, monkeypatch):
    """Guarantee offline unit tests never perform accidental live network calls."""
    if "network" in request.keywords:
        return

    def _deny(*args, **kwargs):
        raise RuntimeError("Live network access is blocked during offline unit tests.")

    monkeypatch.setattr("SPARQLWrapper.SPARQLWrapper.query", _deny)
    monkeypatch.setattr("requests.sessions.Session.request", _deny)
    monkeypatch.setattr("urllib.request.urlopen", _deny)


def _match_query_name(query: str) -> str:
    if "bo:samplingIntention" in query:
        return "sampling_intentions"
    if "bo:Sample" in query:
        return "samples"
    if "obo:NCIT_C14329" in query or "bo:Microorganism" in query:
        return "microorganisms"
    if "obo:NCIT_C82948" in query:
        return "extracts"
    if "obo:CHEBI_26619" in query:
        return "dereplications"
    raise AssertionError(
        f"Unrecognized SPARQL query in offline test runner: {query[:120]}"
    )


@pytest.fixture
def fixture_query_runner():
    """Return an offline query runner serving captured JSON fixtures."""

    def _runner(query: str, endpoint: str) -> dict[str, Any]:
        qname = _match_query_name(query)
        payload = json.loads(
            (FIXTURES_DIR / f"{qname}.json").read_text(encoding="utf-8")
        )
        return payload

    return _runner


@pytest.fixture
def populated_db(tmp_path, monkeypatch, fixture_query_runner):
    """Populate a temporary SQLite store offline and point settings.nanopub_db_path to it."""
    db_file = tmp_path / "nanopubs.sqlite3"
    monkeypatch.setattr(settings, "nanopub_db_path", db_file)
    report = sync_all_nanopubs(
        db_path=db_file,
        endpoint="https://offline.test/repo/full",
        query_runner=fixture_query_runner,
    )
    return db_file, report
