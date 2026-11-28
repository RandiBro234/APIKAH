"""Contract tests for future count targets on cell-day panels."""
from __future__ import annotations

import unittest

import pandas as pd

from apikah_crawler.build_multihorizon_dataset import attach_future_targets


class MultiHorizonTargetTests(unittest.TestCase):
    def test_targets_start_after_origin_and_week_windows_do_not_overlap(self):
        dates = pd.date_range("2024-01-01", periods=29, freq="D")
        base = pd.DataFrame({
            "date": dates,
            "lat_c": 0.125,
            "lon_c": 100.125,
            # Must remain the feature measured at origin T (the builder adds no hidden lag).
            "t2m_mean": range(20, 49),
        })
        labels = pd.DataFrame({
            "date": dates,
            "lat_c": 0.125,
            "lon_c": 100.125,
            "n_hotspot": range(29),
        })

        result = attach_future_targets(base, labels)
        row = result.loc[result.date.eq(pd.Timestamp("2024-01-01"))].iloc[0]

        self.assertEqual(row["t2m_mean"], 20)
        self.assertEqual(row["target_count_h1"], 1)
        self.assertEqual(row["target_count_h2"], 2)
        self.assertEqual(row["target_count_w1"], sum(range(1, 8)))
        self.assertEqual(row["target_count_w2"], sum(range(8, 15)))
        self.assertEqual(row["target_count_w3"], sum(range(15, 22)))
        self.assertEqual(row["target_count_w4"], sum(range(22, 29)))

    def test_missing_label_days_are_zero_but_incomplete_future_windows_are_dropped(self):
        dates = pd.date_range("2024-02-01", periods=35, freq="D")
        base = pd.DataFrame({"date": dates, "lat_c": 0.125, "lon_c": 100.125})
        # Sparse label table: dates not represented mean no observed detections in the
        # covered target table; the final origins lack enough future days and are dropped.
        labels = pd.DataFrame({
            "date": [dates[0], dates[1], dates[3], dates[8], dates[10], dates[20], dates[28], dates[34]],
            "lat_c": [0.125] * 8,
            "lon_c": [100.125] * 8,
            "n_hotspot": [0, 2, 4, 7, 1, 2, 3, 1],
        })

        result = attach_future_targets(base, labels,
                                      observation_start=dates.min(),
                                      observation_end=dates.max())
        first = result.loc[result.date.eq(dates[0])].iloc[0]

        self.assertEqual(first["target_count_h1"], 2)
        self.assertEqual(first["target_count_h2"], 0)
        self.assertEqual(first["target_count_w1"], 6)
        self.assertEqual(result.date.max(), dates[6])
        self.assertFalse(result.isna().any().any())

    def test_partial_observation_start_does_not_turn_unobserved_past_into_zero(self):
        dates = pd.date_range("2012-01-01", periods=70, freq="D")
        base = pd.DataFrame({"date": dates, "lat_c": 0.125, "lon_c": 100.125})
        labels = pd.DataFrame({
            "date": [pd.Timestamp("2012-01-20"), pd.Timestamp("2012-01-21"),
                     pd.Timestamp("2012-02-09"), pd.Timestamp("2012-03-05")],
            "lat_c": [0.125] * 4,
            "lon_c": [100.125] * 4,
            "n_hotspot": [5, 2, 1, 3],
        })

        result = attach_future_targets(
            base, labels,
            observation_start=pd.Timestamp("2012-01-20"),
            observation_end=pd.Timestamp("2012-03-05"),
        )

        self.assertEqual(result.date.min(), pd.Timestamp("2012-01-19"))
        self.assertEqual(result.iloc[0].target_count_h1, 5)
        self.assertLessEqual(result.date.max(), pd.Timestamp("2012-02-06"))


if __name__ == "__main__":
    unittest.main()
