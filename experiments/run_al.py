"""Phase 2 sweep: every strategy x seed x budget, then the learning-curve plots.

Usage:
    python -m experiments.run_al                                  # synthetic pool
    python -m experiments.run_al data/mosei_facial_text_features.parquet
    python -m experiments.run_al --seeds 2 --strategies random margin   # quick run

Writes to experiments/results/:
    al_<name>.csv           one row per strategy, seed and budget
    al_<name>_summary.csv   one row per strategy
    al_<name>.png           headline plot (one variant per family, fixed in advance)
    al_<name>_all.png       every variant
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from al_core.data import Pool, load_features, make_synthetic_pool, split_pool
from al_core.model import evaluate, make_model
from al_core.simulate import simulate, summarise
from al_core.strategies import FAMILY, HEADLINE, STRATEGIES

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"  # tracked: every reported number comes from these files
FIGURES = ROOT / "docs" / "figures"
FRACTIONS = [round(0.01 * i, 2) for i in range(1, 11)]  # 1% .. 10% of the pool


def load(path: str | None) -> tuple[str, Pool, Pool]:
    if path is None:
        pool, test = split_pool(make_synthetic_pool(), test_size=0.2, seed=0)
        return "synthetic", pool, test
    data, split = load_features(path)
    if split is None:
        pool, test = split_pool(data, test_size=0.2, seed=0)
    else:
        is_test = (split == "test").to_numpy()
        pool, test = data.subset(~is_test), data.subset(is_test)
    return Path(path).stem.replace("_features", ""), pool, test


def run_sweep(pool: Pool, test: Pool, strategies, seeds, batch_size=50, n_jobs=-1):
    jobs = [(s, seed) for s in strategies for seed in seeds]
    frames = Parallel(n_jobs=n_jobs)(
        delayed(simulate)(pool, test, s, FRACTIONS, seed, batch_size) for s, seed in jobs
    )
    curves = pd.concat(frames, ignore_index=True)
    test_ids = set(test.clip_ids)
    leaked = sum(len(test_ids.intersection(q)) for q in curves["queried"])
    if leaked:
        raise RuntimeError(f"{leaked} test clips were queried")
    curves.insert(1, "family", curves["strategy"].map(FAMILY))
    return curves.drop(columns="queried")


def ceiling(pool: Pool, test: Pool) -> dict:
    classes = np.unique(np.concatenate([pool.y, test.y]))
    return evaluate(make_model(0).fit(pool.X, pool.y), test.X, test.y, classes)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Active-learning sweep")
    p.add_argument("path", nargs="?", default=None)
    p.add_argument("--seeds", type=int, default=5)
    p.add_argument("--strategies", nargs="+", default=list(STRATEGIES))
    p.add_argument("--batch", type=int, default=50)
    p.add_argument("--jobs", type=int, default=-1)
    p.add_argument(
        "--append",
        action="store_true",
        help="add these strategies to existing results (replacing their old rows)",
    )
    args = p.parse_args(argv)

    t0 = time.perf_counter()
    name, pool, test = load(args.path)
    top = ceiling(pool, test)
    curves = run_sweep(pool, test, args.strategies, range(args.seeds), args.batch, args.jobs)
    old = RESULTS / f"al_{name}.csv"
    if args.append and old.exists():
        prev = pd.read_csv(old)
        curves = pd.concat(
            [prev[~prev["strategy"].isin(args.strategies)], curves], ignore_index=True
        )
    strategies = [s for s in STRATEGIES if s in set(curves["strategy"])]
    summary = summarise(curves, top["macro_f1"])
    secs = time.perf_counter() - t0

    RESULTS.mkdir(exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    # LF line endings on every OS, so rerunning leaves git clean
    curves.to_csv(RESULTS / f"al_{name}.csv", index=False, lineterminator="\n")
    summary.to_csv(RESULTS / f"al_{name}_summary.csv", index=False, lineterminator="\n")

    from experiments.plot import plot_curves  # matplotlib only needed here

    shown = [s for s in HEADLINE if s in strategies] or strategies
    import matplotlib.pyplot as plt

    for strats, suffix in [(shown, ""), (strategies, "_all")]:
        out = FIGURES / f"learning_curve_{name}{suffix}.png"
        plt.close(plot_curves(curves, top, name, len(pool), strats, out))

    print(f"data: {name}  pool {len(pool)}  test {len(test)}  seeds {args.seeds}")
    print(f"ceiling (100% of pool): macro-F1 {top['macro_f1']:.3f}  accuracy {top['accuracy']:.3f}")
    with pd.option_context("display.width", 140, "display.precision", 3):
        print(summary.to_string(index=False))
    print(f"time: {secs / 60:.1f} min   results in {RESULTS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
