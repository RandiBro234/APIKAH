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
from ...services import r2_store
from ..helpers import cell_polygon, parse_horizon

router = APIRouter(tags=["risk"])


@router.get("/risk/{horizon}", response_model=RiskFeatureCollection)
def get_risk(
    horizon: str,
    response: Response,
    province: str | None = Query(default=None),
    level: int | None = Query(default=None, ge=1, le=4),
    db: Session = Depends(get_db),
) -> RiskFeatureCollection | Response:
    if r2_store.configured():
        key_horizon = horizon.strip().lower()
        if key_horizon not in {"h1", "h2", "h7"}:
            raise HTTPException(status_code=400, detail="Horizon harus h1, h2, atau h7")

        try:
            latest = r2_store.get_json("predictions/latest.json")
        except r2_store.R2ObjectNotFound as exc:
            raise HTTPException(status_code=503, detail="Belum ada prediksi") from exc
        except (r2_store.R2Unavailable, r2_store.R2NotConfigured) as exc:
            raise HTTPException(status_code=503, detail="Sumber data tidak dapat diakses") from exc

        if not isinstance(latest, dict):
            raise HTTPException(status_code=503, detail="Sumber data tidak dapat diakses")

        date = str(latest.get("date") or "")
        entry = (latest.get("horizons") or {}).get(key_horizon)
        if not date or not isinstance(entry, dict):
            raise HTTPException(status_code=404, detail="Data untuk horizon ini belum tersedia")

        filename = str(entry.get("file") or f"risk_{key_horizon}.geojson")
        key = f"predictions/{date}/{filename}"
        try:
            payload = r2_store.get_bytes(key)
        except r2_store.R2ObjectNotFound as exc:
            raise HTTPException(status_code=404, detail="Data untuk horizon ini belum tersedia") from exc
        except (r2_store.R2Unavailable, r2_store.R2NotConfigured) as exc:
            raise HTTPException(status_code=503, detail="Sumber data tidak dapat diakses") from exc

        return Response(
            content=payload,
            media_type="application/geo+json",
            headers={
                "Cache-Control": "public, s-maxage=300, stale-while-revalidate=60",
                "ETag": f'"{date}-{key_horizon}"',
            },
        )

    horizon_days = parse_horizon(horizon)

    if horizon_days == 0:
        response.headers["X-Data-Note"] = (
            "d0 adalah observasi hotspot; gunakan /v1/hotspots"
        )
        return RiskFeatureCollection(features=[])

    run = queries.latest_successful_run(db)
    if run is None:
        raise HTTPException(status_code=404, detail="Belum ada run prediksi")

    rows = queries.predictions_for_horizon(
        db, run.run_id, horizon_days, province=province, min_level=level
    )

    response.headers["ETag"] = f'"{run.run_id}-{horizon_days}"'
    response.headers["Cache-Control"] = "public, max-age=300, stale-while-revalidate=600"

    features = [
        RiskFeature(
            id=row.cell_id,
            properties=RiskProperties(
                cell_id=row.cell_id,
                level=row.level,
                score=row.score,
                province=row.province,
                island=row.island,
                drivers=list(row.drivers or []),
                peat_pct=row.peat_pct,
                horizon_days=row.horizon_days,
                target_date=row.target_date,
            ),
            geometry=PolygonGeometry(coordinates=cell_polygon(row.lat_c, row.lon_c)),
        )
        for row in rows
    ]
    return RiskFeatureCollection(features=features)
