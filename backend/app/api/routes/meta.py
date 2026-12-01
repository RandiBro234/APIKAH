"""Metadata run terbaru."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ...core.config import settings
from ...core.db import get_db
from ...repositories import queries
from ...schemas.risk import MetaResponse
from ...services import r2_store
from ..helpers import to_local_iso

router = APIRouter(tags=["meta"])


@router.get("/meta", response_model=MetaResponse)
def get_meta(db: Session = Depends(get_db)) -> MetaResponse | Response:
    if r2_store.configured():
        try:
            payload = r2_store.get_json("meta.json")
        except r2_store.R2ObjectNotFound as exc:
            raise HTTPException(status_code=503, detail="Belum ada prediksi") from exc
        except (r2_store.R2Unavailable, r2_store.R2NotConfigured) as exc:
            raise HTTPException(status_code=503, detail="Sumber data tidak dapat diakses") from exc
        return JSONResponse(
            content=payload,
            headers={"Cache-Control": "public, s-maxage=300, stale-while-revalidate=60"},
        )

    run = queries.latest_successful_run(db)
    if run is None:
        raise HTTPException(status_code=404, detail="Belum ada run prediksi")
    latest_hotspot = queries.latest_hotspot_at(db)
    return MetaResponse(
        generated_at=to_local_iso(run.generated_at),
        data_hotspot_latest_at=to_local_iso(latest_hotspot) if latest_hotspot else None,
        model_version=run.model_version,
        data_version=run.data_version,
        stale_after_hours=settings.stale_after_hours,
        is_sample=False,
        status=run.status,
        horizons=list(run.horizons or []),
    )
