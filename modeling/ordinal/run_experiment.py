"""CLI eksperimen klasifikasi ordinal.

Contoh:
    python -m modeling.ordinal.run_experiment --model hgb --horizon h1 --smoke
    python -m modeling.ordinal.run_experiment --model lightgbm --horizon w1 --neg-frac 0.15
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import baselines, config, data, metrics, models


def resolve_out(path: str | None, model: str, horizon: str, weight: str) -> Path:
    """Batasi berkas keluaran ke results/ atau artifacts/ di dalam paket ini."""
    if path is None:
        return config.RESULTS_DIR / f"{model}_{horizon}_{weight}.json"
    target = Path(path).expanduser().resolve()
    allowed = [config.RESULTS_DIR.resolve(), config.ARTIFACTS_DIR.resolve()]
    if not any(target.is_relative_to(root) for root in allowed):
        raise ValueError(
            f"path keluaran harus di dalam {config.RESULTS_DIR} atau {config.ARTIFACTS_DIR}; "
            f"ditolak: {target}")
    return target


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Eksperimen klasifikasi ordinal hotspot")
    ap.add_argument("--model", required=True, choices=config.MODEL_NAMES)
    ap.add_argument("--horizon", default="h1", choices=config.HORIZONS)
    ap.add_argument("--weight", default="none", choices=config.WEIGHT_VARIANTS)
    ap.add_argument("--neg-frac", type=float, default=0.15,
                    help="proporsi baris kelas 0 yang dipertahankan (1.0 = semua)")
    ap.add_argument("--smoke", action="store_true",
                    help="muat tiga bulan kecil yang mencakup train/validation/test")
    ap.add_argument("--no-test", action="store_true",
                    help="lewati evaluasi test")
    ap.add_argument("--out", default=None)
    return ap.parse_args(argv)


def integrity_report() -> dict:
    months = data.available_months()
    dates = data.load_months(months, ["date"])["date"]
    counts = data.check_integrity(dates)
    return {"files": len(months), "total_rows": int(len(dates)), "rows_by_split": counts}


def main(argv=None) -> int:
    args = parse_args(argv)
    out = resolve_out(args.out, args.model, args.horizon, args.weight)

    if args.smoke:
        months = config.SMOKE_MONTHS
        neg_frac = config.SMOKE_NEG_FRAC
    else:
        months = data.available_months()
        neg_frac = args.neg_frac

    started = time.time()
    report = integrity_report()
    print("INTEGRITY", json.dumps(report, indent=None))
    expected = config.EXPECTED_ROWS
    for split, want in expected.items():
        got = report["rows_by_split"].get(split, 0)
        if not args.smoke and got != want:
            print(f"PERINGATAN: jumlah baris {split} {got} != acuan {want}", file=sys.stderr)

    train = data.load_split(args.horizon, "train", months=months, neg_frac=neg_frac)
    target = f"{config.TARGET_PREFIX}{args.horizon}"
    y_train = train[target].to_numpy()
    X_train = train[config.FEATURES]
    print(f"TRAIN rows={len(train)} pos={int((y_train > 0).sum())} neg_frac={neg_frac}")

    validation = data.load_split(args.horizon, "validation", months=months)
    y_val = validation[target].to_numpy()
    X_val = validation[config.FEATURES]

    if args.model == "majority":
        model = baselines.MajorityBaseline()
        model.fit(X_train, y_train)
        val_X = X_val
    elif args.model == "climatology":
        model = baselines.ClimatologyBaseline()
        model.fit(X_train, y_train, keys=train[["lat_c", "lon_c", "bulan"]])
        val_X = validation[["lat_c", "lon_c", "bulan"]]
    else:
        try:
            model = models.Model(args.model, weight=args.weight).fit(X_train, y_train)
        except ImportError as exc:
            print(f"SKIP: model {args.model} tidak tersedia ({exc})", file=sys.stderr)
            return 3
        val_X = X_val

    val_metrics = metrics.evaluate(y_val, model.predict_proba(val_X))
    result = {
        "model": args.model,
        "horizon": args.horizon,
        "weight": args.weight,
        "weight_impl": getattr(model, "weight_impl", "none"),
        "smoke": bool(args.smoke),
        "months": months,
        "neg_frac": neg_frac,
        "seed": config.SEED,
        "data_root": str(config.DATA_ROOT),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "integrity": report,
        "train_rows": int(len(train)),
        "validation": val_metrics,
        "elapsed_seconds": round(time.time() - started, 1),
    }

    if not args.no_test:
        test = data.load_split(args.horizon, "test", months=months)
        test_X = (test[["lat_c", "lon_c", "bulan"]]
                  if args.model == "climatology" else test[config.FEATURES])
        result["test"] = metrics.evaluate(test[target].to_numpy(),
                                          model.predict_proba(test_X))

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("RESULT", json.dumps({
        "model": args.model, "horizon": args.horizon, "weight": args.weight,
        "validation_macro_f1": round(val_metrics["macro_f1"], 4),
        "test_macro_f1": round(result.get("test", {}).get("macro_f1", float("nan")), 4),
        "elapsed": result["elapsed_seconds"],
    }))
    print("WROTE", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
