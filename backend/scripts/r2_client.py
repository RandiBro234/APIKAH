"""Klien kecil untuk Cloudflare R2 lewat S3 API.

Dipakai bersama oleh `check_r2.py`, `upload_model.py`, dan skrip data lake lain.
Tidak mencetak nilai rahasia. Semua kredensial dibaca dari environment, lalu
dari `.env` di root repo atau `backend/.env` bila variabelnya belum ada.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

REQUIRED = (
    "R2_ENDPOINT",
    "R2_BUCKET",
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
)


def load_env_file(path: Path) -> None:
    """Muat `.env` sederhana tanpa menimpa environment yang sudah ada."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_env() -> None:
    load_env_file(REPO_ROOT / ".env")
    load_env_file(REPO_ROOT / "backend" / ".env")


def missing_env() -> list[str]:
    return [key for key in REQUIRED if not os.environ.get(key)]


def mask(value: str) -> str:
    """Tampilkan panjang dan empat karakter terakhir saja."""
    if len(value) <= 4:
        return "*" * len(value)
    return f"{'*' * 8}{value[-4:]} (len={len(value)})"


def make_client():
    """Buat klien S3 untuk R2. Gagal tertutup bila boto3 tidak ada."""
    import boto3
    from botocore.config import Config

    load_env()
    absent = missing_env()
    if absent:
        raise SystemExit("GAGAL: variabel belum diisi: " + ", ".join(absent))

    endpoint = os.environ["R2_ENDPOINT"]
    if "<account-id>" in endpoint:
        raise SystemExit(
            "GAGAL: R2_ENDPOINT masih placeholder. Ganti dengan endpoint akun R2."
        )

    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name="auto",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
    )


def bucket_name() -> str:
    return os.environ["R2_BUCKET"]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def upload_file(client, key: str, path: Path, content_type: str) -> int:
    client.upload_file(
        str(path),
        bucket_name(),
        key,
        ExtraArgs={"ContentType": content_type},
    )
    return path.stat().st_size


def object_size(client, key: str) -> int | None:
    """Ukuran objek di bucket, atau None bila belum ada."""
    from botocore.exceptions import ClientError

    try:
        response = client.head_object(Bucket=bucket_name(), Key=key)
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code", "")
        if code in {"404", "NoSuchKey", "NotFound"}:
            return None
        raise
    return int(response["ContentLength"])


def download_bytes(client, key: str) -> bytes:
    response = client.get_object(Bucket=bucket_name(), Key=key)
    return response["Body"].read()
