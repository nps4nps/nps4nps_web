import json

from app.cli import debug_sparql, sync_nanopubs
from app.db.sqlite_store import NanopubStore


def test_sync_nanopubs_print_query_offline(capsys):
    rc = sync_nanopubs.main(
        [
            "--print-query",
            "--query",
            "samples",
            "--limit",
            "7",
            "--endpoint",
            "https://query.knowledgepixels.com/repo/full",
            "--verbose",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "samples.rq" in out
    assert "https://query.knowledgepixels.com/repo/full" in out
    assert "LIMIT 7" in out


def test_debug_sparql_print_query_and_dry_run_offline(capsys):
    rc_print = debug_sparql.main(
        [
            "dereplications",
            "--print-query",
            "--orcid",
            "0000-0003-3384-5328",
            "--limit",
            "3",
        ]
    )
    assert rc_print == 0
    out_print = capsys.readouterr().out
    assert "https://orcid.org/0000-0003-3384-5328" in out_print
    assert "LIMIT 3" in out_print

    rc_dry = debug_sparql.main(
        [
            "samples",
            "--dry-run",
            "--year-min",
            "2022",
            "--endpoint",
            "https://query.nanopub.univie.ac.at/repo/full",
        ]
    )
    assert rc_dry == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["query_name"] == "samples"
    assert "2022" in payload["query"]


def test_sync_nanopubs_dry_run_and_real_sync_with_mocked_runner(
    tmp_path, monkeypatch, fixture_query_runner, capsys
):
    monkeypatch.setattr(
        "app.services.sync_service.nanopub_query",
        lambda q, endpoint=None, timeout=None: fixture_query_runner(
            q, endpoint or "https://offline.test/repo/full"
        ),
    )

    db_file = tmp_path / "cli_sync.sqlite3"
    rc_dry = sync_nanopubs.main(
        [
            "--dry-run",
            "--db-path",
            str(db_file),
            "--endpoint",
            "https://offline.test/repo/full",
            "--verbose",
        ]
    )
    assert rc_dry == 0
    dry_summary = json.loads(capsys.readouterr().out)
    assert dry_summary["dry_run"] is True
    assert dry_summary["counts"]["samples"] == 5
    assert not db_file.exists()

    rc_real = sync_nanopubs.main(
        [
            "--db-path",
            str(db_file),
            "--endpoint",
            "https://offline.test/repo/full",
        ]
    )
    assert rc_real == 0
    real_summary = json.loads(capsys.readouterr().out)
    assert real_summary["dry_run"] is False
    assert db_file.exists()
    assert len(NanopubStore(db_file).get_dereplications()) == 4
