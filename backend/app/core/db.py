"""Koneksi database dan dependency FastAPI."""
from __future__ import annotations

import os
from collections.abc import Generator

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from .config import settings

_pool_options: dict[str, object] = (
    {"poolclass": NullPool}
    if os.getenv("VERCEL")
    else {
        "pool_size": 5,
        "max_overflow": 5,
        "pool_recycle": 300,
        "pool_timeout": 30,
    }
)

engine = (
    create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"prepare_threshold": None},
        **_pool_options,
    )
    if settings.database_url
    else None
)
SessionLocal = (
    sessionmaker(bind=engine, autoflush=False, autocommit=False)
    if engine is not None
    else None
)


def get_db() -> Generator[Session, None, None]:
    if SessionLocal is None:
        raise HTTPException(status_code=503, detail="Database belum dikonfigurasi")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
