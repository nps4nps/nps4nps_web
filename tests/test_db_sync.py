import json

from app.db.sqlite_store import NanopubStore
from app.services.sync_service import sync_all_nanopubs
from tests.conftest import FIXTURES_DIR


def test_offline_sync_populates_all_tables_with_trusty_uris_and_orcids(populated_db):
    db_path, report = populated_db
    assert report.counts == {
        "sampling_intentions": 2,
        "samples": 5,
        "microorganisms": 2,
        "extracts": 1,
        "dereplications": 4,
    }
    assert report.diagnostics["dropped_invalid_coordinates"] == 1
    assert report.diagnostics["linked_samples_to_intentions"] == 1
    assert report.diagnostics["linked_microorganisms_to_samples"] == 2
    assert report.diagnostics["linked_extracts_to_parents"] == 1
    assert report.diagnostics["unresolved_dereplication_refs"] == 1

    store = NanopubStore(db_path)
    assert store.has_data()

    for getter in (
        store.get_sampling_intentions,
        store.get_samples,
        store.get_microorganisms,
        store.get_extracts,
        store.get_dereplications,
    ):
        rows = getter()
        assert rows
        for row in rows:
            assert row["nanopub_uri"].startswith("https://w3id.org/np/RA")
            assert row["creator_orcid"] is not None


def test_deduplication_and_cross_link_resolution(populated_db):
    db_path, _ = populated_db
    store = NanopubStore(db_path)

    # Multi-row sampling intention deduplicates materials and purposes cleanly
    intentions = {r["nanopub_uri"]: r for r in store.get_sampling_intentions()}
    ant_int = intentions[
        "https://w3id.org/np/RASghp9-h13_XzNLhZVvbi--eCx3AWOJR9pTEaMNqSIdQ"
    ]
    assert len(ant_int["materials"]) == 2
    assert len(ant_int["purposes"]) == 2
    assert ant_int["geo_id"] == "6620713"

    # Austrian sample linking to superseded .../association resolves to RA9i2LtG...
    samples = {r["nanopub_uri"]: r for r in store.get_samples()}
    at_sample = samples[
        "https://w3id.org/np/RA3nbGfSCtXe2M8XShBP78meotyewL0MNXRq7eaHM4u3E"
    ]
    assert (
        at_sample["resolved_intention_np"]
        == "https://w3id.org/np/RA9i2LtGuj-4evevaUMpYtWwPzowQBLQfg_xytOD-fDY0"
    )
    assert "https://w3id.org/np/RA_BAD_COORDS_SAMPLE" not in samples

    # UV203 deduplicates sequences and resolves source sample RAF6ZmDM...
    micros = {r["nanopub_uri"]: r for r in store.get_microorganisms()}
    uv203 = micros["https://w3id.org/np/RApQ7gUmhmqamUD4H-xDKXboccAooJ_4uZr1UPJBLupCk"]
    assert len(uv203["sequences"]) == 2
    assert (
        uv203["resolved_sample_np"]
        == "https://w3id.org/np/RAF6ZmDM9XiruA835ncvbR_RiYgl6nJYmH5webooWDTHI"
    )

    # Extract resolves to A. pinea F5 microorganism nanopub
    extracts = store.get_extracts()
    assert len(extracts) == 1
    assert extracts[0]["resolved_parent_kind"] == "microorganism"
    assert (
        extracts[0]["resolved_parent_np"]
        == "https://w3id.org/np/RAhopzn3DGdtht4TrDCwryip0hrjrungZMy_8EkAlinnU"
    )

    # Dereplications: class enrichment, multi-sample links, and unresolved class ref
    dereps = {r["nanopub_uri"]: r for r in store.get_dereplications()}
    kineo = dereps["https://w3id.org/np/RAn23xrkCbw291iri2LqdmC1vEiCNqvl-ggqq3MZ3GfLM"]
    assert kineo["compound_display_name"] == "kineochelin A1"
    assert len(kineo["evidences"]) == 2
    assert kineo["msi_level"] == "MSI level 1"

    asteroidic = dereps[
        "https://w3id.org/np/RA3pcpiJgDza24nwEhu-88o99gxf9sMJnXX9fcszIekoQ"
    ]
    assert asteroidic["compound_display_name"] == "Asteroidic acid (siderophore)"
    assert "pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/135520718/PNG" in (
        asteroidic["structure_image_url"] or ""
    )

    retinoic = dereps[
        "https://w3id.org/np/RAzhkG2yiFMvoLMlXpso2uK2bI-O_GoYO6Sl1b75qbc10"
    ]
    assert len(retinoic["source_refs"]) == 2
    assert {r["kind"] for r in retinoic["source_refs"]} == {"sample"}

    saxitoxin = dereps[
        "https://w3id.org/np/RALw_9m3G3yQINXayEBS2ge5PjI0hcJW1oozeL1UvGpqw"
    ]
    assert len(saxitoxin["source_refs"]) == 1
    assert saxitoxin["source_refs"][0]["kind"] == "unresolved"
    assert saxitoxin["source_refs"][0]["resolved_np"] is None


def test_re_sync_atomically_removes_retracted_records(tmp_path):
    db_file = tmp_path / "resync.sqlite3"

    def _runner_full(query: str, endpoint: str):
        for name in (
            "sampling_intentions",
            "samples",
            "microorganisms",
            "extracts",
            "dereplications",
        ):
            if (
                (name == "sampling_intentions" and "bo:samplingIntention" in query)
                or (name == "samples" and "bo:Sample" in query)
                or (name == "microorganisms" and "obo:NCIT_C14329" in query)
                or (name == "extracts" and "obo:NCIT_C82948" in query)
                or (name == "dereplications" and "obo:CHEBI_26619" in query)
            ):
                return json.loads(
                    (FIXTURES_DIR / f"{name}.json").read_text(encoding="utf-8")
                )
        raise AssertionError("unexpected query")

    sync_all_nanopubs(db_path=db_file, query_runner=_runner_full)
    store = NanopubStore(db_file)
    assert len(store.get_dereplications()) == 4

    def _runner_after_retraction(query: str, endpoint: str):
        payload = _runner_full(query, endpoint)
        if "obo:CHEBI_26619" in query:
            payload["results"]["bindings"] = [
                b
                for b in payload["results"]["bindings"]
                if b["np"]["value"]
                != "https://w3id.org/np/RALw_9m3G3yQINXayEBS2ge5PjI0hcJW1oozeL1UvGpqw"
            ]
        return payload

    sync_all_nanopubs(db_path=db_file, query_runner=_runner_after_retraction)
    assert len(store.get_dereplications()) == 3
