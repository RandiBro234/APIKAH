from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.services.model_loader import (
    ALLOWED_HORIZONS,
    ALLOWED_VARIANTS,
    EXPECTED_FEATURE_COUNT,
    combine_cascade_logits,
    model_path,
    validate_feature_matrix,
    validate_prediction,
)


class ModelLoaderTest(unittest.TestCase):
    def test_model_path_rejects_unknown_horizon(self) -> None:
        with self.assertRaises(ValueError):
            model_path(tempfile.gettempdir(), "h7", "s1")

    def test_model_path_requires_existing_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                model_path(directory, "h1", "s1")

    def test_contract_uses_49_features_and_three_cascade_heads(self) -> None:
        self.assertEqual(EXPECTED_FEATURE_COUNT, 49)
        self.assertEqual(ALLOWED_VARIANTS, ("s1", "ge2", "ge3"))
        self.assertEqual(ALLOWED_HORIZONS, {"h1", "h2", "w1", "w2", "w3", "w4"})
        with tempfile.TemporaryDirectory() as directory:
            for variant in ALLOWED_VARIANTS:
                path = Path(directory) / f"xgboost_h1_{variant}.ubj"
                path.touch()
                self.assertEqual(model_path(directory, "h1", variant), path)
            with self.assertRaises(ValueError):
                model_path(directory, "h1", "unknown")

    def test_validate_feature_matrix_requires_49_finite_columns(self) -> None:
        import numpy as np

        self.assertEqual(validate_feature_matrix(np.zeros((2, 49))).shape, (2, 49))
        for features in (np.zeros((2, 51)), np.full((1, 49), np.nan)):
            with self.assertRaises(ValueError):
                validate_feature_matrix(features)

    def test_cascade_probabilities_match_four_class_definition(self) -> None:
        import numpy as np

        probabilities = combine_cascade_logits(
            tuple(np.array([0.0]) for _ in range(3)), [1.0, 1.5, 2.0, 1.0]
        )
        np.testing.assert_allclose(probabilities.sum(axis=1), [1.0], rtol=1e-6)
        np.testing.assert_allclose(probabilities[0], [4 / 9, 1 / 3, 0.0, 2 / 9], rtol=1e-5, atol=1e-6)

    def test_validate_prediction_accepts_only_classes_zero_to_three(self) -> None:
        self.assertEqual(validate_prediction(0), 0)
        self.assertEqual(validate_prediction(3), 3)
        for value in (-1, 4, 1.0, True):
            with self.assertRaises(ValueError):
                validate_prediction(value)


if __name__ == "__main__":
    unittest.main()
