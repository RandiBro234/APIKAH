"""Hotspot aktual 72 jam terakhir."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from ...core.db import get_db
from ...repositories import queries
from ...schemas.risk import (
    HotspotFeature,
    HotspotFeatureCollection,
    HotspotProperties,
    PointGeometry,
)
from ...services import r2_store
from ..helpers import normalize_confidence, to_local_iso, utcnow

router = APIRouter(tags=["hotspots"])


@router.get("/hotspots", response_model=HotspotFeatureCollection)
def get_hotspots(
    response: Response,
    hours: int = Query(default=72, ge=1, le=168),
    db: Session = Depends(get_db),
) -> HotspotFeatureCollection | Response:
    if r2_store.configured():
        try:
            payload = r2_store.get_bytes("hotspots/72h.geojson")
        except r2_store.R2ObjectNotFound as exc:
            raise HTTPException(status_code=404, detail="Data hotspot belum tersedia") from exc
        except (r2_store.R2Unavailable, r2_store.R2NotConfigured) as exc:
            raise HTTPException(status_code=503, detail="Sumber data tidak dapat diakses") from exc

        return Response(
            content=payload,
            media_type="application/geo+json",
            headers={"Cache-Control": "public, s-maxage=120, stale-while-revalidate=60"},
        )

    since = utcnow() - timedelta(hours=hours)
    rows = queries.hotspots_since(db, since)

    response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=120"

    features = [
        HotspotFeature(
            properties=HotspotProperties(
                time_local=to_local_iso(row.observed_at),
                confidence=normalize_confidence(row.confidence),
                frp=row.frp,
            ),
            geometry=PointGeometry(coordinates=[row.lon, row.lat]),
        )
        for row in rows
    ]
    return HotspotFeatureCollection(features=features)
