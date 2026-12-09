import pytest

from app.schemas.intention_sample import IntentionSample
from app.schemas.sample_mapping import DefaultSampleMapping, SampleMapping
from app.services.sparql_loader import (
    ALLOWED_QUERY_NAMES,
    SparqlFilterParams,
    build_sparql_query,
    escape_sparql_iri,
    escape_sparql_literal,
    load_sparql_template,
    normalize_orcid,
    validate_limit,
    validate_year,
)


def test_all_rq_files_exist_and_have_retraction_and_template_guards():
    expected_kinds = {
        "samples": "RAgCh57tYtg-fTQeVwGwRGETodFYIjaY9KuXGRcSM1NPw/templateKind",
        "sampling_intentions": "RAX1sVMU6z8BS41dsoXFktK6K5Vw0QgZ4vmAEWANhFiqs/templateKind",
        "microorganisms": "RAyqTyJN6BBXFVOArX3TyxHKjMXXLQ5UKTfFUEfUbfd-M/templateKind",
        "extracts": "RAgnAJHYmF1Bdpoz_MaOs94cRf_-vgFrcRZUQfETs5Jtk/templateKind",
        "dereplications": "RAIarH93VmLikE1JU6Esg5z2E80ClLsq5-7d4xt3KEYSQ/templateKind",
    }
    assert set(expected_kinds) == ALLOWED_QUERY_NAMES

    for qname, kind_fragment in expected_kinds.items():
        text = load_sparql_template(qname)
        assert "npx:invalidates ?np" in text
        assert "npx:supersedes ?np" in text
        assert "npa:hasValidSignatureForPublicKeyHash" in text
        assert "npx:ExampleNanopub" in text
        assert "npx:DraftNanopub" in text
        assert kind_fragment in text
        assert "https://w3id.org/spaces/zdouclab" in text
        assert "https://w3id.org/spaces/biodiversity" in text


def test_samples_rq_enforces_numeric_coordinates_and_drops_placeholders():
    rendered = build_sparql_query("samples")
    assert "kpxl:hasLocationCoordinates ?coordinates" in rendered
    assert "REGEX(" in rendered
    assert "FILTER NOT EXISTS { ?np npx:hasNanopubType npx:DraftNanopub . }" in rendered
    assert "# {{FILTERS}}" not in rendered
    assert "# {{LIMIT}}" not in rendered
    assert "# {{DRAFT_FILTER}}" not in rendered


def test_include_drafts_and_limit_and_filters_render_safely():
    params = SparqlFilterParams(
        year_min=2020,
        year_max=2026,
        ecosystem_uri="http://purl.obolibrary.org/obo/ENVO_01001904",
        material_uri="http://purl.obolibrary.org/obo/BTO_0003809",
        orcid="0000-0003-3384-5328",
        search='polar "desert" \\ sample',
        include_drafts=True,
        limit=25,
    )
    rendered = build_sparql_query("samples", params=params)
    assert "# Draft nanopublications included" in rendered
    assert (
        "FILTER NOT EXISTS { ?np npx:hasNanopubType npx:DraftNanopub . }"
        not in rendered
    )
    assert "https://orcid.org/0000-0003-3384-5328" in rendered
    assert "<http://purl.obolibrary.org/obo/ENVO_01001904>" in rendered
    assert "<http://purl.obolibrary.org/obo/BTO_0003809>" in rendered
    assert "xsd:integer(SUBSTR(STR(?timepoint), 1, 4)) >= 2020" in rendered
    assert "xsd:integer(SUBSTR(STR(?timepoint), 1, 4)) <= 2026" in rendered
    assert r"polar \"desert\" \\ sample" in rendered
    assert rendered.rstrip().endswith("LIMIT 25")


@pytest.mark.parametrize(
    "bad_uri",
    [
        "http://example.org/> } INSERT DATA { <a> <b> <c>",
        "ftp://example.org/resource",
        "https://example.org/has space",
        "https://example.org/semi;colon",
        "",
    ],
)
def test_escape_sparql_iri_rejects_injection(bad_uri):
    with pytest.raises(ValueError):
        escape_sparql_iri(bad_uri)


@pytest.mark.parametrize(
    "bad_orcid",
    [
        "not-an-orcid",
        "0000-0003-3384-5328> } ; DROP ALL",
        "https://evil.org/0000-0003-3384-5328",
        "1234",
    ],
)
def test_normalize_orcid_rejects_invalid_inputs(bad_orcid):
    with pytest.raises(ValueError):
        normalize_orcid(bad_orcid)


def test_normalize_orcid_supports_x_checksum_and_url():
    bare, url = normalize_orcid("https://orcid.org/0009-0000-0689-041x")
    assert bare == "0009-0000-0689-041X"
    assert url == "https://orcid.org/0009-0000-0689-041X"


@pytest.mark.parametrize("bad_year", [1800, 2200, "2026; DROP", True])
def test_validate_year_rejects_out_of_range_or_invalid(bad_year):
    with pytest.raises(ValueError):
        validate_year(bad_year)


@pytest.mark.parametrize("bad_limit", [0, -1, 10001, "10; DROP", True])
def test_validate_limit_rejects_out_of_range_or_invalid(bad_limit):
    with pytest.raises(ValueError):
        validate_limit(bad_limit)


def test_escape_sparql_literal_escapes_special_chars():
    assert escape_sparql_literal('a"b\\c\nd') == '"a\\"b\\\\c\\nd"'


def test_schema_models_delegate_to_rq_files():
    default_q = DefaultSampleMapping().query
    filtered_q = SampleMapping(orcid="0000-0003-3384-5328", limit=10).query
    intent_q = IntentionSample().query

    assert "bo:Sample" in default_q
    assert "0000-0003-3384-5328" in filtered_q
    assert "LIMIT 10" in filtered_q
    assert "bo:samplingIntention" in intent_q
