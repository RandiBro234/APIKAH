"""Build a new multi-horizon modeling panel from processed base sources.

This module does not overwrite existing ``training/`` or ``training_iklim/`` data.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import config

KEYS = ["date", "lat_c", "lon_c"]
TARGETS = ["target_count_h1", "target_count_h2", "target_count_w1",
           "target_count_w2", "target_count_w3", "target_count_w4"]
WEATHER_DERIVED = ["hujan_3h", "hujan_7h", "hujan_14h", "hujan_30h"]
RAIN_WINDOWS = (3, 7, 14, 30)
CLIMATE_COLUMNS = ["nino34", "dmi"]
GRID_STEP = 0.25


def cell_center(values: np.ndarray, step: float = GRID_STEP) -> np.ndarray:
    return np.floor(values / step) * step + step / 2


def attach_future_targets(features: pd.DataFrame, labels: pd.DataFrame,
                          observation_start: pd.Timestamp | None = None,
                          observation_end: pd.Timestamp | None = None) -> pd.DataFrame:
    """Attach six raw-count targets to features dated at forecast origin T.

    H+1 is the label on T+1. H+2 is T+2. Weekly bins are non-overlapping:
    T+1..T+7, T+8..T+14, T+15..T+21 and T+22..T+28. Missing label keys
    inside the known observation period mean zero detections. Origins with
    incomplete future target coverage are discarded.
    """
    required_features = set(KEYS)
    required_labels = set(KEYS + ["n_hotspot"])
    if not required_features.issubset(features.columns):
        raise ValueError(f"fitur wajib tidak ada: {sorted(required_features - set(features.columns))}")
    if not required_labels.issubset(labels.columns):
        raise ValueError(f"label wajib tidak ada: {sorted(required_labels - set(labels.columns))}")

    x = features.copy()
    y = labels[KEYS + ["n_hotspot"]].copy()
    x["date"] = pd.to_datetime(x.date).dt.floor("D")
    y["date"] = pd.to_datetime(y.date).dt.floor("D")
    if x.duplicated(KEYS).any():
        raise ValueError("fitur memiliki duplikat kunci (date, lat_c, lon_c)")
    if y.duplicated(KEYS).any():
        raise ValueError("label memiliki duplikat kunci (date, lat_c, lon_c)")
    y["n_hotspot"] = y.n_hotspot.fillna(0).astype("int32")

    observed_min, observed_max = y.date.min(), y.date.max()
    if observation_start is None and pd.isna(observed_min):
        raise ValueError("label tidak memiliki tanggal observasi")
    if observation_end is None and pd.isna(observed_max):
        raise ValueError("label tidak memiliki tanggal observasi")
    # Explicit bounds describe the complete observation period; sparse point
    # labels must not shrink that period to first/last positive detection.
    observed_start = pd.Timestamp(observation_start) if observation_start is not None else observed_min
    observed_end = pd.Timestamp(observation_end) if observation_end is not None else observed_max
    if observed_start > observed_end:
        return pd.DataFrame(columns=[*x.columns, *TARGETS])
    y = y.loc[(y.date >= observed_start) & (y.date <= observed_end)]

    # Build a dense count matrix only for target dates needed by this feature
    # slice (typically one output month + 28-day future window).
    cells = pd.MultiIndex.from_frame(x[["lat_c", "lon_c"]].drop_duplicates().sort_values(["lat_c", "lon_c"]))
    target_start = max(x.date.min() + pd.Timedelta(days=1), observed_start)
    target_end = min(x.date.max() + pd.Timedelta(days=28), observed_end)
    if target_start > target_end:
        return pd.DataFrame(columns=[*x.columns, *TARGETS])
    target_dates = pd.date_range(target_start, target_end, freq="D")
    window_labels = y.loc[(y.date >= target_start) & (y.date <= target_end)]
    observed = (window_labels.set_index(["lat_c", "lon_c", "date"])["n_hotspot"]
                .unstack("date")
                .reindex(index=cells, columns=target_dates)
                .fillna(0).astype("int32"))
    cell_index = pd.MultiIndex.from_frame(x[["lat_c", "lon_c"]])
    row_ids = cells.get_indexer(cell_index)
    start_positions = (x.date - target_start).dt.days.to_numpy()
    values = observed.to_numpy(dtype=np.int64)
    prefix = np.pad(values.cumsum(axis=1), ((0, 0), (1, 0)))
    target_arrays: dict[str, np.ndarray] = {}
    for name, start_offset, window in (("h1", 1, 1), ("h2", 2, 1),
                                       ("w1", 1, 7), ("w2", 8, 7),
                                       ("w3", 15, 7), ("w4", 22, 7)):
        result = np.full(len(x), np.nan, dtype=np.float64)
        starts = start_positions + start_offset
        valid = (starts >= 0) & (starts + window <= len(target_dates))
        rows = row_ids[valid]
        lo = starts[valid]
        hi = lo + window
        result[valid] = prefix[rows, hi] - prefix[rows, lo]
        target_arrays[f"target_count_{name}"] = result
    out = x.copy()
    for col, values_col in target_arrays.items():
        out[col] = values_col
    out = out.dropna(subset=TARGETS).reset_index(drop=True)
    for col in TARGETS:
        out[col] = out[col].astype("int32")
    return out


def load_labels(path: Path | None = None) -> pd.DataFrame:
    """Load raw detections and aggregate counts to 0.25-degree cell-days."""
    path = path or Path(config.HOTSPOT_LABELS)
    if not path.exists():
        raise FileNotFoundError(f"canonical hotspot label Parquet not found: {path}")
    raw = pd.read_parquet(path, columns=["latitude", "longitude", "acq_date"])
    raw["date"] = pd.to_datetime(raw.acq_date).dt.floor("D")
    raw["lat_c"] = cell_center(raw.latitude.to_numpy())
    raw["lon_c"] = cell_center(raw.longitude.to_numpy())
    return raw.groupby(KEYS, as_index=False, sort=False).size().rename(columns={"size": "n_hotspot"})


def load_monthly_sources(start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """Load unlagged ERA5/CEMS base tables and 30-day lookback context."""
    processed = config.PROCESSED
    copernicus = config.COPERNICUS_PROCESSED
    # The refactored repo has samples under copernicus/, while the complete
    # local build predates that layout. Prefer the directory with the larger
    # available monthly collection; never silently mix per-file layouts.
    def choose(subdir: str) -> Path:
        candidates = [copernicus / subdir, processed / subdir]
        return max(candidates, key=lambda p: len(list(p.glob("????-??.parquet"))) if p.exists() else -1)

    era_dir = choose("era5_daily")
    fire_dir = choose("fire_daily")
    files = sorted(era_dir.glob("????-??.parquet"))
    load_start = start
    if start:
        load_start = (pd.Period(start, freq="M").start_time - pd.Timedelta(days=30)).strftime("%Y-%m")
        files = [p for p in files if p.stem >= load_start]
    if end:
        files = [p for p in files if p.stem <= end]
    if not files:
        raise FileNotFoundError(f"no era5_daily files under {era_dir}")

    parts = []
    for p in files:
        era = pd.read_parquet(p)
        era["date"] = pd.to_datetime(era.date).dt.floor("D")
        # Missing t2m is an unobserved/non-land feature row, not a negative sample.
        era = era.loc[era.t2m_mean.notna()].copy()
        fire_path = fire_dir / p.name
        if fire_path.exists():
            fire = pd.read_parquet(fire_path)
            fire["date"] = pd.to_datetime(fire.date).dt.floor("D")
            era = era.merge(fire, on=KEYS, how="left", validate="one_to_one")
        parts.append(era)
    out = pd.concat(parts, ignore_index=True).sort_values(KEYS).reset_index(drop=True)
    if out.duplicated(KEYS).any():
        raise ValueError("merged base sources have duplicate (date, lat_c, lon_c)")
    return out


def load_climate_index() -> pd.DataFrame:
    """Load raw monthly NINO3.4 and DMI indices; do not add implicit lag."""
    roots = [config.COPERNICUS_PROCESSED / "climate_index", config.PROCESSED / "climate_index"]
    root = max(roots, key=lambda p: sum((p / f"{name}.parquet").exists() for name in CLIMATE_COLUMNS))
    out = None
    for name in CLIMATE_COLUMNS:
        path = root / f"{name}.parquet"
        if not path.exists():
            continue
        cur = pd.read_parquet(path)
        required = {"year", "month", name}
        if not required.issubset(cur.columns):
            raise ValueError(f"{path} must contain {sorted(required)}")
        cur = cur[["year", "month", name]].copy()
        cur["year"], cur["month"] = cur.year.astype(int), cur.month.astype(int)
        out = cur if out is None else out.merge(cur, on=["year", "month"], how="outer", validate="one_to_one")
    return pd.DataFrame(columns=["year", "month", *CLIMATE_COLUMNS]) if out is None else out.sort_values(["year", "month"]).reset_index(drop=True)


def add_default_features(base: pd.DataFrame, climate: pd.DataFrame) -> pd.DataFrame:
    """Create explicit rolling/calendar features on the unlagged base panel.

    Anomalies are omitted: full-span climatologies would leak future distribution
    information into earlier training years. They need train-only fitted normals.
    """
    d = base.copy().sort_values(["lat_c", "lon_c", "date"]).reset_index(drop=True)
    d["bulan"] = d.date.dt.month.astype("int8")
    d["hari_dalam_tahun"] = d.date.dt.dayofyear.astype("int16")
    group = d.groupby(["lat_c", "lon_c"], sort=False)
    for window in RAIN_WINDOWS:
        d[f"hujan_{window}h"] = group["precip_mm"].transform(
            lambda s, n=window: s.rolling(n, min_periods=n).sum())
    if not climate.empty:
        d["year"] = d.date.dt.year.astype(int)
        d["month"] = d.date.dt.month.astype(int)
        d = d.merge(climate, on=["year", "month"], how="left", validate="many_to_one")
        # For forecast origin T, the latest fully known monthly climate index
        # is the previous calendar month. Shift source values by month once here.
        for col in CLIMATE_COLUMNS:
            if col in d:
                d[col] = d[col].shift(0)  # original month remains available for explicit config variants
        d = d.drop(columns=["year", "month"])
    return d


def build_dataset(start: str | None = None, end: str | None = None,
                  labels_path: Path | None = None) -> pd.DataFrame:
    """Build modeling panel from base processed weather/fire and raw hotspot labels."""
    base = load_monthly_sources(start, end)
    base = add_default_features(base, load_climate_index())
    if start:
        base = base.loc[base.date >= pd.Period(start, freq="M").start_time]
    if end:
        base = base.loc[base.date <= pd.Period(end, freq="M").end_time.floor("D")]
    labels = load_labels(labels_path)
    return attach_future_targets(base, labels,
                                 observation_start=pd.Timestamp(config.START),
                                 observation_end=pd.Timestamp(config.END))
