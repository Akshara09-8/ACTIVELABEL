"""Phase 2 tests for the simulation loop, sweep, summary and plot."""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from al_core.data import make_synthetic_pool, split_pool
from al_core.simulate import budget_sizes, simulate, summarise
from experiments.plot import plot_curves
from experiments.run_al import FRACTIONS, ceiling, run_sweep

FRACS = [0.02, 0.04, 0.06]


@pytest.fixture(scope="module")
def data():
    return split_pool(make_synthetic_pool(n=800, seed=1), test_size=0.25, seed=0)


@pytest.fixture(scope="module")
def sweep(data):
    pool, test = data
    return run_sweep(pool, test, ["random", "margin", "coreset"], range(2), 10, n_jobs=1)


# --- major: no leakage ---------------------------------------------------------------------
@pytest.mark.parametrize("strategy", ["random", "entropy", "kmeans", "coreset"])
def test_no_test_clip_is_ever_queried(data, strategy):
    pool, test = data
    rows = simulate(pool, test, strategy, FRACS, seed=0, batch_size=10)
    queried = set(rows["queried"].iloc[-1])
    assert queried.isdisjoint(test.clip_ids)
    assert len(queried) == rows["n_labelled"].iloc[-1]  # no clip labelled twice


def test_test_set_is_fixed_across_strategies_and_seeds(data):
    pool, test = data
    before = test.clip_ids.copy(), test.X.copy()
    for s in ["random", "margin"]:
        for seed in (0, 1):
            simulate(pool, test, s, FRACS, seed=seed, batch_size=10)
    assert np.array_equal(before[0], test.clip_ids)
    assert np.array_equal(before[1], test.X)


def test_run_sweep_refuses_leaked_queries(data, monkeypatch):
    pool, test = data
    import experiments.run_al as run_al

    def leaky(pool_, test_, *a, **k):
        return pd.DataFrame([{"strategy": "random", "queried": [test_.clip_ids[0]]}])

    monkeypatch.setattr(run_al, "simulate", leaky)
    with pytest.raises(RuntimeError, match="test clips were queried"):
        run_al.run_sweep(pool, test, ["random"], [0], n_jobs=1)


# --- major: reproducible -------------------------------------------------------------------
@pytest.mark.parametrize("strategy", ["random", "least_confidence", "kmeans", "coreset"])
def test_same_seed_gives_the_same_curve(data, strategy):
    pool, test = data
    a = simulate(pool, test, strategy, FRACS, seed=3, batch_size=10)
    b = simulate(pool, test, strategy, FRACS, seed=3, batch_size=10)
    pd.testing.assert_frame_equal(a, b)


def test_all_strategies_share_the_seed_set(sweep):
    first = sweep[sweep["n_labelled"] == sweep["n_labelled"].min()]
    for _, g in first.groupby("seed"):
        assert g["macro_f1"].nunique() == 1  # identical model before any querying


# --- minor ---------------------------------------------------------------------------------
def test_results_csv_columns(sweep):
    for col in ["strategy", "family", "seed", "n_labelled", "frac", "accuracy", "macro_f1"]:
        assert col in sweep.columns
    assert "queried" not in sweep.columns
    assert len(sweep) == 3 * 2 * len(FRACTIONS)


def test_budget_sizes():
    assert budget_sizes(1000, FRACTIONS) == list(range(10, 101, 10))
    assert budget_sizes(50, [0.01]) == [2]
    with pytest.raises(ValueError):
        budget_sizes(10, [2.0])


def test_summary_has_one_row_per_strategy(sweep):
    s = summarise(sweep, ceiling=0.6)
    assert sorted(s["strategy"]) == ["coreset", "margin", "random"]
    assert s["aulc"].is_monotonic_decreasing


def test_plot_has_labels_legend_and_ceiling(sweep, data, tmp_path):
    pool, test = data
    out = tmp_path / "p.png"
    fig = plot_curves(sweep, ceiling(pool, test), "t", len(pool), ["random", "margin"], out)
    try:
        assert out.stat().st_size > 10_000
        ax = fig.axes[0]
        assert "% of pool" in ax.get_xlabel() and ax.get_ylabel()
        assert ax.get_legend() is not None
        assert any("All labels" in t.get_text() for t in ax.texts)
    finally:
        plt.close(fig)
