import json

import pandas as pd
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from app.core.config import settings
from app.core.templates import templates
from app.schemas.intention_sample import IntentionSample

router = APIRouter(prefix="/intentionSample", tags=["views"])


@router.get("/default", include_in_schema=False, response_class=HTMLResponse)
async def get_default_intention_sample(request: Request):
    """Reload sampling intentions every n minutes"""
    dlft_json = settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.json"
    dlft_csv = settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.csv"

    if not dlft_json.exists() or not dlft_csv.exists():
        raise HTTPException(
            status_code=503,
            detail="Sampling intention data not available - check back later",
        )

    with open(dlft_json) as f:
        data = json.load(f)

    df = pd.read_csv(dlft_csv)

    return templates.TemplateResponse(
        "sampling_intention.html",
        {
            "request": request,
            "updated": data["last_updated"],
            "content": df.to_dict(orient="index"),
            "query": IntentionSample().query,
        },
    )


@router.get("/default/download")
async def default_intention_sample_download():
    """Download the raw (filtered) sampling intention data"""
    dlft_csv = settings.smpl_intntn_dir / f"{settings.dflt_smpl_intntn_file}.csv"

    if not dlft_csv.exists():
        raise HTTPException(status_code=404, detail="CSV not available")

    return FileResponse(
        path=dlft_csv,
        media_type="text/csv",
        filename="declared-sampling-campaigns.csv",
    )
