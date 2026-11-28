"""Tes pipeline ordinal: split, sampling, metrik, fallback, penjaga tulis."""
from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from modeling.ordinal import config, data, metrics, models
from modeling.ordinal.run_experiment import resolve_out


class SplitTests(unittest.TestCase):
    def test_split_boundaries(self):
        dates = pd.to_datetime([
            "2021-12-03", "2021-12-04", "2021-12-31",
            "2022-01-01", "2024-12-03", "2024-12-04",
            "2025-01-01", "2026-09-02", "2026-09-03",
        ])
        got = list(data.split_of(dates))
        self.assertEqual(got, [
            "train", "embargo_2021", "embargo_2021",
            "validation", "validation", "embargo_2024",
            "test", "test", "other",
        ])

    def test_embargo_not_in_any_evaluation_split(self):
        dates = pd.to_datetime(["2021-12-15", "2024-12-15"])
        labels = data.split_of(dates)
        self.assertFalse((labels == "other").all())
        self.assertNotIn("train", labels)
        self.assertNotIn("validation", labels)
        self.assertNotIn("test", labels)


class SamplingTests(unittest.TestCase):
    def _frame(self, n_neg=1000, n_pos=50):
        y = np.concatenate([np.zeros(n_neg, dtype=int), np.ones(n_pos, dtype=int)])
        return pd.DataFrame({"y": y, "x": np.arange(len(y))})

    def test_keeps_all_positives_and_limits_negatives(self):
        df = self._frame()
        out = data.subsample_negatives(df, "y", 0.10, seed=7)
        self.assertEqual(int((out["y"] > 0).sum()), 50)
        self.assertEqual(int((out["y"] == 0).sum()), 100)

    def test_sampling_is_deterministic(self):
        df = self._frame()
        a = data.subsample_negatives(df, "y", 0.25, seed=11)
        b = data.subsample_negatives(df, "y", 0.25, seed=11)
        pd.testing.assert_frame_equal(a, b)

    def test_full_fraction_returns_everything(self):
        df = self._frame()
        out = data.subsample_negatives(df, "y", 1.0)
        self.assertEqual(len(out), len(df))

    def test_invalid_fraction_rejected(self):
        with self.assertRaises(ValueError):
            data.subsample_negatives(self._frame(), "y", 0.0)


class MetricsTests(unittest.TestCase):
    def test_perfect_prediction_scores_one(self):
        y = np.array([0, 0, 1, 2, 3, 3])
        proba = np.zeros((len(y), 4))
        proba[np.arange(len(y)), y] = 1.0
        result = metrics.evaluate(y, proba)
        self.assertAlmostEqual(result["macro_f1"], 1.0)
        self.assertAlmostEqual(result["balanced_accuracy"], 1.0)

    def test_constant_prediction_is_poor_on_imbalance(self):
        y = np.array([0] * 90 + [1] * 5 + [2] * 3 + [3] * 2)
        proba = np.zeros((len(y), 4))
        proba[:, 0] = 1.0
        result = metrics.evaluate(y, proba)
        self.assertLess(result["macro_f1"], 0.5)


class FallbackTests(unittest.TestCase):
    def test_missing_library_is_skipped(self):
        original = models._has
        try:
            models._has = lambda module: False
            self.assertFalse(models.available()["lightgbm"])
            self.assertFalse(models.available()["xgboost"])
            with self.assertRaises(ImportError):
                models.Model("lightgbm")
        finally:
            models._has = original

    def test_unknown_model_rejected(self):
        with self.assertRaises(ValueError):
            models.Model("tidak-ada")


class OutputGuardTests(unittest.TestCase):
    def test_path_inside_data_is_rejected(self):
        bad = str(config.DATA_ROOT / "features_processed" / "keluaran.json")
        with self.assertRaises(ValueError):
            resolve_out(bad, "hgb", "h1", "none")

    def test_default_path_is_inside_results(self):
        path = resolve_out(None, "hgb", "h1", "none")
        self.assertTrue(path.is_relative_to(config.RESULTS_DIR))


if __name__ == "__main__":
    unittest.main()
