"""Bangun manifest, preprocess, dan checksum untuk artefak model XGBoost.

Tidak menyentuh jaringan. Output disusun mengikuti layout bucket R2 sehingga
tahap unggah cukup menyalin satu direktori:

    <out>/models/<model_version>/manifest.json
    <out>/models/<model_version>/preprocess.json
    <out>/models/<model_version>/checksums.sha256
    <out>/models/<model_version>/artifacts/xgboost_<horizon>_<stage>.ubj
    <out>/manifests/latest.json

Kontrak fitur dibaca langsung dari `modeling/xgb_contract.py`. Urutan dan
`FEATURE_HASH` di sana adalah satu-satunya sumber kebenaran. Manifest menolak
dibuat jika artefak tidak lengkap atau jumlah fitur tidak cocok.

Pemakaian:
    python backend/scripts/build_model_manifest.py
    python backend/scripts/build_model_manifest.py --model-version v2026.12.1 --out build/r2
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RUN_DIR = REPO_ROOT / "modeling" / "notebook_runs" / "run-20261201-101134-ea9ee5"
DEFAULT_OUT = REPO_ROOT / "build" / "r2"

STAGES = ("s1", "ge2", "ge3")
EXPECTED_ARTIFACTS = 18


def load_contract():
    """Impor kontrak fitur dari modeling/ tanpa menduplikasi daftar fitur."""
    sys.path.insert(0, str(REPO_ROOT / "modeling"))
    import xgb_contract as contract  # noqa: PLC0415

    return contract


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def trained_at(run_dir: Path) -> str:
    """Ambil waktu training dari nama direktori run-YYYYMMDD-HHMMSS-<sha>."""
    stem = run_dir.name
    parts = stem.split("-")
    if len(parts) < 3:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stamp = parts[1] + parts[2]
    try:
        moment = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def collect_metrics(run_dir: Path, horizons: list[str]) -> dict:
    metrics = {}
    for horizon in horizons:
        path = run_dir / f"xgboost_{horizon}.json"
        if not path.is_file():
            raise SystemExit(f"GAGAL: metrik tidak ada: {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        validation = payload.get("validation", {})
        multipliers = payload.get("class_multipliers")
        if not isinstance(multipliers, list) or len(multipliers) != 4:
            raise SystemExit(
                f"GAGAL: class_multipliers {horizon} harus 4 nilai, dapat {multipliers!r}"
            )
        metrics[horizon] = {
            "class_multipliers": [float(value) for value in multipliers],
            "macro_f1": float(validation.get("macro_f1", 0.0)),
            "qwk": float(validation.get("qwk", 0.0)),
            "log_loss": float(validation.get("log_loss", 0.0)),
            "ordinal_mae": float(validation.get("ordinal_mae", 0.0)),
            "n": int(validation.get("n", 0)),
            "best_step": payload.get("best_step", ""),
            "train_seconds": float(payload.get("train_seconds", 0.0)),
        }
    return metrics


def check_artifacts(artifacts_dir: Path, horizons: list[str]) -> list[Path]:
    found = sorted(artifacts_dir.glob("*.ubj"))
    names = {path.name for path in found}
    expected = {f"xgboost_{h}_{s}.ubj" for h in horizons for s in STAGES}
    missing = sorted(expected - names)
    unexpected = sorted(names - expected)
    if missing:
        raise SystemExit("GAGAL: artefak kurang: " + ", ".join(missing))
    if unexpected:
        raise SystemExit("GAGAL: artefak tak dikenal: " + ", ".join(unexpected))
    if len(found) != EXPECTED_ARTIFACTS:
        raise SystemExit(
            f"GAGAL: jumlah artefak {len(found)}, seharusnya {EXPECTED_ARTIFACTS}"
        )
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--model-version", default="v2026.12.1")
    parser.add_argument(
        "--data-version",
        default=None,
        help="Tanggal data (YYYY-MM-DD). Default: tanggal dari nama direktori run.",
    )
    args = parser.parse_args()

    run_dir = args.run_dir.resolve()
    out_dir = args.out.resolve()
    if not run_dir.is_dir():
        raise SystemExit(f"GAGAL: direktori run tidak ada: {run_dir}")

    contract = load_contract()
    horizons = list(contract.HORIZONS)
    features = list(contract.FEATURES)

    if len(features) != 49:
        raise SystemExit(f"GAGAL: jumlah fitur {len(features)}, seharusnya 49")

    recomputed_hash = hashlib.sha256("\n".join(features).encode("utf-8")).hexdigest()
    if recomputed_hash != contract.FEATURE_HASH:
        raise SystemExit("GAGAL: FEATURE_HASH kontrak tidak cocok dengan urutan fitur")

    artifacts_dir = run_dir / "artifacts"
    artifacts = check_artifacts(artifacts_dir, horizons)
    metrics = collect_metrics(run_dir, horizons)

    stamp = trained_at(run_dir)
    data_version = args.data_version or stamp[:10]

    model_dir = out_dir / "models" / args.model_version
    staged_artifacts = model_dir / "artifacts"
    if model_dir.exists():
        shutil.rmtree(model_dir)
    staged_artifacts.mkdir(parents=True)
    for path in artifacts:
        shutil.copy2(path, staged_artifacts / path.name)

    manifest = {
        "model_version": args.model_version,
        "data_version": data_version,
        "feature_set_id": contract.FEATURE_SET_ID,
        "feature_count": len(features),
        "feature_hash": contract.FEATURE_HASH,
        "horizons": {horizon: f"artifacts/xgboost_{horizon}" for horizon in horizons},
        "class_names": list(contract.CLASS_NAMES),
        "class_multipliers": {
            horizon: metrics[horizon]["class_multipliers"] for horizon in horizons
        },
        "metrics": {
            horizon: {
                "macro_f1": metrics[horizon]["macro_f1"],
                "qwk": metrics[horizon]["qwk"],
                "log_loss": metrics[horizon]["log_loss"],
                "n": metrics[horizon]["n"],
            }
            for horizon in horizons
        },
        "training": {
            horizon: {
                "best_step": metrics[horizon]["best_step"],
                "train_seconds": metrics[horizon]["train_seconds"],
            }
            for horizon in horizons
        },
        "stages": {stage: f"_{stage}.ubj" for stage in STAGES},
        "trained_at": stamp,
        "git_sha": git_sha(),
    }

    preprocess = {
        "feature_set_id": contract.FEATURE_SET_ID,
        "feature_count": len(features),
        "feature_hash": contract.FEATURE_HASH,
        "feature_order": features,
        "fill_value": 0.0,
        "clip_bounds": {},
        "grid_version": "0.25deg",
        "target_time_basis": "local_solar_date",
        "class_names": list(contract.CLASS_NAMES),
    }

    manifest_path = model_dir / "manifest.json"
    preprocess_path = model_dir / "preprocess.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    preprocess_path.write_text(
        json.dumps(preprocess, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    lines = []
    for path in sorted(staged_artifacts.glob("*.ubj")):
        lines.append(f"{sha256_file(path)}  artifacts/{path.name}")
    lines.append(f"{sha256_file(preprocess_path)}  preprocess.json")
    lines.append(f"{sha256_file(manifest_path)}  manifest.json")
    checksum_text = "\n".join(lines) + "\n"
    (model_dir / "checksums.sha256").write_text(checksum_text, encoding="utf-8")

    manifests_dir = out_dir / "manifests"
    manifests_dir.mkdir(parents=True, exist_ok=True)
    latest = {
        "model_version": args.model_version,
        "manifest_path": f"models/{args.model_version}/manifest.json",
        "manifest_sha256": sha256_file(manifest_path),
        "feature_set_id": contract.FEATURE_SET_ID,
        "feature_hash": contract.FEATURE_HASH,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (manifests_dir / "latest.json").write_text(
        json.dumps(latest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"model_version   : {args.model_version}")
    print(f"data_version    : {data_version}")
    print(f"feature_set_id  : {contract.FEATURE_SET_ID}")
    print(f"feature_count   : {len(features)}")
    print(f"feature_hash    : {contract.FEATURE_HASH}")
    print(f"trained_at      : {stamp}")
    print(f"artefak         : {len(artifacts)} berkas, {sum(p.stat().st_size for p in artifacts) / 1e6:.1f} MB")
    print("metrik          :")
    for horizon in horizons:
        item = metrics[horizon]
        print(
            f"  {horizon:>3}  macro_f1={item['macro_f1']:.3f}  "
            f"qwk={item['qwk']:.3f}  n={item['n']}"
        )
    print(f"output          : {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
