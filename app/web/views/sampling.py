import asyncio
import csv
import io
from typing import Annotated, Any
from urllib.parse import quote, urlencode

import pandas as pd
from celery.result import AsyncResult
from fastapi import (
    APIRouter,
    Form,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.celery_app import celery
from app.core.config import settings
from app.core.templates import templates
from app.db.sqlite_store import NanopubStore
from app.schemas.sample_mapping import SampleMapping
from app.services.plotting_service import create_sampling_map
from app.services.sparql_loader import (
    SparqlFilterParams,
    build_sparql_query,
    escape_sparql_iri,
    normalize_orcid,
    validate_year,
)
from app.tasks.sampling import sample_mapping
from app.web.params import BoolQuery, OptionalIntQuery, OptionalStrQuery

router = APIRouter(prefix="/sampling", tags=["views"])


def _validate_map_filters(
    ecosystem: str | None,
    year_min: int | None,
    year_max: int | None,
    orcid: str | None,
) -> tuple[str | None, int | None, int | None, str | None]:
    clean_eco: str | None = None
    if ecosystem and ecosystem.strip():
        try:
            escape_sparql_iri(ecosystem.strip())
            clean_eco = ecosystem.strip()
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=f"Invalid ecosystem URI: {exc}"
            ) from exc

    clean_ymin: int | None = None
    if year_min is not None:
        try:
            clean_ymin = validate_year(year_min)
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=f"Invalid minimum year: {exc}"
            ) from exc

    clean_ymax: int | None = None
    if year_max is not None:
        try:
            clean_ymax = validate_year(year_max)
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=f"Invalid maximum year: {exc}"
            ) from exc

    if clean_ymin is not None and clean_ymax is not None and clean_ymin > clean_ymax:
        clean_ymin, clean_ymax = clean_ymax, clean_ymin

    clean_orcid: str | None = None
    if orcid and orcid.strip():
        try:
            clean_orcid, _ = normalize_orcid(orcid.strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=f"Invalid ORCID filter: {exc}"
            ) from exc

    return clean_eco, clean_ymin, clean_ymax, clean_orcid


def _build_downstream_index(store: NanopubStore) -> dict[str, list[dict[str, str]]]:
    """Map each sample nanopub URI to downstream microorganisms, extracts, and compounds."""
    by_sample: dict[str, list[dict[str, str]]] = {}

    def _add(sample_np: str | None, kind: str, label: str, uri: str) -> None:
        if not sample_np:
            return
        bucket = by_sample.setdefault(sample_np, [])
        if not any(item["uri"] == uri and item["kind"] == kind for item in bucket):
            bucket.append({"kind": kind, "label": label, "uri": uri})

    micro_to_sample: dict[str, str] = {}
    for m in store.get_microorganisms():
        s_np = m.get("resolved_sample_np")
        if s_np:
            micro_to_sample[m["nanopub_uri"]] = s_np
            _add(
                s_np,
                "Strain",
                m.get("strain_id")
                or m.get("taxon_label")
                or m.get("label")
                or "Strain",
                m.get("entity_uri") or m["nanopub_uri"],
            )

    extract_to_sample: dict[str, str] = {}
    for ext in store.get_extracts():
        parent_np = ext.get("resolved_parent_np")
        parent_kind = ext.get("resolved_parent_kind")
        s_np: str | None = None
        if parent_kind == "sample" and parent_np:
            s_np = parent_np
        elif parent_kind == "microorganism" and parent_np:
            s_np = micro_to_sample.get(parent_np)
        if s_np:
            extract_to_sample[ext["nanopub_uri"]] = s_np
            _add(
                s_np,
                "Extract",
                ext.get("extract_id") or ext.get("label") or "Extract",
                ext.get("entity_uri") or ext["nanopub_uri"],
            )

    for d in store.get_dereplications():
        comp_label = (
            d.get("compound_display_name") or d.get("compound_label") or "Compound"
        )
        comp_target = d.get("compound_iri") or d["nanopub_uri"]
        for ref in d.get("source_refs", []):
            ref_np = ref.get("resolved_np")
            ref_kind = ref.get("kind")
            s_np = None
            if ref_kind == "sample":
                s_np = ref_np
            elif ref_kind == "microorganism" and ref_np:
                s_np = micro_to_sample.get(ref_np)
            elif ref_kind == "extract" and ref_np:
                s_np = extract_to_sample.get(ref_np)
            if s_np:
                _add(s_np, "Compound", comp_label, comp_target)

    return by_sample


def _query_filtered_samples(
    store: NanopubStore,
    *,
    ecosystem: str | None,
    year_min: int | None,
    year_max: int | None,
    orcid: str | None,
    has_downstream: bool,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, str]]]]:
    samples = store.get_samples(
        ecosystem_uri=ecosystem,
        year_min=year_min,
        year_max=year_max,
        orcid=orcid,
    )
    downstream_idx = _build_downstream_index(store)
    if has_downstream:
        samples = [
            s
            for s in samples
            if downstream_idx.get(s["nanopub_uri"]) or s.get("resolved_intention_np")
        ]
    return samples, downstream_idx


