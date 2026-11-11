"""Turn CMU-MOSEI computational-sequence (.csd) files into one feature row per labelled clip.

A .csd file is HDF5: <sequence name>/data/<video id>/{features, intervals}.
The labels file has one row per labelled segment ("clip"): column 0 is sentiment in [-3, 3].
Each clip's feature vector is the mean of the feature frames that overlap its time interval.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

SENTIMENT_CLASSES = ("negative", "neutral", "positive")
SPLIT_FRACTIONS = {"train": 0.7, "valid": 0.1, "test": 0.2}


def bin_sentiment(score: float) -> int:
    """-3..3 sentiment score to class index: 0 negative (<0), 1 neutral (=0), 2 positive (>0)."""
    if score < 0:
        return 0
    if score > 0:
        return 2
    return 1


def _open(path: str | Path):
    import h5py  # optional dependency: pip install -e ".[mosei]"

    f = h5py.File(path, "r")
    roots = list(f.keys())
    if len(roots) != 1 or "data" not in f[roots[0]]:
        f.close()
        raise ValueError(f"{path} is not a computational-sequence file")
    return f, f[roots[0]]["data"]


def iter_csd(path: str | Path) -> Iterator[tuple[str, np.ndarray, np.ndarray]]:
    """Yield (video_id, intervals (n, 2), features (n, d)) for every video in a .csd file."""
    f, data = _open(path)
    try:
        for vid in data:
            yield vid, np.asarray(data[vid]["intervals"]), np.asarray(data[vid]["features"])
    finally:
        f.close()


def segment_mean(
    intervals: np.ndarray, features: np.ndarray, start: float, end: float
) -> np.ndarray | None:
    """Mean of the frames overlapping [start, end); inf/NaN values are ignored.

    Returns None when no frame overlaps or every value is missing.
    """
    mask = (intervals[:, 0] < end) & (intervals[:, 1] > start)
    if not mask.any():
        return None
    x = features[mask].astype(np.float64)
    x[~np.isfinite(x)] = np.nan
    if np.isnan(x).all(axis=0).any():
        return None
    return np.nanmean(x, axis=0)


def assign_video_splits(video_ids: list[str], seed: int = 0) -> dict[str, str]:
    """Seeded split by video, so clips from the same video never land in both train and test."""
    vids = sorted(set(video_ids))
    rng = np.random.default_rng(seed)
    rng.shuffle(vids)
    n = len(vids)
    n_train = round(n * SPLIT_FRACTIONS["train"])
    n_valid = round(n * SPLIT_FRACTIONS["valid"])
    out = {}
    for i, v in enumerate(vids):
        out[v] = "train" if i < n_train else "valid" if i < n_train + n_valid else "test"
    return out


def build_table(labels_csd: str | Path, feature_csd: str | Path, seed: int = 0) -> pd.DataFrame:
    """One row per labelled clip: clip_id, video_id, sentiment, label, split, f_0..f_{d-1}.

    Clips with no usable feature frames are logged and skipped.
    """
    labels = {vid: (iv, ft) for vid, iv, ft in iter_csd(labels_csd)}
    rows, feats = [], []
    skipped = {"no_video": 0, "no_frames": 0}
    for vid, f_iv, f_x in iter_csd(feature_csd):
        if vid not in labels:
            continue
        l_iv, l_x = labels.pop(vid)
        for i, ((start, end), lab) in enumerate(zip(l_iv, l_x, strict=True)):
            vec = segment_mean(f_iv, f_x, float(start), float(end))
            if vec is None:
                skipped["no_frames"] += 1
                continue
            score = float(lab[0])
            rows.append((f"{vid}[{i}]", vid, score, bin_sentiment(score)))
            feats.append(vec)
    skipped["no_video"] = sum(len(iv) for iv, _ in labels.values())
    if skipped["no_video"] or skipped["no_frames"]:
        log.warning("skipped clips: %s", skipped)
    if not rows:
        raise ValueError("no clips matched between the labels and feature files")
    X = np.vstack(feats)
    df = pd.DataFrame(rows, columns=["clip_id", "video_id", "sentiment", "label"])
    splits = assign_video_splits(df["video_id"].tolist(), seed)
    df["split"] = df["video_id"].map(splits)
    fcols = pd.DataFrame(X, columns=[f"f_{j}" for j in range(X.shape[1])])
    return pd.concat([df, fcols], axis=1)
