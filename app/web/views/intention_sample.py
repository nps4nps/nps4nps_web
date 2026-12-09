import csv
import io
from datetime import date

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.core.templates import templates
from app.db.sqlite_store import NanopubStore
from app.services.sparql_loader import build_sparql_query

router = APIRouter(prefix="/intentionSample", tags=["views"])


def _annotate_intentions(store: NanopubStore) -> list[dict]:
    intentions = store.get_sampling_intentions()
    samples = store.get_samples()
    sample_counts: dict[str, int] = {}
    for s in samples:
        target = s.get("resolved_intention_np")
        if target:
            sample_counts[target] = sample_counts.get(target, 0) + 1

    today_iso = date.today().isoformat()
    enriched = []
    for item in intentions:
        start_d = item.get("start_date") or ""
        end_d = item.get("end_date") or ""
        if end_d and end_d < today_iso:
            status = "completed"
        elif start_d and start_d > today_iso:
            status = "upcoming"
        else:
            status = "active"
        enriched.append(
            {
                **item,
                "status": status,
                "linked_sample_count": sample_counts.get(item["nanopub_uri"], 0),
            }
        )
    return enriched


@router.get("/default", include_in_schema=False, response_class=HTMLResponse)
async def get_default_intention_sample(request: Request):
    """Display sampling intentions loaded strictly from Nanopub SQLite store."""
    store = NanopubStore(settings.db_path)
    if not store.has_data():
        raise HTTPException(
            status_code=503,
            detail="Sampling intention data not available - run sync-nanopubs or check back later",
        )

    meta = store.get_sync_metadata() or {}
    intentions = _annotate_intentions(store)
    return templates.TemplateResponse(
        request=request,
        name="sampling_intention.html",
        context={
            "updated": meta.get("synced_at"),
            "intentions": intentions,
            "query": build_sparql_query("sampling_intentions"),
        },
    )


@router.get("/default/download")
async def default_intention_sample_download():
    """Download declared sampling campaigns from the Nanopub-only SQLite store."""
    store = NanopubStore(settings.db_path)
    if not store.has_data():
        raise HTTPException(
            status_code=404, detail="Sampling intention data not available"
        )

    intentions = _annotate_intentions(store)
    buf = io.StringIO()
    fieldnames = [
        "nanopub_uri",
        "label",
        "status",
        "start_date",
        "end_date",
        "geo_id",
        "geo_url",
        "ecosystem_label",
        "ecosystem_uri",
        "materials",
        "purposes",
        "creator_orcid",
        "creator_name",
        "linked_sample_count",
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for row in intentions:
        writer.writerow(
            {
                "nanopub_uri": row["nanopub_uri"],
                "label": row.get("label"),
                "status": row["status"],
                "start_date": row.get("start_date"),
                "end_date": row.get("end_date"),
                "geo_id": row.get("geo_id"),
                "geo_url": row.get("geo_url"),
                "ecosystem_label": row.get("ecosystem_label"),
                "ecosystem_uri": row.get("ecosystem_uri"),
                "materials": "; ".join(
                    m.get("label") or m.get("uri") or ""
                    for m in row.get("materials", [])
                ),
                "purposes": "; ".join(
                    p.get("label") or p.get("uri") or ""
                    for p in row.get("purposes", [])
                ),
                "creator_orcid": row.get("creator_orcid"),
                "creator_name": row.get("creator_name"),
                "linked_sample_count": row.get("linked_sample_count", 0),
            }
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="declared-sampling-campaigns.csv"'
        },
    )
