"""The classifier every strategy shares, and how it is scored."""

from __future__ import annotations

import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, recall_score
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler


def make_model(seed: int = 0) -> Pipeline:
    """Scaled logistic regression; balanced class weights so rare classes are not ignored."""
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(max_iter=2000, class_weight="balanced", random_state=seed),
    )


def make_majority_baseline() -> DummyClassifier:
    return DummyClassifier(strategy="most_frequent")


def evaluate(model, X: np.ndarray, y: np.ndarray, classes: np.ndarray | None = None) -> dict:
    """Macro-F1 (main metric), accuracy and per-class recall on a held-out set."""
    pred = model.predict(X)
    labels = np.unique(y) if classes is None else classes
    recalls = recall_score(y, pred, labels=labels, average=None, zero_division=0)
    return {
        "macro_f1": float(f1_score(y, pred, labels=labels, average="macro", zero_division=0)),
        "accuracy": float(accuracy_score(y, pred)),
        "recall": {str(c): float(r) for c, r in zip(labels, recalls, strict=True)},
    }
