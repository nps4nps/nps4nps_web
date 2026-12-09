from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


def test_static_pages_render_cleanly(populated_db):
    client = TestClient(app)
    for path in ("/", "/documentation", "/contact"):
        resp = client.get(path)
        assert resp.status_code == 200
        assert "NPs4NPs" in resp.text

    idx = client.get("/")
    assert "Use-case &amp; dereplicated NPs explorer" in idx.text
    assert "/use-cases" in idx.text


def test_sampling_map_and_filters_offline(populated_db):
    client = TestClient(app)

    # Full synced map page
    resp = client.get("/sampling/default")
    assert resp.status_code == 200
    assert "Showing 5 of 5 samples" in resp.text
    assert "sparql/samples.rq" in resp.text

    # Filtered map page by ORCID + downstream toggle
    filtered = client.get(
        "/sampling/default",
        params={"orcid": "0000-0003-3384-5328", "has_downstream": "true"},
    )
    assert filtered.status_code == 200
    assert "Showing 1 of 5 samples" in filtered.text
    assert "https://orcid.org/0000-0003-3384-5328" in filtered.text

    # Year range filter
    year_filtered = client.get(
        "/sampling/default",
        params={"year_min": 2015, "year_max": 2015},
    )
    assert year_filtered.status_code == 200
    assert "Showing 2 of 5 samples" in year_filtered.text

    # Invalid ORCID / ecosystem raises HTTP 400 cleanly
    bad = client.get("/sampling/default", params={"orcid": "invalid-orcid"})
    assert bad.status_code == 400

    # De-bloated Leaflet iframe document checks
    doc = client.get(
        "/sampling/default/document",
        params={"orcid": "0000-0003-3384-5328"},
    )
    assert doc.status_code == 200
    assert 'id="filter-panel"' not in doc.text
    assert "biome-box" not in doc.text
    assert "ANT-2022-AF#312" in doc.text
    assert "RAF6ZmDM9XiruA835ncvbR_RiYgl6nJYmH5webooWDTHI" in doc.text
    assert "Strain: UV203" in doc.text

    # Filtered CSV export
    csv_resp = client.get(
        "/sampling/default/download",
        params={"year_min": 2015, "year_max": 2015},
    )
    assert csv_resp.status_code == 200
    lines = csv_resp.text.strip().splitlines()
    assert len(lines) == 3  # header + 2 microbial mat samples


def test_sampling_map_handles_empty_filter_results_gracefully(populated_db):
    client = TestClient(app)
    doc = client.get(
        "/sampling/default/document", params={"year_min": 1990, "year_max": 1995}
    )
    assert doc.status_code == 200
    assert (
        "No georeferenced NPs4NPs samples match the active SPARQL filters." in doc.text
    )


def test_intention_sample_page_and_csv(populated_db):
    client = TestClient(app)
    resp = client.get("/intentionSample/default")
    assert resp.status_code == 200
    assert "Intention to sample active permafrost layer" in resp.text
    assert "1 linked sample(s)" in resp.text

    csv_resp = client.get("/intentionSample/default/download")
    assert csv_resp.status_code == 200
    assert "RASghp9-h13_XzNLhZVvbi--eCx3AWOJR9pTEaMNqSIdQ" in csv_resp.text


def test_use_cases_explorer_and_entity_views(populated_db):
    client = TestClient(app)

    # Case studies tab
    cases_resp = client.get("/use-cases")
    assert cases_resp.status_code == 200
    assert "Actinokineospora sp. UV203" in cases_resp.text
    assert "Antarctic Microbial Mats" in cases_resp.text
    assert "Anthostomella pinea" in cases_resp.text
    assert "kineochelin A1" in cases_resp.text
    assert "Asteroidic acid (siderophore)" in cases_resp.text

    # Compounds tab + search & MSI filter
    comp_resp = client.get(
        "/use-cases",
        params={"tab": "compounds", "q": "retinoic", "msi": "MSI level 1"},
    )
    assert comp_resp.status_code == 200
    assert "all-trans-retinoic acid" in comp_resp.text
    assert "kineochelin A1" not in comp_resp.text

    # Producers tab
    prod_resp = client.get("/use-cases", params={"tab": "producers"})
    assert prod_resp.status_code == 200
    assert "UV203" in prod_resp.text
    assert "crude organic extract A. pinea F5 MEB" in prod_resp.text

    # Entity detail for CHEBI_15367 (all-trans-retinoic acid)
    chebi_resp = client.get(
        "/use-cases/entity",
        params={"uri": "http://purl.obolibrary.org/obo/CHEBI_15367"},
    )
    assert chebi_resp.status_code == 200
    assert "all-trans-retinoic acid" in chebi_resp.text
    assert "RAu4WpTDIx9WIM6EPsEa_pnieIOFo_ZPAnrhkHMYBHtK8" in chebi_resp.text

    # Entity detail for strain UV203
    uv203_resp = client.get(
        "/use-cases/entity",
        params={
            "uri": "https://w3id.org/np/RApQ7gUmhmqamUD4H-xDKXboccAooJ_4uZr1UPJBLupCk/microorganism"
        },
    )
    assert uv203_resp.status_code == 200
    assert "UV203" in uv203_resp.text
    assert "kineochelin A1" in uv203_resp.text

    # Unknown entity returns 404 gracefully
    missing = client.get(
        "/use-cases/entity", params={"uri": "https://example.org/missing"}
    )
    assert missing.status_code == 404
    assert "Entity not found" in missing.text

    # CSV export
    csv_resp = client.get("/use-cases/export.csv")
    assert csv_resp.status_code == 200
    assert "kineochelin A1" in csv_resp.text
    assert "all-trans-retinoic acid" in csv_resp.text


