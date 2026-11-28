"""Konfigurasi eksperimen klasifikasi ordinal hotspot.

Semua path data diturunkan dari env ``APIKAH_DATA_ROOT`` supaya kode yang sama
jalan di Windows dan Linux tanpa diubah.
"""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("APIKAH_DATA_ROOT", REPO_ROOT / "data"))
PANEL_DIR = DATA_ROOT / "features_processed" / "modeling_multihorizon_classes"

PACKAGE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = PACKAGE_DIR / "results"
ARTIFACTS_DIR = PACKAGE_DIR / "artifacts"

# 21 fitur panel (tanpa kolom kunci, tanpa target mentah, tanpa kolom kelas).
FEATURES = [
    "t2m_mean", "t2m_max", "t2m_min",
    "rh_mean", "rh_min", "vpd_max", "wind_max", "swvl1_mean", "precip_mm",
    "fwi", "dc", "dmc", "kbdi",
    "bulan", "hari_dalam_tahun",
    "hujan_3h", "hujan_7h", "hujan_14h", "hujan_30h",
    "nino34_prev_month", "dmi_prev_month",
]

HORIZONS = ["h1", "h2", "w1", "w2", "w3", "w4"]
DAILY_HORIZONS = ("h1", "h2")
TARGET_PREFIX = "target_class_"

CLASS_NAMES = ["tanpa", "rendah", "sedang", "tinggi"]
N_CLASSES = 4

# Batas split (embargo 4-31 Desember menjaga target W+4 tidak melewati tahun).
SPLITS = {
    "train": ("2012-01-01", "2021-12-03"),
    "embargo_2021": ("2021-12-04", "2021-12-31"),
    "validation": ("2022-01-01", "2024-12-03"),
    "embargo_2024": ("2024-12-04", "2024-12-31"),
    "test": ("2025-01-01", "2026-09-02"),
}

# Acuan integritas, diperiksa SEBELUM sampling.
EXPECTED_ROWS = {
    "train": 12_988_375,
    "validation": 3_826_644,
    "test": 2_185_630,
}
EXPECTED_FILES = 177
EXPECTED_TOTAL_ROWS = 19_201_297

SEED = 42
SMOKE_MONTHS = ["2021-12", "2023-06", "2026-03"]
SMOKE_NEG_FRAC = 0.05

MODEL_NAMES = [
    "majority",
    "climatology",
    "logistic",
    "hgb",
    "lightgbm",
    "xgboost",
]
WEIGHT_VARIANTS = ["none", "balanced"]
