"""Kontrak fitur dan panel untuk model XGBoost cascade-ordinal.

Modul ini menggantikan ketergantungan notebook ``perbandingan_hotspot.ipynb``
pada paket ``modeling.ordinal``. Isinya hanya yang dipakai notebook: daftar 49
fitur sesuai urutan training, lokasi panel Parquet, batas split, nama kelas,
dan validasi label target pada rentang ``0..3``.

Urutan ``FEATURES`` tidak boleh diubah. Model ``.ubj`` hasil training dilatih
dengan urutan ini, sehingga perubahan urutan akan menghasilkan prediksi salah
tanpa pesan galat.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]

# Panel yang dipakai notebook: 49 fitur non-statis + FRP/high-confidence.
PANEL_DIR = (
    REPO_ROOT
    / "data"
    / "features_processed"
    / "modeling_multihorizon_classes_frp"
)

FEATURE_SET_ID = "nonstatic49_v2"

FEATURES = [
    "t2m_mean", "t2m_max", "t2m_min",
    "rh_mean", "rh_min", "vpd_max", "wind_max", "swvl1_mean", "precip_mm",
    "fwi", "dc", "dmc", "kbdi",
    "bulan", "hari_dalam_tahun",
    "hujan_3h", "hujan_7h", "hujan_14h", "hujan_30h",
    "nino34_prev_month", "dmi_prev_month",
    # riwayat hotspot
    "hotspot_today",
    "lag1", "lag2", "lag3", "lag7", "lag14", "lag30",
    "hotspot_7d", "hotspot_30d",
    # tetangga spasial
    "neighbor_hotspot_today", "neighbor_hotspot_lag1",
    "neighbor_hotspot_7d", "neighbor_hotspot_30d",
    "neighbor_high_today",
]

FRP_FEATURES = [
    "frp_max_today", "frp_log_today",
    "frp_lag1", "frp_lag3", "frp_lag7",
    "frp_max_7d", "frp_max_30d",
    "high_today", "high_lag1", "high_lag3", "high_lag7",
    "high_7d", "high_30d", "high_fraction_today",
]

FEATURES += FRP_FEATURES

FEATURE_HASH = hashlib.sha256("\n".join(FEATURES).encode("utf-8")).hexdigest()

TARGET_PREFIX = "target_class_"
HORIZONS = ["h1", "h2", "w1", "w2", "w3", "w4"]
CLASS_NAMES = ["tanpa", "rendah", "sedang", "tinggi"]
N_CLASSES = 4

# Embargo menjaga target W+4 tidak melewati batas tahun.
SPLITS = {
    "train": ("2012-01-01", "2021-12-03"),
    "embargo_2021": ("2021-12-04", "2021-12-31"),
    "validation": ("2022-01-01", "2024-12-03"),
    "embargo_2024": ("2024-12-04", "2024-12-31"),
    "test": ("2025-01-01", "2026-09-02"),
}


def month_stems(start: str, end: str) -> list[str]:
    """Daftar nama bulan ``YYYY-MM`` yang menutupi rentang tanggal."""
    periods = pd.period_range(pd.Timestamp(start), pd.Timestamp(end), freq="M")
    return [str(period) for period in periods]


def split_of(dates: pd.Series | np.ndarray) -> np.ndarray:
    """Peta tanggal ke nama split; di luar rentang menghasilkan ``other``."""
    values = pd.to_datetime(pd.Series(dates)).dt.floor("D").to_numpy()
    out = np.full(values.shape, "other", dtype=object)
    for name, (start, end) in SPLITS.items():
        mask = (values >= np.datetime64(start)) & (values <= np.datetime64(end))
        out[mask] = name
    return out


def split_mask(dates: pd.Series | np.ndarray, name: str) -> np.ndarray:
    """Masker boolean untuk satu nama split."""
    return split_of(dates) == name


def checked_labels(df: pd.DataFrame, target: str) -> np.ndarray:
    """Baca label target dan gagal tertutup bila di luar kelas ``0..3``.

    Kolom wajib ada, tanpa nilai kosong, bilangan bulat, dan berada pada
    ``0..N_CLASSES - 1``. Validasi dilakukan sebelum cast agar nilai pecahan
    tidak diam-diam terpotong.
    """
    if target not in df.columns:
        raise ValueError(f"kolom target tidak ada: {target}")
    raw = df[target]
    if raw.isna().any():
        raise ValueError(f"target {target} memuat nilai kosong")
    labels = raw.to_numpy()
    if labels.size:
        if not np.issubdtype(labels.dtype, np.number):
            raise ValueError(f"target {target} harus numerik")
        values = labels.astype(np.float64)
        if not np.all(np.isfinite(values)):
            raise ValueError(f"target {target} memuat nilai tak hingga")
        if np.any(values != np.floor(values)):
            raise ValueError(f"target {target} memuat label bukan bilangan bulat")
        low, high = int(values.min()), int(values.max())
        if low < 0 or high >= N_CLASSES:
            raise ValueError(
                f"target {target} di luar kelas 0..{N_CLASSES - 1}: "
                f"min={low} max={high}"
            )
    return labels.astype(np.int64)
