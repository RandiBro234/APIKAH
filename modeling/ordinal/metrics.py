"""Metrik evaluasi klasifikasi ordinal."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import (balanced_accuracy_score, confusion_matrix, f1_score,
                             log_loss, precision_recall_fscore_support)

from . import config


def evaluate(y_true: np.ndarray, proba: np.ndarray) -> dict:
    """Hitung metrik utama; macro-F1 dipakai sebagai kriteria seleksi."""
    pred = proba.argmax(axis=1)
    labels = list(range(config.N_CLASSES))
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, pred, labels=labels, zero_division=0)
    cm = confusion_matrix(y_true, pred, labels=labels)
    try:
        loss = float(log_loss(y_true, np.clip(proba, 1e-9, 1.0), labels=labels))
    except ValueError:
        loss = float("nan")
    return {
        "n": int(len(y_true)),
        "macro_f1": float(f1_score(y_true, pred, labels=labels, average="macro",
                                   zero_division=0)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, pred)),
        "log_loss": loss,
        "accuracy": float((pred == y_true).mean()),
        "per_class": {
            config.CLASS_NAMES[i]: {
                "precision": float(precision[i]),
                "recall": float(recall[i]),
                "f1": float(f1[i]),
                "support": int(support[i]),
            }
            for i in labels
        },
        "confusion_matrix": cm.tolist(),
        "predicted_distribution": np.bincount(pred, minlength=config.N_CLASSES).tolist(),
    }
