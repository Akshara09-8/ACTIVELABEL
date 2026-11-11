"""Synthetic stand-in for per-clip behaviour features, so the pipeline runs with no download."""

from __future__ import annotations

import numpy as np

from al_core.data.pool import Pool

# Imbalanced like real behaviour labels: class 0 is rare.
DEFAULT_WEIGHTS = (0.05, 0.15, 0.45, 0.35)


def make_synthetic_pool(
    n: int = 2000,
    n_features: int = 32,
    weights: tuple[float, ...] = DEFAULT_WEIGHTS,
    separation: float = 0.4,  # full-data macro-F1 about 0.6, so strategies have room to differ
    seed: int = 0,
) -> Pool:
    """Gaussian clusters with overlapping classes; half the features are pure noise."""
    if n < len(weights):
        raise ValueError("n must be at least the number of classes")
    w = np.asarray(weights, dtype=float)
    if (w <= 0).any():
        raise ValueError("weights must be positive")
    w = w / w.sum()
    rng = np.random.default_rng(seed)
    k = len(w)
    centers = rng.normal(0, separation, size=(k, n_features))
    centers[:, n_features // 2 :] = 0
    y = rng.choice(k, size=n, p=w)
    y[:k] = np.arange(k)  # every class appears at least once
    X = centers[y] + rng.normal(0, 1, size=(n, n_features))
    clip_ids = np.array([f"syn_{i:05d}" for i in range(n)])
    return Pool(clip_ids=clip_ids, X=X, y=y)
