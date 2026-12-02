from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "modeling"))

from app.core.config import settings
from app.core.db import SessionLocal
from app.models.tables import HotspotRecent, ModelRun, PredictionLatest
from app.services.model_loader import (
    ALLOWED_HORIZONS,
    cascade_probabilities,
    calibration_multiplier,
    load_cascade,
    load_feature_contract,
)

FEATURE_LIST = ROOT / "backend" / "contracts" / "feature_list.json"
HORIZON_DAYS = {"h1": 1, "h2": 2, "w1": 7, "w2": 14, "w3": 21, "w4": 28}


def execute(panel_path: str | None = None, historical: bool = False) -> int:
    panel_path = panel_path or os.getenv("MODEL_INFERENCE_PANEL", "")
    if historical:
        return execute_historical()
    if not panel_path:
        raise RuntimeError("MODEL_INFERENCE_PANEL wajib menunjuk panel inference tervalidasi")
    panel_file = Path(panel_path)
    if not panel_file.is_file():
        raise FileNotFoundError(f"panel inference tidak ditemukan: {panel_file}")
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL belum dikonfigurasi")
    feature_names, feature_hash = load_feature_contract(FEATURE_LIST)
    required = {"cell_id", "lat_c", "lon_c", "target_date", "province", "island", "peat_pct", *feature_names}
    with panel_file.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"kolom panel kurang: {', '.join(sorted(missing))}")
        rows = list(reader)
    if not rows:
        raise ValueError("panel inference kosong")
    if len({row["cell_id"] for row in rows}) != len(rows):
        raise ValueError("cell_id panel harus unik")

    import numpy as np

    matrix = np.asarray([[float(row[name]) for name in feature_names] for row in rows], dtype=np.float32)
    generated_at = datetime.now(timezone.utc)
    run_id = str(uuid.uuid4())
    predictions = []
    for horizon in sorted(ALLOWED_HORIZONS):
        models = load_cascade(settings.model_dir, horizon)
        probabilities = cascade_probabilities(models, matrix, calibration_multiplier(settings.model_dir, horizon))
        for row, probability in zip(rows, probabilities, strict=True):
            target_date = date.fromisoformat(row["target_date"])
            predictions.append(PredictionLatest(
                run_id=run_id,
                horizon_days=HORIZON_DAYS[horizon],
                cell_id=int(row["cell_id"]),
                target_date=target_date + timedelta(days=HORIZON_DAYS[horizon]),
                lat_c=float(row["lat_c"]),
                lon_c=float(row["lon_c"]),
                score=float(1.0 - probability[0]),
                level=int(np.argmax(probability)) + 1,
                province=row["province"] or None,
                island=row["island"] or None,
                peat_pct=float(row["peat_pct"]) if row["peat_pct"] else None,
                drivers=[],
            ))

    db = SessionLocal()
    try:
        db.add(ModelRun(
            run_id=run_id,
            generated_at=generated_at,
            data_version=panel_file.stem,
            model_version="nonstatic49_v2",
            status="success",
            horizons=list(HORIZON_DAYS.values()),
            metrics={"rows": len(rows), "feature_count": len(feature_names), "feature_hash": feature_hash},
        ))
        db.flush()
        db.add_all(predictions)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    print(f"Inference tersimpan: run={run_id}, baris={len(rows)}, horizon={len(HORIZON_DAYS)}")
    return 0


def execute_historical() -> int:
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL belum dikonfigurasi")
    import numpy as np
    import pyarrow.parquet as pq

    feature_names, feature_hash = load_feature_contract(FEATURE_LIST)
    panel_file = ROOT / "data" / "dataset" / "modeling_multihorizon_classes_frp" / "2026-06.parquet"
    table = pq.read_table(panel_file, columns=["date", "lat_c", "lon_c", *feature_names])
    frame = table.to_pandas()
    matrix_all = frame[feature_names].to_numpy(dtype=np.float32)
    valid = np.isfinite(matrix_all).all(axis=1)
    frame = frame.loc[valid & (frame["date"] == frame["date"].max().to_datetime64())].reset_index(drop=True)
    matrix = frame[feature_names].to_numpy(dtype=np.float32)
    if frame.empty:
        raise ValueError("tidak ada baris historis dengan 49 fitur valid")
    generated_at = datetime.now(timezone.utc)
    as_of = frame["date"].max().date()
    run_id = f"historical-{as_of.isoformat()}-{uuid.uuid4().hex[:8]}"
    predictions = []
    for horizon in sorted(ALLOWED_HORIZONS):
        models = load_cascade(settings.model_dir, horizon)
        probabilities = cascade_probabilities(models, matrix, calibration_multiplier(settings.model_dir, horizon))
        for row, probability in zip(frame.itertuples(index=False), probabilities, strict=True):
            lat = float(row.lat_c)
            lon = float(row.lon_c)
            cell_id = int(np.floor((lat + 12) / 0.25) * 1000 + np.floor((lon - 94) / 0.25))
            level = int(np.argmax(probability))
            predictions.append(PredictionLatest(
                run_id=run_id,
                horizon_days=HORIZON_DAYS[horizon],
                cell_id=cell_id,
                target_date=row.date.date() + timedelta(days=HORIZON_DAYS[horizon]),
                lat_c=lat,
                lon_c=lon,
                score=float(1.0 - probability[0]),
                level=max(1, level),
                province=None,
                island=None,
                peat_pct=None,
                drivers=[],
            ))

    db = SessionLocal()
    try:
        db.add(ModelRun(
            run_id=run_id,
            generated_at=generated_at,
            data_version=panel_file.stem,
            model_version="nonstatic49_v2-historical",
            status="success",
            horizons=list(HORIZON_DAYS.values()),
            metrics={"rows": len(frame), "feature_count": len(feature_names), "feature_hash": feature_hash, "is_historical": True, "data_as_of": as_of.isoformat(), "source_file": str(panel_file.relative_to(ROOT)), "score_semantics": "1-p(class_without_hotspot); historical grid output, not current observation"},
        ))
        db.flush()
        db.add_all(predictions)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    print(f"Historical inference saved: as_of={as_of}, rows={len(frame)}, horizons={len(HORIZON_DAYS)}")
    return 0


