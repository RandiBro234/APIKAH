"""Unggah satu versi model ke Cloudflare R2, lalu verifikasi checksum.

Yang diunggah, berurutan:
    models/<version>/artifacts/*.ubj
    models/<version>/preprocess.json
    models/<version>/manifest.json
    models/<version>/checksums.sha256
    manifests/latest.json   (penunjuk versi aktif, ditulis terakhir)

Tidak menimpa versi lain. Bila prefix versi sudah berisi objek dengan isi
berbeda, unggah ditolak kecuali memakai `--force`.

Pemakaian:
    python backend/scripts/upload_model.py --dry-run
    python backend/scripts/upload_model.py
    python backend/scripts/upload_model.py --force
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from r2_client import (
    REPO_ROOT,
    bucket_name,
    download_bytes,
    load_env,
    make_client,
    object_size,
    sha256_bytes,
    sha256_file,
    upload_file,
)

DEFAULT_LOCAL = REPO_ROOT / "build" / "r2"
DEFAULT_VERSION = "v2026.12.1"


def content_type(path: Path) -> str:
    if path.suffix == ".json":
        return "application/json"
    if path.suffix == ".ubj":
        return "application/octet-stream"
    if path.suffix == ".sha256":
        return "text/plain; charset=utf-8"
    return "application/octet-stream"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_local(model_dir: Path, manifest: dict, preprocess: dict) -> list[tuple[str, Path]]:
    """Validasi manifest, preprocess, dan checksum lokal sebelum unggah."""
    if manifest.get("feature_count") != 49:
        raise SystemExit("GAGAL: manifest.feature_count bukan 49")
    if manifest.get("feature_hash") != preprocess.get("feature_hash"):
        raise SystemExit("GAGAL: feature_hash manifest dan preprocess berbeda")
    if preprocess.get("feature_count") != 49:
        raise SystemExit("GAGAL: preprocess.feature_count bukan 49")
    if len(preprocess.get("feature_order", [])) != 49:
        raise SystemExit("GAGAL: feature_order tidak berisi 49 fitur")

    artifacts_dir = model_dir / "artifacts"
    artifacts = sorted(artifacts_dir.glob("*.ubj"))
    if len(artifacts) != 18:
        raise SystemExit(f"GAGAL: artefak lokal {len(artifacts)} berkas, seharusnya 18")

    checksum_path = model_dir / "checksums.sha256"
    if not checksum_path.is_file():
        raise SystemExit(f"GAGAL: checksum tidak ada: {checksum_path}")

    for line in checksum_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        expected, _, relative = line.partition("  ")
        target = model_dir / relative.strip()
        if not target.is_file():
            raise SystemExit(f"GAGAL: berkas checksum tidak ada: {relative}")
        if sha256_file(target) != expected:
            raise SystemExit(f"GAGAL: checksum lokal tidak cocok: {relative}")

    files: list[tuple[str, Path]] = [
        (f"artifacts/{path.name}", path) for path in artifacts
    ]
    files.append(("preprocess.json", model_dir / "preprocess.json"))
    files.append(("manifest.json", model_dir / "manifest.json"))
    files.append(("checksums.sha256", checksum_path))
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, default=DEFAULT_LOCAL)
    parser.add_argument("--version", default=DEFAULT_VERSION)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Timpa objek yang isinya berbeda pada versi yang sama.",
    )
    args = parser.parse_args()

    local_root = args.local.resolve()
    model_dir = local_root / "models" / args.version
    latest_path = local_root / "manifests" / "latest.json"

    if not model_dir.is_dir():
        raise SystemExit(f"GAGAL: direktori model tidak ada: {model_dir}")

    manifest = read_json(model_dir / "manifest.json")
    preprocess = read_json(model_dir / "preprocess.json")
    if manifest.get("model_version") != args.version:
        raise SystemExit(
            f"GAGAL: manifest.model_version {manifest.get('model_version')!r} "
            f"tidak sama dengan --version {args.version!r}"
        )

    files = verify_local(model_dir, manifest, preprocess)
    prefix = f"models/{args.version}"
    latest = read_json(latest_path) if latest_path.is_file() else None

    total_bytes = sum(path.stat().st_size for _, path in files)
    print(f"versi      : {args.version}")
    print(f"prefix     : {prefix}")
    print(f"berkas     : {len(files)} ({total_bytes / 1e6:.1f} MB)")
    print(f"mode       : {'DRY RUN, tidak menulis' if args.dry_run else 'UNGGAH'}")

    if args.dry_run:
        for relative, path in files:
            print(f"  {prefix}/{relative}  {path.stat().st_size} byte")
        if latest:
            print(f"  manifests/latest.json  {latest_path.stat().st_size} byte")
        return 0

    load_env()
    try:
        client = make_client()
    except SystemExit as error:
        print(error)
        return 2
    except ImportError:
        print("GAGAL: boto3 belum terpasang.")
        print("Pasang dulu: python -m pip install -r backend/scripts/requirements-r2.txt")
        return 2

    conflicts = []
    for relative, path in files:
        key = f"{prefix}/{relative}"
        existing = object_size(client, key)
        if existing is None:
            continue
        if existing != path.stat().st_size:
            conflicts.append(key)
    if conflicts and not args.force:
        print("GAGAL: versi ini sudah ada dengan isi berbeda:")
        for key in conflicts:
            print(f"  - {key}")
        print("Pakai versi baru, atau jalankan ulang dengan --force bila memang menimpa.")
        return 1

    uploaded = 0
    for relative, path in files:
        key = f"{prefix}/{relative}"
        uploaded += upload_file(client, key, path, content_type(path))
        print(f"  unggah {key}  {path.stat().st_size} byte")

    print("verifikasi checksum dari bucket:")
    for relative, path in files:
        key = f"{prefix}/{relative}"
        remote = download_bytes(client, key)
        if sha256_bytes(remote) != sha256_file(path):
            print(f"  GAGAL {key}")
            return 1
        print(f"  OK {key}")

    if latest:
        upload_file(
            client,
            "manifests/latest.json",
            latest_path,
            "application/json",
        )
        print(f"  unggah manifests/latest.json  {latest_path.stat().st_size} byte")

    print(f"SELESAI: {uploaded / 1e6:.1f} MB terunggah dan terverifikasi di {bucket_name()}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
