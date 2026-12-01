"""Pembacaan objek R2 untuk API.

API hanya membaca. Kredensial R2 tidak pernah dikirim ke frontend dan tidak
pernah masuk response. Cache kecil di memori mencegah satu instance mengunduh
objek yang sama berulang kali dalam 60 detik.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from ..core.config import settings

CACHE_TTL_SECONDS = 60

_cache: dict[str, tuple[float, bytes]] = {}
_cache_lock = threading.Lock()
_client_lock = threading.Lock()
_client = None


class R2Error(Exception):
    """Kesalahan umum saat membaca R2."""


class R2NotConfigured(R2Error):
    """Environment R2 belum lengkap."""


class R2ObjectNotFound(R2Error):
    """Objek tidak ada di bucket."""


class R2Unavailable(R2Error):
    """R2 tidak dapat diakses atau response tidak valid."""


def configured() -> bool:
    values = (
        settings.r2_endpoint,
        settings.r2_bucket,
        settings.r2_access_key_id,
        settings.r2_secret_access_key,
    )
    return all(values) and "<account-id>" not in settings.r2_endpoint


def _get_client():
    global _client
    if _client is not None:
        return _client

    if not configured():
        raise R2NotConfigured("R2 belum dikonfigurasi")

    with _client_lock:
        if _client is not None:
            return _client
        try:
            import boto3
            from botocore.config import Config
        except ImportError as exc:  # pragma: no cover - dependency deploy
            raise R2Unavailable("boto3 belum terpasang") from exc

        _client = boto3.client(
            "s3",
            endpoint_url=settings.r2_endpoint,
            region_name="auto",
            aws_access_key_id=settings.r2_access_key_id,
            aws_secret_access_key=settings.r2_secret_access_key,
            config=Config(
                signature_version="s3v4",
                retries={"max_attempts": 3},
                connect_timeout=5,
                read_timeout=15,
            ),
        )
    return _client


def _is_missing(error: Exception) -> bool:
    response = getattr(error, "response", {})
    code = str(response.get("Error", {}).get("Code", ""))
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code in {"NoSuchKey", "NotFound", "404"} or status == 404


def get_bytes(key: str) -> bytes:
    """Ambil objek mentah dari R2 dengan cache 60 detik."""
    if not configured():
        raise R2NotConfigured("R2 belum dikonfigurasi")

    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(key)
        if cached is not None and now - cached[0] < CACHE_TTL_SECONDS:
            return cached[1]

    try:
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError as exc:  # pragma: no cover - dependency deploy
        raise R2Unavailable("botocore belum terpasang") from exc

    try:
        response = _get_client().get_object(Bucket=settings.r2_bucket, Key=key)
        payload = response["Body"].read()
    except ClientError as exc:
        if _is_missing(exc):
            raise R2ObjectNotFound(key) from exc
        raise R2Unavailable(key) from exc
    except BotoCoreError as exc:
        raise R2Unavailable(key) from exc

    with _cache_lock:
        _cache[key] = (now, payload)
    return payload


def get_json(key: str) -> Any:
    """Ambil dan parse objek JSON dari R2."""
    try:
        return json.loads(get_bytes(key).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise R2Unavailable(key) from exc


def clear_cache() -> None:
    """Kosongkan cache; dipakai oleh tes."""
    with _cache_lock:
        _cache.clear()