def seed_hotspots_2026(days: int = 3) -> int:
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL belum dikonfigurasi")
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq
    from sqlalchemy import delete, insert

    hotspot_file = ROOT / "data" / "dataset" / "hotspot_indonesia_2012_2026-09.parquet"
    if not hotspot_file.is_file():
        raise FileNotFoundError(f"dataset hotspot tidak ditemukan: {hotspot_file}")

    table = pq.read_table(
        hotspot_file,
        columns=["latitude", "longitude", "acq_date", "acq_time", "confidence", "frp", "satellite", "produk"],
    )
    frame = table.to_pandas()
    max_date = pd.to_datetime(frame["acq_date"]).max()
    cutoff = max_date - pd.Timedelta(days=max(0, days - 1))
    recent = frame.loc[pd.to_datetime(frame["acq_date"]) >= cutoff].copy()
    if recent.empty:
        raise ValueError("tidak ada baris hotspot terbaru untuk dimuat")

    hhmm = recent["acq_time"].fillna(0).astype(int)
    hours = (hhmm // 100).clip(0, 23)
    minutes = (hhmm % 100).clip(0, 59)
    observed = (
        pd.to_datetime(recent["acq_date"]).dt.tz_localize("UTC")
        + pd.to_timedelta(hours, unit="h")
        + pd.to_timedelta(minutes, unit="m")
    )
    lats = recent["latitude"].to_numpy(dtype=float)
    lons = recent["longitude"].to_numpy(dtype=float)
    cell_ids = (np.floor((lats + 12.0) / 0.25) * 1000 + np.floor((lons - 94.0) / 0.25)).astype(int)
    confs = recent["confidence"].astype(str).str.strip().str.lower().str[:1].where(recent["confidence"].notna(), None)
    confs = [c if c in {"l", "n", "h"} else None for c in confs]

    rows = [
        {
            "observed_at": obs.to_pydatetime(),
            "lat": float(lat),
            "lon": float(lon),
            "cell_id": int(cid),
            "confidence": conf,
            "frp": float(frp) if pd.notna(frp) else None,
            "satellite": str(sat) if pd.notna(sat) else None,
            "source": str(prod) if pd.notna(prod) else "FIRMS_NRT",
        }
        for obs, lat, lon, cid, conf, frp, sat, prod in zip(
            observed, lats, lons, cell_ids, confs, recent["frp"], recent["satellite"], recent["produk"], strict=True
        )
    ]

    db = SessionLocal()
    try:
        db.execute(delete(HotspotRecent))
        for start in range(0, len(rows), 2000):
            db.execute(insert(HotspotRecent), rows[start : start + 2000])
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    print(f"Hotspot 2026 tersimpan: cutoff={cutoff.date()}, max_date={max_date.date()}, rows={len(rows)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pipeline inference model harian")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true")
    mode.add_argument("--historical-2026-06", action="store_true")
    mode.add_argument("--seed-hotspots-2026", action="store_true")
    args = parser.parse_args(argv)
    if args.historical_2026_06:
        return execute(historical=True)
    if args.seed_hotspots_2026:
        return seed_hotspots_2026()
    if args.execute:
        return execute()
    feature_names, feature_hash = load_feature_contract(FEATURE_LIST)
    print(f"Kontrak fitur: {len(feature_names)} ({feature_hash})")
    print(f"Artefak model: {settings.model_dir}")
    print("Horizon: h1, h2, w1, w2, w3, w4")
    print("Dry-run selesai. Tidak ada data yang diambil atau ditulis.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
