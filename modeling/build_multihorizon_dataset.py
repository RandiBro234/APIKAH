"""Build per-month multi-horizon target panels from base processed data.

Outputs new Parquet files under data/features_processed/modeling_multihorizon/;
the existing processed tables are read-only and never overwritten.

From the APIKAH/hotspot_crawler directory:
    python ../modeling/build_multihorizon_dataset.py --from 2012-01 --to 2026-09
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from apikah_crawler import config
from apikah_crawler.build_multihorizon_dataset import (
    KEYS, add_default_features, attach_future_targets, load_climate_index, load_labels,
)
from apikah_crawler.common import iter_months


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "features_processed" / "modeling_multihorizon"
FEATURE_COLUMNS = [
    "t2m_mean", "t2m_max", "t2m_min", "rh_mean", "rh_min", "vpd_max",
    "wind_max", "swvl1_mean", "precip_mm", "fwi", "dc", "dmc", "kbdi",
    "bulan", "hari_dalam_tahun", "hujan_3h", "hujan_7h", "hujan_14h", "hujan_30h",
    "nino34_prev_month", "dmi_prev_month",
]
TARGET_COLUMNS = [
    "target_count_h1", "target_count_h2", "target_count_w1", "target_count_w2",
    "target_count_w3", "target_count_w4",
]


def parse_month(value: str) -> date:
    year, month = map(int, value.split("-"))
    return date(year, month, 1)


def previous_month(value: pd.Timestamp) -> pd.Timestamp:
    return value.to_period("M").start_time - pd.offsets.MonthBegin(1)


def month_path(folder: Path, month: pd.Timestamp) -> Path:
    return folder / f"{month.year}-{month.month:02d}.parquet"


def load_daily_base(months: list[pd.Timestamp]) -> pd.DataFrame:
    processed = config.PROCESSED
    copernicus = config.COPERNICUS_PROCESSED
    def choose(subdir: str) -> Path:
        candidates = [copernicus / subdir, processed / subdir]
        return max(candidates, key=lambda p: len(list(p.glob("????-??.parquet"))) if p.exists() else -1)
    era5_dir = choose("era5_daily")
    fire_dir = choose("fire_daily")
    frames = []
    for month in months:
        era_path = month_path(era5_dir, month)
        if not era_path.exists():
            continue
        era = pd.read_parquet(era_path)
        era["date"] = pd.to_datetime(era.date).dt.floor("D")
        # t2m valid rows define the model's supported land/weather grid.
        era = era.loc[era.t2m_mean.notna()].copy()
        fire_path = month_path(fire_dir, month)
        if fire_path.exists():
            fire = pd.read_parquet(fire_path)
            fire["date"] = pd.to_datetime(fire.date).dt.floor("D")
            era = era.merge(fire, on=KEYS, how="left", validate="one_to_one")
        frames.append(era)
    if not frames:
        return pd.DataFrame(columns=KEYS)
    out = pd.concat(frames, ignore_index=True).sort_values(KEYS).reset_index(drop=True)
    if out.duplicated(KEYS).any():
        raise ValueError("base ERA5/CEMS memiliki duplikat kunci")
    return out.sort_values(KEYS).reset_index(drop=True)


def add_monthly_climate_availability(features: pd.DataFrame,
                                     climate: pd.DataFrame) -> pd.DataFrame:
    """Attach the most recent complete monthly index at each daily origin.

    For an origin during month M, use the available published index for M-1.
    This is an availability alignment, not a set of experimentally selected lags.
    """
    if climate.empty:
        features["nino34_prev_month"] = pd.NA
        features["dmi_prev_month"] = pd.NA
        return features
    lookup = climate.copy()
    lookup["period"] = pd.to_datetime({"year": lookup.year, "month": lookup.month, "day": 1}).dt.to_period("M")
    lookup["origin_month"] = lookup.period + 1
    lookup = lookup.rename(columns={"nino34": "nino34_prev_month", "dmi": "dmi_prev_month"})
    features["origin_month"] = features.date.dt.to_period("M")
    features = features.merge(
        lookup[["origin_month", "nino34_prev_month", "dmi_prev_month"]],
        on="origin_month", how="left", validate="many_to_one",
    )
    return features.drop(columns="origin_month")


def build_month(month: pd.Timestamp, labels: pd.DataFrame, climate: pd.DataFrame) -> pd.DataFrame:
    # Load enough calendar months to guarantee at least 30 days of rainfall context.
    first_day = month.to_period("M").start_time
    context_start = first_day - pd.Timedelta(days=35)
    context_months = list(pd.period_range(context_start.to_period("M"),
                                          month.to_period("M"), freq="M").to_timestamp())
    daily = load_daily_base(context_months)
    if daily.empty:
        return pd.DataFrame()
    derived = add_default_features(daily, climate)
    features = derived.loc[
        derived.date.dt.to_period("M").eq(month.to_period("M"))
    ].copy()
    features = add_monthly_climate_availability(features, climate)
    features = features[[*KEYS, *[c for c in FEATURE_COLUMNS if c in features.columns]]]

    # Output origins only where all six future label windows are inside the
    # known label-observation range. This also avoids pre-first-observation zeros.
    target_start = max(month + pd.Timedelta(days=1), pd.Timestamp(config.START))
    target_end = min(month + pd.offsets.MonthEnd(0) + pd.Timedelta(days=28),
                     pd.Timestamp(config.END))
    month_labels = labels.loc[(labels.date >= target_start) & (labels.date <= target_end)]
    out = attach_future_targets(
        features,
        month_labels,
        observation_start=pd.Timestamp(config.START),
        observation_end=pd.Timestamp(config.END),
    )
    return out


def run(start: date, end: date, *, overwrite: bool = False) -> int:
    labels = load_labels()
    climate = load_climate_index()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    months = [pd.Timestamp(y, m, 1) for y, m in iter_months(start, end)]
    t0 = time.perf_counter()
    total_rows = 0
    n_files = 0
    for i, month in enumerate(months, 1):
        dest = month_path(OUTPUT, month)
        if dest.exists() and not overwrite:
            raise FileExistsError(f"refuse to overwrite {dest}; rerun with --overwrite to replace it")
        first_day = month
        target_start = max(first_day + pd.Timedelta(days=1), pd.Timestamp(config.START))
        target_end = min(first_day + pd.offsets.MonthEnd(0) + pd.Timedelta(days=28),
                         pd.Timestamp(config.END))
        month_labels = labels.loc[(labels.date >= target_start) & (labels.date <= target_end)]
        # Labels alone may omit all-zero cells. Include the feature grid cells
        # from the current month so zero outcomes are represented on valid land.
        panel = build_month(month, month_labels, climate)
        if panel.empty:
            print(f"[{i:03d}/{len(months)}] {month:%Y-%m}: no rows (missing/incomplete sources)", flush=True)
            continue
        tmp = dest.with_suffix(".parquet.part")
        pq.write_table(__import__("pyarrow").Table.from_pandas(panel, preserve_index=False),
                       tmp, compression="zstd")
        tmp.replace(dest)
        n_files += 1
        total_rows += len(panel)
        if i % 12 == 0 or i == len(months):
            print(f"[{i:03d}/{len(months)}] {month:%Y-%m}: {len(panel):,} rows; "
                  f"total {total_rows:,}; {time.perf_counter()-t0:.1f}s", flush=True)
    print(f"output={OUTPUT}")
    print(f"files={n_files}; rows={total_rows:,}; elapsed={time.perf_counter()-t0:.1f}s")
    return 0 if n_files else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="start", type=parse_month, default=config.START)
    parser.add_argument("--to", dest="end", type=parse_month, default=config.END)
    parser.add_argument("--overwrite", action="store_true", help="replace existing output month files")
    args = parser.parse_args(argv)
    return run(args.start, args.end, overwrite=args.overwrite)


if __name__ == "__main__":
    sys.exit(main())
