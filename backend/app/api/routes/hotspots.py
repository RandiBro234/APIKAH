"""Hotspot aktual 72 jam terakhir."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ...core.db import get_db
from ...repositories import queries
from ...schemas.risk import (
    HotspotFeature,
    HotspotFeatureCollection,
    HotspotProperties,
    PointGeometry,
)
from ..helpers import normalize_confidence, to_local_iso

router = APIRouter(tags=["hotspots"])

_HOTSPOTS_CACHE_MAX = 8
_hotspots_cache: dict[tuple[str, int], HotspotFeatureCollection] = {}


@router.get("/hotspots", response_model=HotspotFeatureCollection)
def get_hotspots(
    response: Response,
    hours: int = Query(default=72, ge=1, le=168),
    db: Session = Depends(get_db),
) -> HotspotFeatureCollection:
    response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=120"

    latest = queries.latest_hotspot_at(db)
    if latest is None:
        return HotspotFeatureCollection(features=[])

    cache_key = (latest.isoformat(), hours)
    cached = _hotspots_cache.get(cache_key)
    if cached is not None:
        return cached

    since = latest - timedelta(hours=hours)
    rows = queries.hotspots_since(db, since)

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
    result = HotspotFeatureCollection(features=features)
    if len(_hotspots_cache) >= _HOTSPOTS_CACHE_MAX:
        _hotspots_cache.clear()
    _hotspots_cache[cache_key] = result
    return result
