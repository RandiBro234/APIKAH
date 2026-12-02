"""Layer risiko per horizon sebagai GeoJSON."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from ...core.db import get_db
from ...repositories import queries
from ...schemas.risk import (
    PolygonGeometry,
    RiskFeature,
    RiskFeatureCollection,
    RiskProperties,
)
from ..helpers import cell_polygon, parse_horizon

router = APIRouter(tags=["risk"])

_RISK_CACHE_MAX = 24
_risk_cache: dict[tuple[str, int, str | None, int | None], RiskFeatureCollection] = {}


@router.get("/risk/{horizon}", response_model=RiskFeatureCollection)
def get_risk(
    horizon: str,
    response: Response,
    province: str | None = Query(default=None),
    level: int | None = Query(default=None, ge=1, le=4),
    db: Session = Depends(get_db),
) -> RiskFeatureCollection:
    horizon_days = parse_horizon(horizon)

    if horizon_days == 0:
        response.headers["X-Data-Note"] = (
            "d0 adalah observasi hotspot; gunakan /v1/hotspots"
        )
        return RiskFeatureCollection(features=[])

    run = queries.latest_operational_run(db) or queries.latest_successful_run(db)
    if run is None:
        raise HTTPException(status_code=404, detail="Belum ada run prediksi")
    if run.metrics.get("is_historical"):
        response.headers["X-Data-Status"] = "historical"
        response.headers["X-Data-As-Of"] = str(run.metrics.get("data_as_of", ""))

    response.headers["ETag"] = f'"{run.run_id}-{horizon_days}"'
    response.headers["Cache-Control"] = "public, max-age=300, stale-while-revalidate=600"

    cache_key = (run.run_id, horizon_days, province, level)
    cached = _risk_cache.get(cache_key)
    if cached is not None:
        return cached

    rows = queries.predictions_for_horizon(
        db, run.run_id, horizon_days, province=province, min_level=level
    )

    features = [
        RiskFeature(
            id=row.cell_id,
            properties=RiskProperties(
                cell_id=row.cell_id,
                level=None if run.metrics.get("is_historical") and row.level == 1 and row.score < 1e-6 else row.level,
                score=row.score,
                province=row.province,
                island=row.island,
                drivers=list(row.drivers or []),
                peat_pct=row.peat_pct,
                horizon_days=row.horizon_days,
                target_date=row.target_date,
                data_status="historical" if run.metrics.get("is_historical") else "operational",
                data_as_of=run.metrics.get("data_as_of"),
            ),
            geometry=PolygonGeometry(coordinates=cell_polygon(row.lat_c, row.lon_c)),
        )
        for row in rows
    ]
    result = RiskFeatureCollection(features=features)
    if len(_risk_cache) >= _RISK_CACHE_MAX:
        _risk_cache.clear()
    _risk_cache[cache_key] = result
    return result
