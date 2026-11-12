"""Pool-based active-learning simulation: the pool's true labels play the expert."""

from __future__ import annotations

import zlib

import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

from al_core.data import Pool
from al_core.model import evaluate, make_model
from al_core.strategies import STRATEGIES, Context


def budget_sizes(n_pool: int, fractions: list[float]) -> list[int]:
    """Labelled-set sizes for each budget fraction (sorted, at least 2 clips)."""
    sizes = sorted({max(2, round(f * n_pool)) for f in fractions})
    if sizes[-1] > n_pool:
        raise ValueError("budget larger than the pool")
    return sizes


def simulate(
    pool: Pool,
    test: Pool,
    strategy: str,
    fractions: list[float],
    seed: int,
    batch_size: int = 50,
) -> pd.DataFrame:
    """Label the pool batch by batch, retraining after each; score on the fixed test set.

    The smallest budget is a random seed set, identical for every strategy with the same seed.
    The test set is only ever used for scoring. Returns one row per budget with strategy, seed,
    n_labelled, frac, macro_f1, accuracy, per-class recall and the clip ids labelled so far.
    """
    query = STRATEGIES[strategy]
    sizes = budget_sizes(len(pool), fractions)
    classes = np.unique(np.concatenate([pool.y, test.y]))
    X_scaled = StandardScaler().fit_transform(pool.X)

    labelled = np.random.default_rng(seed).choice(len(pool), size=sizes[0], replace=False)
    rng = np.random.default_rng([seed, zlib.crc32(strategy.encode())])

    rows = []
    model = make_model(seed).fit(pool.X[labelled], pool.y[labelled])
    for target in sizes:
        while len(labelled) < target:
            unlabelled = np.setdiff1d(np.arange(len(pool)), labelled, assume_unique=True)
            k = min(batch_size, target - len(labelled))
            picked = query(Context(model, pool.X, X_scaled, unlabelled, labelled, k, rng))
            labelled = np.concatenate([labelled, picked])
            model = make_model(seed).fit(pool.X[labelled], pool.y[labelled])
        m = evaluate(model, test.X, test.y, classes)
        rows.append(
            {
                "strategy": strategy,
                "seed": seed,
                "n_labelled": len(labelled),
                "frac": len(labelled) / len(pool),
                "macro_f1": m["macro_f1"],
                "accuracy": m["accuracy"],
                **{f"recall_{c}": r for c, r in m["recall"].items()},
                "queried": pool.clip_ids[labelled].tolist(),
            }
        )
    return pd.DataFrame(rows)


def summarise(curves: pd.DataFrame, ceiling: float) -> pd.DataFrame:
    """Per strategy: mean area under the curve, F1 at the 5% budget, labels to reach 90% of ceiling.

    Area under the curve is the mean macro-F1 across budgets (higher = better at every budget).
    """
    out = []
    for strat, g in curves.groupby("strategy"):
        mean = g.groupby("n_labelled")["macro_f1"].agg(["mean", "std"]).reset_index()
        per_seed_aulc = g.groupby("seed")["macro_f1"].mean()
        at5 = mean.iloc[(g.groupby("n_labelled")["frac"].first() - 0.05).abs().argmin()]
        hit = mean[mean["mean"] >= 0.9 * ceiling]
        out.append(
            {
                "strategy": strat,
                "aulc": per_seed_aulc.mean(),
                "aulc_std": per_seed_aulc.std(ddof=1) if len(per_seed_aulc) > 1 else 0.0,
                "n_at_5pct": int(at5["n_labelled"]),
                "f1_at_5pct": at5["mean"],
                "f1_at_5pct_std": at5["std"],
                "n_to_90pct_ceiling": int(hit["n_labelled"].iloc[0]) if len(hit) else None,
            }
        )
    return pd.DataFrame(out).sort_values("aulc", ascending=False).reset_index(drop=True)
