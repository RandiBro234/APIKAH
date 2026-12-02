"""Prediksi kelas risiko per kabupaten/kota."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ...core.config import settings
from ...core.db import get_db
from ...repositories import queries
from ...schemas.risk import Horizon, RegionalPredictionCollection
from ..helpers import to_local_iso

router = APIRouter(tags=["predictions"])


@router.get("/predictions/{horizon}", response_model=RegionalPredictionCollection)
def get_predictions(
    horizon: Horizon,
    region_code: str | None = Query(default=None, min_length=1),
    db: Session = Depends(get_db),
) -> RegionalPredictionCollection:
    run = queries.latest_operational_run(db) or queries.latest_successful_run(db)
    if run is None:
        raise HTTPException(status_code=404, detail="Belum ada run prediksi")
    if run.metrics.get("is_historical"):
        raise HTTPException(status_code=404, detail="Run ini historis dan tidak memuat prediksi kabupaten")
    rows = queries.regional_predictions(db, run.run_id, horizon, region_code)
    generated_at = run.generated_at
    age_hours = (datetime.now(timezone.utc) - generated_at).total_seconds() / 3600
    return RegionalPredictionCollection(
        generated_at=to_local_iso(generated_at),
        model_version=run.model_version,
        is_stale=age_hours > settings.stale_after_hours,
        predictions=[
            {
                "region_code": row.region_code,
                "region_name": row.region_name,
                "horizon": row.horizon,
                "target_start_date": row.target_start_date,
                "target_end_date": row.target_end_date,
                "predicted_class": row.predicted_class,
                "level": row.predicted_class + 1,
            }
            for row in rows
        ],
    )
