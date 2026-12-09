import csv
import io

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.core.templates import templates
from app.db.sqlite_store import NanopubStore
from app.services.sparql_loader import build_sparql_query
from app.services.usecase_service import (
    build_case_studies,
    get_entity_detail,
    get_overview_kpis,
    list_compounds,
    list_producers_and_extracts,
)
from app.web.params import OptionalStrQuery

router = APIRouter(prefix="/use-cases", tags=["views"])


@router.get("", include_in_schema=False, response_class=HTMLResponse)
async def use_cases_explorer(
    request: Request,
    tab: OptionalStrQuery = "cases",
    q: OptionalStrQuery = None,
    msi: OptionalStrQuery = None,
    source_kind: OptionalStrQuery = None,
):
    """Render the NPs4NPs Use-Case & Dereplicated Natural Products Explorer."""
    active_tab = tab if tab in {"cases", "compounds", "producers"} else "cases"
    store = NanopubStore(settings.db_path)
    has_data = store.has_data()

    kpis = (
        get_overview_kpis(store)
        if has_data
        else {
            "synced_at": None,
            "endpoint": settings.nanopublication_endpoint,
            "intentions": 0,
            "samples": 0,
            "microorganisms": 0,
            "extracts": 0,
            "dereplications": 0,
            "distinct_compounds": 0,
            "distinct_producers": 0,
        }
    )
    cases = build_case_studies(store) if has_data else []
    compounds = (
        list_compounds(store, q=q, msi=msi, source_kind=source_kind) if has_data else []
    )
    producers = (
        list_producers_and_extracts(store, q=q)
        if has_data
        else {"strains": [], "extracts": []}
    )

    return templates.TemplateResponse(
        request=request,
        name="use_cases.html",
        context={
            "has_data": has_data,
            "active_tab": active_tab,
            "q": q or "",
            "msi": msi or "",
            "source_kind": source_kind or "",
            "kpis": kpis,
            "cases": cases,
            "compounds": compounds,
            "producers": producers,
            "derep_query": build_sparql_query("dereplications"),
            "micro_query": build_sparql_query("microorganisms"),
        },
    )


@router.get("/entity", include_in_schema=False, response_class=HTMLResponse)
async def use_case_entity_detail(
    request: Request,
    uri: str = Query(..., min_length=1),
):
    """Render a Nanodash-inspired entity & provenance chain detail page."""
    store = NanopubStore(settings.db_path)
    if not store.has_data():
        raise HTTPException(
            status_code=503,
            detail="Nanopublication cache is not populated yet - run sync-nanopubs first.",
        )

    detail = get_entity_detail(store, uri)
    if detail is None:
        return templates.TemplateResponse(
            request=request,
            name="entity_detail.html",
            context={"detail": None, "requested_uri": uri},
            status_code=404,
        )

    return templates.TemplateResponse(
        request=request,
        name="entity_detail.html",
        context={"detail": detail, "requested_uri": uri},
    )


@router.get("/export.csv", include_in_schema=False)
async def use_cases_export_csv():
    """Export all dereplicated natural products with resolved provenance chains."""
    store = NanopubStore(settings.db_path)
    if not store.has_data():
        raise HTTPException(status_code=404, detail="Dereplication data not available")

    dereps = store.get_dereplications()
    buf = io.StringIO()
    fieldnames = [
        "nanopub_uri",
        "compound_display_name",
        "compound_label",
        "compound_iri",
        "chebi_id",
        "wikidata_id",
        "pubchem_cid",
        "msi_level",
        "taxon_label",
        "taxon_uri",
        "source_type_label",
        "resolved_sources",
        "evidences",
        "reference_doi",
        "creator_orcid",
        "creator_name",
        "created_at",
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for d in dereps:
        writer.writerow(
            {
                "nanopub_uri": d["nanopub_uri"],
                "compound_display_name": d.get("compound_display_name"),
                "compound_label": d.get("compound_label"),
                "compound_iri": d.get("compound_iri"),
                "chebi_id": d.get("chebi_id"),
                "wikidata_id": d.get("wikidata_id"),
                "pubchem_cid": d.get("pubchem_cid"),
                "msi_level": d.get("msi_level"),
                "taxon_label": d.get("taxon_label"),
                "taxon_uri": d.get("taxon_uri"),
                "source_type_label": d.get("source_type_label"),
                "resolved_sources": "; ".join(
                    f"{r.get('kind')}:{r.get('resolved_np') or r.get('ref_uri')}"
                    for r in d.get("source_refs", [])
                ),
                "evidences": "; ".join(
                    e.get("label") or e.get("type_uri") or ""
                    for e in d.get("evidences", [])
                ),
                "reference_doi": d.get("reference_doi"),
                "creator_orcid": d.get("creator_orcid"),
                "creator_name": d.get("creator_name"),
                "created_at": d.get("created_at"),
            }
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="nps4nps-dereplications.csv"'
        },
    )