def _samples_to_map_df(
    samples: list[dict[str, Any]],
    downstream_idx: dict[str, list[dict[str, str]]],
) -> pd.DataFrame:
    if not samples:
        return pd.DataFrame()
    rows = []
    for s in samples:
        rows.append(
            {
                "np": s["nanopub_uri"],
                "sample": s.get("entity_uri"),
                "label": s.get("label") or "Sample",
                "sample_id": s.get("sample_id"),
                "date": pd.to_datetime(s.get("timepoint"), errors="coerce"),
                "timepoint": s.get("timepoint"),
                "year": s.get("sample_year"),
                "lat": s["lat"],
                "lng": s["lng"],
                "altitude": s.get("altitude"),
                "ecosystem": s.get("ecosystem_uri"),
                "ecosystem_label": s.get("ecosystem_label") or "unknown biome",
                "material": s.get("material_uri"),
                "material_label": s.get("material_label"),
                "purpose": s.get("purpose_uri"),
                "purpose_label": s.get("purpose_label"),
                "creator_orcid": s.get("creator_orcid"),
                "creator_orcid_uri": s.get("creator_orcid_uri"),
                "creator_name": s.get("creator_name"),
                "resolved_intention_np": s.get("resolved_intention_np"),
                "downstream_records": downstream_idx.get(s["nanopub_uri"], []),
            }
        )
    return pd.DataFrame(rows)


def _filter_query_string(
    *,
    ecosystem: str | None,
    year_min: int | None,
    year_max: int | None,
    orcid: str | None,
    has_downstream: bool,
) -> str:
    pairs: dict[str, str] = {}
    if ecosystem:
        pairs["ecosystem"] = ecosystem
    if year_min is not None:
        pairs["year_min"] = str(year_min)
    if year_max is not None:
        pairs["year_max"] = str(year_max)
    if orcid:
        pairs["orcid"] = orcid
    if has_downstream:
        pairs["has_downstream"] = "true"
    return urlencode(pairs)


@router.get("/default", include_in_schema=False, response_class=HTMLResponse)
async def get_default_map_sample(
    request: Request,
    ecosystem: OptionalStrQuery = None,
    year_min: OptionalIntQuery = None,
    year_max: OptionalIntQuery = None,
    orcid: OptionalStrQuery = None,
    has_downstream: BoolQuery = False,
):
    """Render the SPARQL-restricted, de-bloated NPs4NPs sampling map."""
    store = NanopubStore(settings.db_path)
    if not store.has_data():
        raise HTTPException(
            status_code=503,
            detail="Nanopublication cache is not populated yet - run sync-nanopubs or check back shortly.",
        )

    clean_eco, clean_ymin, clean_ymax, clean_orcid = _validate_map_filters(
        ecosystem, year_min, year_max, orcid
    )
    samples, _ = _query_filtered_samples(
        store,
        ecosystem=clean_eco,
        year_min=clean_ymin,
        year_max=clean_ymax,
        orcid=clean_orcid,
        has_downstream=has_downstream,
    )
    options = store.get_sample_filter_options()
    meta = store.get_sync_metadata() or {}
    qs = _filter_query_string(
        ecosystem=clean_eco,
        year_min=clean_ymin,
        year_max=clean_ymax,
        orcid=clean_orcid,
        has_downstream=has_downstream,
    )
    sparql_params = SparqlFilterParams(
        ecosystem_uri=clean_eco,
        year_min=clean_ymin,
        year_max=clean_ymax,
        orcid=clean_orcid,
    )
    rendered_query = build_sparql_query("samples", params=sparql_params)
    yasgui_url = (
        "https://query.nanopub.univie.ac.at/tools/full/yasgui.html#query="
        + quote(rendered_query, safe="")
    )

    return templates.TemplateResponse(
        request=request,
        name="sample-map-results.html",
        context={
            "data": meta.get("synced_at"),
            "endpoint": meta.get("endpoint") or settings.nanopublication_endpoint,
            "query": rendered_query,
            "yasgui_url": yasgui_url,
            "shown_count": len(samples),
            "total_count": options["total_samples"],
            "filter_options": options,
            "active_filters": {
                "ecosystem": clean_eco or "",
                "year_min": clean_ymin,
                "year_max": clean_ymax,
                "orcid": clean_orcid or "",
                "has_downstream": has_downstream,
            },
            "iframe_url": f"/sampling/default/document?{qs}"
            if qs
            else "/sampling/default/document",
            "download_url": f"/sampling/default/download?{qs}"
            if qs
            else "/sampling/default/download",
        },
    )


@router.get("/default/document", include_in_schema=False, response_class=HTMLResponse)
async def default_sampling_document(
    ecosystem: OptionalStrQuery = None,
    year_min: OptionalIntQuery = None,
    year_max: OptionalIntQuery = None,
    orcid: OptionalStrQuery = None,
    has_downstream: BoolQuery = False,
):
    """Render the filtered Leaflet/Folium HTML document for the map iframe."""
    store = NanopubStore(settings.db_path)
    if not store.has_data():
        raise HTTPException(status_code=404, detail="Sampling data not available")

    clean_eco, clean_ymin, clean_ymax, clean_orcid = _validate_map_filters(
        ecosystem, year_min, year_max, orcid
    )
    samples, downstream_idx = _query_filtered_samples(
        store,
        ecosystem=clean_eco,
        year_min=clean_ymin,
        year_max=clean_ymax,
        orcid=clean_orcid,
        has_downstream=has_downstream,
    )
    df = _samples_to_map_df(samples, downstream_idx)
    html = create_sampling_map(df)
    return HTMLResponse(content=html, headers={"Cache-Control": "no-store"})


