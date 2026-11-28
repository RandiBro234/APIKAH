"""Baseline tanpa pembelajaran mesin sebagai lantai pembanding."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config


class MajorityBaseline:
    """Selalu memprediksi kelas 0 (tanpa deteksi)."""

    name = "majority"

    def fit(self, X: pd.DataFrame, y: np.ndarray) -> "MajorityBaseline":
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        proba = np.zeros((len(X), config.N_CLASSES))
        proba[:, 0] = 1.0
        return proba

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return np.zeros(len(X), dtype=int)


class ClimatologyBaseline:
    """Kelas terbanyak per sel grid x bulan, dipelajari dari train."""

    name = "climatology"

    def __init__(self) -> None:
        self.table: dict[tuple[float, float, int], int] = {}
        self.default = 0

    def fit(self, X: pd.DataFrame, y: np.ndarray, keys: pd.DataFrame | None = None) -> "ClimatologyBaseline":
        if keys is None:
            raise ValueError("climatology butuh kolom lat_c, lon_c, dan bulan pada X")
        frame = pd.DataFrame({
            "lat_c": keys["lat_c"].to_numpy(),
            "lon_c": keys["lon_c"].to_numpy(),
            "bulan": keys["bulan"].to_numpy(),
            "y": y,
        })
        grouped = (frame.groupby(["lat_c", "lon_c", "bulan", "y"]).size()
                   .rename("n").reset_index()
                   .sort_values("n", ascending=False))
        best = grouped.drop_duplicates(subset=["lat_c", "lon_c", "bulan"])
        self.table = {(r.lat_c, r.lon_c, int(r.bulan)): int(r.y)
                      for r in best.itertuples(index=False)}
        self.default = int(np.bincount(y, minlength=config.N_CLASSES).argmax())
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        keys = list(zip(X["lat_c"].to_numpy(), X["lon_c"].to_numpy(),
                        X["bulan"].to_numpy().astype(int)))
        return np.array([self.table.get(k, self.default) for k in keys], dtype=int)

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        pred = self.predict(X)
        proba = np.full((len(X), config.N_CLASSES), 1e-6)
        proba[np.arange(len(X)), pred] = 1.0
        return proba
