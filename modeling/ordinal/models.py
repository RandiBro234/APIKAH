"""Model kandidat untuk klasifikasi ordinal.

LightGBM dan XGBoost diimpor secara opsional: bila paketnya belum terpasang,
model tersebut dilewati dengan pesan jelas dan proses tetap berjalan.
"""
from __future__ import annotations

import importlib.util
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from . import config

warnings.filterwarnings("ignore", category=UserWarning)


def _has(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def available() -> dict[str, bool]:
    return {
        "logistic": _has("sklearn"),
        "hgb": _has("sklearn"),
        "lightgbm": _has("lightgbm"),
        "xgboost": _has("xgboost"),
    }


def balanced_weights(y: np.ndarray) -> np.ndarray:
    """Bobot ``n / (k * count_c)`` per baris, dihitung dari data latih."""
    counts = np.bincount(y, minlength=config.N_CLASSES).astype("float64")
    counts[counts == 0] = 1.0
    per_class = len(y) / (config.N_CLASSES * counts)
    return per_class[y]


class Model:
    """Pembungkus seragam: ``fit(X, y)`` dan ``predict_proba(X)``."""

    def __init__(self, name: str, weight: str = "none", seed: int = config.SEED) -> None:
        if weight not in config.WEIGHT_VARIANTS:
            raise ValueError(f"weight tidak dikenal: {weight}")
        self.name = name
        self.weight = weight
        self.seed = seed
        self.estimator = self._build()
        self.weight_impl = "class_weight" if weight == "balanced" else "none"

    def _build(self):
        balanced = self.weight == "balanced"
        if self.name == "logistic":
            # NaN pada fwi/dc/dmc/kbdi, hujan_*, dan indeks iklim diisi median train.
            return Pipeline([
                ("impute", SimpleImputer(strategy="median")),
                ("scale", StandardScaler()),
                ("clf", LogisticRegression(
                    max_iter=1000,
                    class_weight="balanced" if balanced else None,
                    random_state=self.seed,
                )),
            ])
        if self.name == "hgb":
            return HistGradientBoostingClassifier(
                max_iter=200,
                learning_rate=0.08,
                max_leaf_nodes=31,
                class_weight="balanced" if balanced else None,
                random_state=self.seed,
            )
        if self.name == "lightgbm":
            if not _has("lightgbm"):
                raise ImportError("lightgbm belum terpasang (pip install -r requirements-ml.txt)")
            from lightgbm import LGBMClassifier

            return LGBMClassifier(
                n_estimators=300,
                learning_rate=0.05,
                num_leaves=63,
                class_weight="balanced" if balanced else None,
                n_jobs=-1,
                random_state=self.seed,
                verbose=-1,
            )
        if self.name == "xgboost":
            if not _has("xgboost"):
                raise ImportError("xgboost belum terpasang (pip install -r requirements-ml.txt)")
            from xgboost import XGBClassifier

            self.weight_impl = "sample_weight" if balanced else "none"
            return XGBClassifier(
                n_estimators=300,
                learning_rate=0.05,
                max_depth=6,
                tree_method="hist",
                objective="multi:softprob",
                num_class=config.N_CLASSES,
                n_jobs=-1,
                random_state=self.seed,
                eval_metric="mlogloss",
            )
        raise ValueError(f"model tidak dikenal: {self.name}")

    def fit(self, X: pd.DataFrame, y: np.ndarray) -> "Model":
        kwargs = {}
        if self.name == "xgboost" and self.weight == "balanced":
            kwargs["sample_weight"] = balanced_weights(y)
        self.estimator.fit(X, y, **kwargs)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        proba = self.estimator.predict_proba(X)
        return align_proba(proba, getattr(self.estimator, "classes_", None))

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return self.predict_proba(X).argmax(axis=1)


def align_proba(proba: np.ndarray, classes) -> np.ndarray:
    """Pastikan keluaran selalu berbentuk (n, 4) dengan urutan kelas 0..3."""
    if proba.shape[1] == config.N_CLASSES:
        return proba
    out = np.zeros((proba.shape[0], config.N_CLASSES))
    if classes is None:
        out[:, : proba.shape[1]] = proba
        return out
    for i, c in enumerate(classes):
        out[:, int(c)] = proba[:, i]
    return out
