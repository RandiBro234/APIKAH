"""Liveness endpoint."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import RedirectResponse

from ...schemas.risk import HealthResponse

router = APIRouter(tags=["system"])


@router.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"service": "apikah-api", "docs": "/docs", "health": "/health"}


@router.get("/document", include_in_schema=False)
@router.get("/documents", include_in_schema=False)
def docs_redirect() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="apikah-api")
