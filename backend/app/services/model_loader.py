from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ALLOWED_HORIZONS = frozenset({"h1", "h2", "w1", "w2", "w3", "w4"})
ALLOWED_VARIANTS = ("s1", "ge2", "ge3")
EXPECTED_FEATURE_COUNT = 49


def model_path(model_dir: str | Path, horizon: str, variant: str) -> Path:
    if horizon not in ALLOWED_HORIZONS:
        raise ValueError(f"horizon tidak didukung: {horizon}")
    if variant not in ALLOWED_VARIANTS:
        raise ValueError(f"varian tidak didukung: {variant}")
    path = Path(model_dir) / f"xgboost_{horizon}_{variant}.ubj"
    if not path.is_file():
        raise FileNotFoundError(f"artefak model tidak ditemukan: {path.name}")
    return path


def load_feature_list(path: str | Path) -> list[str]:
    with Path(path).open(encoding="utf-8") as handle:
        features = json.load(handle)["features"]
    if len(features) != EXPECTED_FEATURE_COUNT or len(set(features)) != len(features):
        raise ValueError("feature_list harus berisi tepat 49 nama fitur unik")
    return features


def load_model(model_dir: str | Path, horizon: str, variant: str) -> Any:
    import xgboost as xgb

    path = model_path(model_dir, horizon, variant)
    model = xgb.Booster()
    model.load_model(str(path))
    feature_count = model.num_features()
    if feature_count != EXPECTED_FEATURE_COUNT:
        raise ValueError(
            f"jumlah fitur model {feature_count}, expected {EXPECTED_FEATURE_COUNT}"
        )
    feature_names = model.feature_names
    if feature_names is not None:
        feature_list = load_feature_list(Path(model_dir) / "feature_list.json")
        if feature_names != feature_list:
            raise ValueError("urutan fitur artefak model tidak cocok dengan feature_list.json")
    return model


def load_cascade(model_dir: str | Path, horizon: str) -> tuple[Any, Any, Any]:
    return tuple(load_model(model_dir, horizon, variant) for variant in ALLOWED_VARIANTS)


def load_feature_contract(path: str | Path) -> tuple[list[str], str]:
    with Path(path).open(encoding="utf-8") as handle:
        contract = json.load(handle)
    features = contract["features"]
    if len(features) != EXPECTED_FEATURE_COUNT or len(set(features)) != len(features):
        raise ValueError("feature_list harus berisi tepat 49 nama fitur unik")
    import hashlib
    digest = hashlib.sha256("\n".join(features).encode("utf-8")).hexdigest()
    if contract.get("feature_hash") != digest:
        raise ValueError("hash feature_list.json tidak valid")
    return features, digest


def calibration_multiplier(model_dir: str | Path, horizon: str) -> list[float] | None:
    model_dir = Path(model_dir)
    path = model_dir / f"xgboost_{horizon}.json"
    if not path.is_file():
        path = model_dir.parent / f"xgboost_{horizon}.json"
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as handle:
        metadata = json.load(handle)
    multipliers = metadata.get("class_multipliers")
    return multipliers if multipliers is None else list(multipliers)


def validate_feature_matrix(features: Any) -> Any:
    import numpy as np

    matrix = np.asarray(features, dtype=np.float32)
    if matrix.ndim != 2 or matrix.shape[1] != EXPECTED_FEATURE_COUNT:
        raise ValueError(f"matriks fitur harus berbentuk (n, {EXPECTED_FEATURE_COUNT})")
    if not np.isfinite(matrix).all():
        raise ValueError("matriks fitur memuat nilai NaN atau tak hingga")
    return matrix


def combine_cascade_logits(
    logits: tuple[Any, Any, Any], class_multipliers: list[float] | None = None
) -> Any:
    import numpy as np

    p1, p2_cond, p3_cond = (
        1.0 / (1.0 + np.exp(-np.clip(values, -30.0, 30.0))) for values in logits
    )
    p_ge2 = p1 * np.clip(p2_cond, 0.0, 1.0)
    p_ge3 = p1 * np.minimum(np.clip(p3_cond, 0.0, 1.0), np.clip(p2_cond, 0.0, 1.0))
    probabilities = np.column_stack((1.0 - p1, p1 - p_ge2, p_ge2 - p_ge3, p_ge3))
    probabilities = np.clip(probabilities, 1e-7, 1.0)
    probabilities /= probabilities.sum(axis=1, keepdims=True)
    if class_multipliers is not None:
        multipliers = np.asarray(class_multipliers, dtype=np.float64)
        if multipliers.shape != (4,) or not np.isfinite(multipliers).all() or (multipliers < 0).any():
            raise ValueError("class_multipliers harus berisi 4 angka finite non-negatif")
        probabilities *= multipliers
        totals = probabilities.sum(axis=1, keepdims=True)
        if (totals == 0).any():
            raise ValueError("class_multipliers harus memiliki setidaknya satu nilai positif")
        probabilities /= totals
    return probabilities.astype(np.float32)


def cascade_probabilities(
    models: tuple[Any, Any, Any], features: Any, class_multipliers: list[float] | None = None
) -> Any:
    import xgboost as xgb

    if len(models) != 3:
        raise ValueError("cascade harus memuat booster s1, ge2, ge3")
    matrix = validate_feature_matrix(features)
    feature_list_path = Path(__file__).resolve().parents[2] / "contracts" / "feature_list.json"
    feature_names, _ = load_feature_contract(feature_list_path)
    for model in models:
        if model.num_features() != EXPECTED_FEATURE_COUNT:
            raise ValueError(f"setiap booster harus memiliki {EXPECTED_FEATURE_COUNT} fitur")
        if model.feature_names is not None and model.feature_names != feature_names:
            raise ValueError("urutan fitur booster tidak cocok dengan kontrak 49 fitur")
    dmatrix = xgb.DMatrix(matrix, feature_names=feature_names)
    logits = tuple(
        model.predict(
            dmatrix,
            output_margin=True,
            iteration_range=(0, model.num_boosted_rounds()),
        )
        for model in models
    )
    if any(values.shape != (matrix.shape[0],) for values in logits):
        raise ValueError("setiap booster cascade harus menghasilkan satu logit per baris")
    return combine_cascade_logits(logits, class_multipliers)


def validate_prediction(value: Any) -> int:
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, bool) or not isinstance(value, int) or value not in range(4):
        raise ValueError("hasil prediksi harus integer kelas 0 sampai 3")
    return value