def test_use_cases_empty_db_renders_graceful_notice(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "nanopub_db_path", tmp_path / "missing.sqlite3")
    client = TestClient(app)
    resp = client.get("/use-cases")
    assert resp.status_code == 200
    assert "Local Nanopublication database not synced yet" in resp.text


def test_sampling_routes_accept_browser_form_empty_query_params(populated_db):
    client = TestClient(app)

    # Exact bug-report browser GET submission with "Any" selected for year_min/year_max
    kralova_qs = "ecosystem=&year_min=&year_max=&orcid=0000-0003-3384-5328"
    resp = client.get(f"/sampling/default?{kralova_qs}")
    assert resp.status_code == 200
    assert "Showing 1 of 5 samples" in resp.text
    assert "https://orcid.org/0000-0003-3384-5328" in resp.text
    assert "/sampling/default/document?orcid=0000-0003-3384-5328" in resp.text
    assert "/sampling/default/download?orcid=0000-0003-3384-5328" in resp.text

    doc = client.get(f"/sampling/default/document?{kralova_qs}")
    assert doc.status_code == 200
    assert "ANT-2022-AF#312" in doc.text

    csv_resp = client.get(f"/sampling/default/download?{kralova_qs}")
    assert csv_resp.status_code == 200
    assert len(csv_resp.text.strip().splitlines()) == 2

    # All-empty and whitespace-padded form submissions across all three routes
    for empty_qs in (
        "ecosystem=&year_min=&year_max=&orcid=",
        "ecosystem=%20&year_min=%20&year_max=%20&orcid=%20&has_downstream=",
    ):
        page_resp = client.get(f"/sampling/default?{empty_qs}")
        assert page_resp.status_code == 200
        assert "Showing 5 of 5 samples" in page_resp.text

        doc_resp = client.get(f"/sampling/default/document?{empty_qs}")
        assert doc_resp.status_code == 200

        dl_resp = client.get(f"/sampling/default/download?{empty_qs}")
        assert dl_resp.status_code == 200
        assert len(dl_resp.text.strip().splitlines()) == 6

    # One-sided year bound with empty string for the other bound
    one_sided = client.get(
        "/sampling/default?ecosystem=&year_min=2021&year_max=&orcid="
    )
    assert one_sided.status_code == 200
    assert "Showing 3 of 5 samples" in one_sided.text


def test_sampling_routes_return_400_on_invalid_non_empty_params(populated_db):
    client = TestClient(app)

    for path in (
        "/sampling/default",
        "/sampling/default/document",
        "/sampling/default/download",
    ):
        for bad_qs in (
            "year_min=abc",
            "year_max=abc",
            "year_min=1800",
            "has_downstream=abc",
            "ecosystem=not-a-uri",
            "orcid=invalid-orcid",
        ):
            resp = client.get(f"{path}?{bad_qs}")
            assert resp.status_code == 400, (
                f"{path}?{bad_qs} returned {resp.status_code}"
            )


def test_use_cases_accepts_browser_form_empty_query_params(populated_db):
    client = TestClient(app)

    # Submitting the Compounds filter <form> with blank inputs
    comp_resp = client.get("/use-cases?tab=compounds&q=&msi=&source_kind=")
    assert comp_resp.status_code == 200
    for expected in (
        "kineochelin A1",
        "Asteroidic acid (siderophore)",
        "all-trans-retinoic acid",
        "saxitoxin",
    ):
        assert expected in comp_resp.text

    # Empty/whitespace tab falls back cleanly to cases
    cases_resp = client.get("/use-cases?tab=&q=%20%20&msi=%20&source_kind=")
    assert cases_resp.status_code == 200
    assert "Actinokineospora sp. UV203" in cases_resp.text


def test_sampling_submit_form_coerces_empty_fields_and_rejects_invalid(monkeypatch):
    class _DummyTask:
        id = "job-123"

    captured: dict[str, object] = {}

    def _fake_delay(query: str, headers: list[str]) -> _DummyTask:
        captured["query"] = query
        captured["headers"] = headers
        return _DummyTask()

    monkeypatch.setattr("app.web.views.sampling.sample_mapping.delay", _fake_delay)

    client = TestClient(app)
    resp = client.post(
        "/sampling/submit",
        data={
            "year_min": "",
            "year_max": " ",
            "ecosystem_uri": "",
            "material_uri": "",
            "orcid": "",
            "include_drafts": "",
            "limit": "",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/sampling/job-123/waiting"
    assert "bo:Sample" in str(captured["query"])

    bad_int = client.post(
        "/sampling/submit", data={"year_min": "abc"}, follow_redirects=False
    )
    assert bad_int.status_code == 400

    bad_range = client.post(
        "/sampling/submit", data={"year_min": "1800"}, follow_redirects=False
    )
    assert bad_range.status_code == 400