@router.get("/default/download", include_in_schema=False)
async def default_sampling_download(
    ecosystem: OptionalStrQuery = None,
    year_min: OptionalIntQuery = None,
    year_max: OptionalIntQuery = None,
    orcid: OptionalStrQuery = None,
    has_downstream: BoolQuery = False,
):
    """Export the active SPARQL-restricted sample set as CSV with Trusty URIs."""
    store = NanopubStore(settings.db_path)
    if not store.has_data():
        raise HTTPException(status_code=404, detail="Sampling data not available")

    clean_eco, clean_ymin, clean_ymax, clean_orcid = _validate_map_filters(
        ecosystem, year_min, year_max, orcid
    )
    samples, _ = _query_filtered_samples(
        store,
        ecosystem=clean_eco,
        year_min=clean_ymin,
        year_max=clean_ymax,
        orcid=clean_orcid,
        has_downstream=has_downstream,
    )

    buf = io.StringIO()
    fieldnames = [
        "nanopub_uri",
        "sample_id",
        "label",
        "timepoint",
        "sample_year",
        "lat",
        "lng",
        "altitude",
        "ecosystem_label",
        "ecosystem_uri",
        "material_label",
        "material_uri",
        "purpose_label",
        "creator_orcid",
        "creator_name",
        "resolved_intention_np",
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for s in samples:
        writer.writerow({k: s.get(k) for k in fieldnames})

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="nps4nps-samples.csv"'},
    )


@router.get("/", include_in_schema=False, response_class=HTMLResponse)
async def get_map_sample(request: Request):
    """Route to trigger an on-demand Celery live SPARQL map refresh."""
    return templates.TemplateResponse(request=request, name="sample-map-get.html")


@router.post("/submit", include_in_schema=False, response_class=RedirectResponse)
async def submit_map_sample(p: Annotated[SampleMapping, Form()]):
    """Dispatch Celery task to query live SPARQL endpoint and build map."""
    try:
        query = p.query
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    task = sample_mapping.delay(query, p.headers)
    return RedirectResponse(
        url=f"{router.prefix}/{task.id}/waiting",
        status_code=303,
    )


@router.get("/{job_id}/waiting", include_in_schema=False, response_class=HTMLResponse)
async def waiting_map_sample(request: Request, job_id: str):
    """Serve the waiting page for long-running Celery jobs."""
    return templates.TemplateResponse(
        request=request,
        name="sample-map-waiting.html",
        context={"job_id": job_id},
    )


@router.websocket("/ws/jobs/{job_id}")
async def job_websocket(websocket: WebSocket, job_id: str):
    """Poll Celery task state over WebSocket."""
    await websocket.accept()
    try:
        task = AsyncResult(job_id, app=celery)
        while True:
            state = await asyncio.to_thread(
                lambda: {"state": task.state, "info": task.info}
            )
            await websocket.send_json(state)
            if state["state"] in ("SUCCESS", "FAILURE", "REVOKED"):
                break
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        pass


@router.get("/{job_id}/results", include_in_schema=False, response_class=HTMLResponse)
async def job_results(request: Request, job_id: str):
    """Serve an on-demand Celery sampling map result."""
    task = AsyncResult(job_id, app=celery)
    if task.state != "SUCCESS":
        raise HTTPException(status_code=409, detail="Map is not ready yet")
    return templates.TemplateResponse(
        request=request,
        name="sample-map-results.html",
        context={
            "job_id": task.id,
            "query": task.result["query"],
            "yasgui_url": (
                "https://query.nanopub.univie.ac.at/tools/full/yasgui.html#query="
                + quote(task.result["query"], safe="")
            ),
        },
    )


@router.get("/{job_id}/document", include_in_schema=False, response_class=HTMLResponse)
async def sampling_document(job_id: str):
    """Return HTML map generated by a Celery task."""
    task = AsyncResult(job_id, app=celery)
    if task.state != "SUCCESS":
        raise HTTPException(404, "Map not available")
    return HTMLResponse(content=task.result["html"])


@router.get("/{job_id}/download", include_in_schema=False)
async def sampling_download(job_id: str):
    """Download CSV output generated by a Celery task."""
    task_result = AsyncResult(job_id, app=celery)
    if not task_result.ready():
        raise HTTPException(
            status_code=409,
            detail="Sampling data collection not finished.",
        )
    if task_result.failed():
        raise HTTPException(
            status_code=500,
            detail="Sampling data collection failed.",
        )
    result = task_result.result
    return Response(
        content=result["csv"],
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="sampling-{job_id}.csv"'
        },
    )
