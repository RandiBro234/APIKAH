"""Pembacaan data panel dan pembentukan split."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config


def month_stems(start: str, end: str) -> list[str]:
    """Daftar nama bulan ``YYYY-MM`` yang menutupi rentang tanggal."""
    periods = pd.period_range(pd.Timestamp(start), pd.Timestamp(end), freq="M")
    return [str(p) for p in periods]


def available_months() -> list[str]:
    return sorted(p.stem for p in config.PANEL_DIR.glob("*.parquet"))


def load_months(months: list[str], columns: list[str]) -> pd.DataFrame:
    """Baca beberapa file bulanan, hanya kolom yang diminta."""
    frames = []
    for stem in months:
        path = config.PANEL_DIR / f"{stem}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"panel bulan tidak ditemukan: {path}")
        frames.append(pd.read_parquet(path, columns=columns))
    if not frames:
        raise ValueError("tidak ada bulan yang dimuat")
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"]).dt.floor("D")
    return df


def split_of(dates: pd.Series | np.ndarray) -> np.ndarray:
    """Peta tanggal ke nama split; di luar rentang menghasilkan ``other``."""
    d = pd.to_datetime(pd.Series(dates)).dt.floor("D").to_numpy()
    out = np.full(d.shape, "other", dtype=object)
    for name, (start, end) in config.SPLITS.items():
        mask = (d >= np.datetime64(start)) & (d <= np.datetime64(end))
        out[mask] = name
    return out


def split_mask(dates: pd.Series | np.ndarray, name: str) -> np.ndarray:
    return split_of(dates) == name


def check_integrity(dates: pd.Series | np.ndarray) -> dict:
    """Hitung jumlah baris per split tanpa sampling."""
    labels = split_of(dates)
    counts = {name: int((labels == name).sum()) for name in config.SPLITS}
    counts["other"] = int((labels == "other").sum())
    return counts


def subsample_negatives(df: pd.DataFrame, target: str, neg_frac: float,
                        seed: int = config.SEED) -> pd.DataFrame:
    """Pertahankan semua baris kelas > 0 dan sebagian baris kelas 0.

    ``neg_frac`` 1.0 mengembalikan data apa adanya. Sampling memakai sampling
    acak deterministik sehingga hasilnya sama untuk seed yang sama.
    """
    if not 0.0 < neg_frac <= 1.0:
        raise ValueError("neg_frac harus di antara 0 dan 1")
    if neg_frac >= 1.0:
        return df.reset_index(drop=True)
    y = df[target].to_numpy()
    pos = np.flatnonzero(y > 0)
    neg = np.flatnonzero(y == 0)
    keep_neg = np.random.default_rng(seed).choice(
        neg, size=int(round(len(neg) * neg_frac)), replace=False)
    idx = np.sort(np.concatenate([pos, keep_neg]))
    return df.iloc[idx].reset_index(drop=True)


def load_split(horizon: str, split: str, *, months: list[str] | None = None,
               neg_frac: float | None = None, with_features: bool = True) -> pd.DataFrame:
    """Muat satu split untuk satu horizon.

    Kolom yang dimuat: ``date``, fitur, dan ``target_class_<horizon>``.
    Sampling hanya diterapkan bila ``neg_frac`` diberikan.
    """
    target = f"{config.TARGET_PREFIX}{horizon}"
    columns = ["date", "lat_c", "lon_c", target] + (config.FEATURES if with_features else [])
    start, end = config.SPLITS[split]
    stems = months if months is not None else month_stems(start, end)
    df = load_months(stems, columns)
    df = df.loc[split_mask(df["date"], split)].reset_index(drop=True)
    if neg_frac is not None:
        df = subsample_negatives(df, target, neg_frac)
    return df
