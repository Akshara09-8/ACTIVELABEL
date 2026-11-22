"""Phase 2 unit tests for the query strategies."""

import numpy as np
import pytest
from sklearn.preprocessing import StandardScaler

from al_core.data import make_synthetic_pool
from al_core.model import make_model
from al_core.strategies import STRATEGIES, Context

UNCERTAINTY = ["least_confidence", "margin", "entropy"]


def make_ctx(k=10, n_labelled=40, seed=0):
    pool = make_synthetic_pool(n=400, seed=seed)
    rng = np.random.default_rng(seed)
    labelled = rng.choice(len(pool), n_labelled, replace=False)
    unlabelled = np.setdiff1d(np.arange(len(pool)), labelled)
    model = make_model().fit(pool.X[labelled], pool.y[labelled])
    Xs = StandardScaler().fit_transform(pool.X)
    return Context(model, pool.X, Xs, unlabelled, labelled, k, rng)


# --- major: k unique picks, only from the unlabelled pool ------------------------------
@pytest.mark.parametrize("name", list(STRATEGIES))
def test_returns_k_unique_unlabelled_indices(name):
    ctx = make_ctx(k=10)
    picked = STRATEGIES[name](ctx)
    assert len(picked) == 10
    assert len(set(picked.tolist())) == 10
    assert set(picked.tolist()) <= set(ctx.unlabelled.tolist())


@pytest.mark.parametrize("name", list(STRATEGIES))
def test_can_take_every_remaining_clip(name):
    ctx = make_ctx(k=5)
    ctx.unlabelled = ctx.unlabelled[:5]
    assert sorted(STRATEGIES[name](ctx).tolist()) == sorted(ctx.unlabelled.tolist())


# --- major: uncertainty picks the clips nearest the decision boundary -------------------
@pytest.mark.parametrize("name", UNCERTAINTY)
def test_uncertainty_picks_points_on_the_boundary(name):
    # class 0 on the left, class 1 on the right: the boundary is x = 0
    X_lab = np.array([[-3.0, 0], [-2.5, 0.5], [-2.0, -0.5], [3.0, 0], [2.5, 0.5], [2.0, -0.5]])
    y_lab = np.array([0, 0, 0, 1, 1, 1])
    xs = np.linspace(-3, 3, 61)
    X_unl = np.column_stack([xs, np.zeros_like(xs)])
    X = np.vstack([X_lab, X_unl])
    model = make_model().fit(X_lab, y_lab)
    ctx = Context(model, X, X, np.arange(6, len(X)), np.arange(6), 3, np.random.default_rng(0))
    picked_x = X[STRATEGIES[name](ctx), 0]
    assert np.all(np.abs(picked_x) <= 0.15)


# --- minor ---------------------------------------------------------------------------------
def test_diversity_spreads_out_more_than_uncertainty():
    ctx = make_ctx(k=20)

    def mean_pairwise(idx):
        P = ctx.X[idx]
        return np.sqrt(((P[:, None] - P[None]) ** 2).sum(-1)).mean()

    spread = {n: mean_pairwise(STRATEGIES[n](make_ctx(k=20))) for n in ["coreset", "margin"]}
    assert spread["coreset"] > spread["margin"]


def test_coreset_first_pick_is_farthest_from_labelled():
    ctx = make_ctx(k=1)
    first = STRATEGIES["coreset"](ctx)[0]
    d = ((ctx.X[ctx.unlabelled][:, None] - ctx.X[ctx.labelled][None]) ** 2).sum(-1).min(1)
    assert first == ctx.unlabelled[np.argmax(d)]


def test_hybrid_picks_uncertain_clips_from_different_groups():
    ctx = make_ctx(k=10)
    picked = STRATEGIES["hybrid"](ctx)
    assert len(set(picked.tolist())) == 10
    assert set(picked.tolist()) <= set(ctx.unlabelled.tolist())
    # every pick is among the 10k most uncertain clips
    unc = 1 - ctx.model.predict_proba(ctx.X_raw[ctx.unlabelled]).max(axis=1)
    top = set(ctx.unlabelled[np.argsort(-unc)[:100]].tolist())
    assert set(picked.tolist()) <= top

    # and they are more spread out than the 10 most uncertain clips
    def spread(idx):
        P = ctx.X[idx]
        return np.sqrt(((P[:, None] - P[None]) ** 2).sum(-1)).mean()

    assert spread(picked) > spread(ctx.unlabelled[np.argsort(-unc)[:10]])
