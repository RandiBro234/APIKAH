"""Unggah panel fitur historis atau snapshot harian ke Cloudflare R2.

Dua mode:

    --archive   semua Parquet bulanan + `_scheme.json` ke
                features/historical/panel_2012-2026-09/
    --snapshot YYYY-MM-DD
                satu tabel gabungan ke features/as_of=YYYY-MM-DD/features.parquet

Setiap berkas diunggah sebagai satu PUT (bukan multipart) agar ETag sama dengan
MD5 isi. Verifikasi membandingkan ETag dan ukuran objek, sehingga tidak perlu
mengunduh ulang 2 GB. Checksum SHA-256 seluruh berkas ditulis ke
`checksums.sha256` di prefix yang sama.

Pemakaian:
    python backend/scripts/upload_panel.py --archive --dry-run
    python backend/scripts/upload_panel.py --archive
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from r2_client import (
    REPO_ROOT,
    bucket_name,
    load_env,
    make_client,
    object_size,
    sha256_file,
    upload_file,
)

PANEL_DIR = REPO_ROOT / "data" / "features_processed" / "modeling_multihorizon_classes_frp"
ARCHIVE_PREFIX = "features/historical/panel_2012-2026-09"


def md5_of(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def put_single(client, key: str, path: Path, content_type: str) -> None:
    """PUT satu bagian agar ETag dapat dibandingkan dengan MD5 lokal."""
    with path.open("rb") as handle:
        client.put_object(
            Bucket=bucket_name(),
            Key=key,
            Body=handle,
            ContentLength=path.stat().st_size,
            ContentType=content_type,
        )


def etag_of(client, key: str) -> str:
    response = client.head_object(Bucket=bucket_name(), Key=key)
    return str(response.get("ETag", "")).strip('"')


def plan_archive(panel_dir: Path) -> list[tuple[str, Path, str]]:
    parquet = sorted(panel_dir.glob("*.parquet"))
    if not parquet:
        raise SystemExit(f"GAGAL: tidak ada Parquet di {panel_dir}")
    files: list[tuple[str, Path, str]] = [
        (path.name, path, "application/vnd.apache.parquet") for path in parquet
    ]
    scheme = panel_dir / "_scheme.json"
    if scheme.is_file():
        files.append(("_scheme.json", scheme, "application/json"))
    return files


def plan_snapshot(panel_dir: Path, snapshot: str) -> list[tuple[str, Path, str]]:
    """Gabungkan semua bulan menjadi satu Parquet untuk tanggal itu."""
    import pyarrow.dataset as ds  # noqa: PLC0415

    output = REPO_ROOT / "build" / "r2" / "panel" / f"{snapshot}.parquet"
    output.parent.mkdir(parents=True, exist_ok=True)
    dataset = ds.dataset(panel_dir, format="parquet")
    ds.write_dataset(
        dataset,
        base_dir=str(output.parent),
        basename_template=f"{snapshot}-{{i}}.parquet",
        format="parquet",
        existing_data_behavior="overwrite_or_ignore",
    )
    return [(f"{snapshot}.parquet", output, "application/vnd.apache.parquet")]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--archive", action="store_true")
    mode.add_argument("--snapshot", metavar="YYYY-MM-DD")
    parser.add_argument("--panel-dir", type=Path, default=PANEL_DIR)
    parser.add_argument("--prefix", default=ARCHIVE_PREFIX)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Unggah ulang walau ukuran dan ETag sudah cocok.",
    )
    args = parser.parse_args()

    panel_dir = args.panel_dir.resolve()
    if not panel_dir.is_dir():
        raise SystemExit(f"GAGAL: direktori panel tidak ada: {panel_dir}")

    if args.archive:
        prefix = args.prefix
        files = plan_archive(panel_dir)
    else:
        try:
            date.fromisoformat(args.snapshot)
        except ValueError:
            raise SystemExit("GAGAL: --snapshot harus berformat YYYY-MM-DD")
        prefix = f"features/as_of={args.snapshot}"
        files = plan_snapshot(panel_dir, args.snapshot)

    total = sum(path.stat().st_size for _, path, _ in files)
    print(f"prefix : {prefix}")
    print(f"berkas : {len(files)} ({total / 1e9:.2f} GB)")
    print(f"mode   : {'DRY RUN, tidak menulis' if args.dry_run else 'UNGGAH'}")

    if args.dry_run:
        for name, path, _ in files:
            print(f"  {prefix}/{name}  {path.stat().st_size} byte")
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

    def transfer(item: tuple[str, Path, str]) -> tuple[str, Path, str, bool]:
        name, path, content_type = item
        key = f"{prefix}/{name}"
        size = path.stat().st_size
        etag = md5_of(path)
        if not args.force:
            remote_size = object_size(client, key)
            if remote_size == size and etag_of(client, key) == etag:
                return name, path, "lewat (sudah sama)", True
        put_single(client, key, path, content_type)
        if object_size(client, key) != size or etag_of(client, key) != etag:
            raise RuntimeError(f"verifikasi gagal: {key}")
        return name, path, "OK", True

    done = 0
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = {pool.submit(transfer, item): item[0] for item in files}
        for future in as_completed(futures):
            name = futures[future]
            try:
                _, _, status, _ = future.result()
                done += 1
                if status != "lewat (sudah sama)":
                    print(f"  [{done}/{len(files)}] {name}  {status}")
            except Exception as error:  # noqa: BLE001
                failures.append(f"{name}: {error}")
                print(f"  GAGAL {name}: {error}")

    if failures:
        print(f"GAGAL: {len(failures)} berkas tidak terunggah.")
        for item in failures:
            print(f"  - {item}")
        return 1

    checksum_lines = [
        f"{sha256_file(path)}  {name}" for name, path, _ in files
    ]
    checksum_path = REPO_ROOT / "build" / "r2" / "panel" / "checksums.sha256"
    checksum_path.parent.mkdir(parents=True, exist_ok=True)
    checksum_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    upload_file(client, f"{prefix}/checksums.sha256", checksum_path, "text/plain; charset=utf-8")

    index = {
        "prefix": prefix,
        "files": len(files),
        "bytes": total,
        "checksums": f"{prefix}/checksums.sha256",
        "source": str(panel_dir.relative_to(REPO_ROOT)),
        "built_at": date.today().isoformat(),
    }
    index_path = REPO_ROOT / "build" / "r2" / "panel" / "index.json"
    index_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    upload_file(client, f"{prefix}/index.json", index_path, "application/json")

    print(f"SELESAI: {len(files)} berkas ({total / 1e9:.2f} GB) di {bucket_name()}/{prefix}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
