"""Load a per-clip features table and split it into pool and test sets."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

FEATURE_PREFIX = "f_"
REQUIRED = ("clip_id", "label")


@dataclass(frozen=True)
class Pool:
    """Feature matrix plus labels; row i of X belongs to clip_ids[i]."""

    clip_ids: np.ndarray
    X: np.ndarray
    y: np.ndarray

    def __post_init__(self) -> None:
        n = len(self.clip_ids)
        if self.X.shape[0] != n or self.y.shape[0] != n:
            raise ValueError("clip_ids, X and y must have the same number of rows")

    def __len__(self) -> int:
        return len(self.clip_ids)

    @property
    def classes(self) -> np.ndarray:
        return np.unique(self.y)

    def class_counts(self) -> dict:
        values, counts = np.unique(self.y, return_counts=True)
        return {
            (v.item() if hasattr(v, "item") else v): int(c)
            for v, c in zip(values, counts, strict=True)
        }

    def subset(self, idx: np.ndarray) -> Pool:
        return Pool(self.clip_ids[idx], self.X[idx], self.y[idx])


def validate_frame(df: pd.DataFrame) -> list[str]:
    """Check a features table in place; return its feature column names or raise ValueError."""
    df.columns = [str(c).strip() for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")
    feats = [c for c in df.columns if c.startswith(FEATURE_PREFIX)]
    if not feats:
        raise ValueError(f"no feature columns (expected names starting with '{FEATURE_PREFIX}')")
    if df["clip_id"].duplicated().any():
        dupes = df.loc[df["clip_id"].duplicated(), "clip_id"].head(5).tolist()
        raise ValueError(f"duplicate clip_id values, e.g. {dupes}")
    if df["label"].isna().any():
        raise ValueError(f"{int(df['label'].isna().sum())} rows have no label")
    bad = df[feats].apply(pd.to_numeric, errors="coerce").isna().any(axis=1)
    if bad.any():
        raise ValueError(f"{int(bad.sum())} rows have missing or non-numeric features")
    return feats


def load_features(path: str | Path) -> tuple[Pool, pd.Series | None]:
    """Read a CSV or parquet features table. Returns the pool and the split column if present."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    if path.suffix == ".parquet":
        df = pd.read_parquet(path)
    elif path.suffix == ".csv":
        df = pd.read_csv(path)
    else:
        raise ValueError(f"unsupported file type: {path.suffix} (use .csv or .parquet)")
    feats = validate_frame(df)
    pool = Pool(
        clip_ids=df["clip_id"].astype(str).to_numpy(),
        X=df[feats].to_numpy(dtype=np.float64),
        y=df["label"].to_numpy(),
    )
    split = df["split"].astype(str).str.strip().str.lower() if "split" in df.columns else None
    return pool, split


def split_pool(pool: Pool, test_size: float = 0.2, seed: int = 0) -> tuple[Pool, Pool]:
    """Stratified split into (unlabelled pool, fixed test set). Same seed gives the same split."""
    if not 0 < test_size < 1:
        raise ValueError("test_size must be between 0 and 1")
    rng = np.random.default_rng(seed)
    test_idx: list[int] = []
    for c in pool.classes:
        idx = np.flatnonzero(pool.y == c)
        rng.shuffle(idx)
        n_test = max(1, round(len(idx) * test_size)) if len(idx) > 1 else 0
        test_idx.extend(idx[:n_test].tolist())
    test_mask = np.zeros(len(pool), dtype=bool)
    test_mask[test_idx] = True
    return pool.subset(np.flatnonzero(~test_mask)), pool.subset(np.flatnonzero(test_mask))
