"""Query strategies: given the current model and pool, pick the next k clips to label.

Every strategy takes a Context and returns k unique pool indices drawn from ctx.unlabelled.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from sklearn.cluster import MiniBatchKMeans
from sklearn.metrics import pairwise_distances_argmin_min


@dataclass
class Context:
    model: object  # fitted classifier with predict_proba
    X_raw: np.ndarray  # whole pool, raw features (what the model takes)
    X: np.ndarray  # whole pool, standardised (used for distances)
    unlabelled: np.ndarray  # pool indices not yet labelled
    labelled: np.ndarray  # pool indices already labelled
    k: int
    rng: np.random.Generator


def _top_k(scores: np.ndarray, ctx: Context) -> np.ndarray:
    """Indices of the k highest scores; ties broken randomly but reproducibly."""
    jitter = ctx.rng.random(len(scores)) * 1e-12
    order = np.argsort(-(scores + jitter), kind="stable")[: ctx.k]
    return ctx.unlabelled[order]


def _proba(ctx: Context) -> np.ndarray:
    return ctx.model.predict_proba(ctx.X_raw[ctx.unlabelled])


def random_sampling(ctx: Context) -> np.ndarray:
    return ctx.rng.choice(ctx.unlabelled, size=ctx.k, replace=False)


def least_confidence(ctx: Context) -> np.ndarray:
    """Clips whose top predicted class has the lowest probability."""
    return _top_k(1.0 - _proba(ctx).max(axis=1), ctx)


def margin(ctx: Context) -> np.ndarray:
    """Clips where the top two classes are closest."""
    p = np.sort(_proba(ctx), axis=1)
    return _top_k(-(p[:, -1] - p[:, -2]), ctx)


def entropy(ctx: Context) -> np.ndarray:
    """Clips whose predicted class distribution is most spread out."""
    p = np.clip(_proba(ctx), 1e-12, 1.0)
    return _top_k(-(p * np.log(p)).sum(axis=1), ctx)


def kmeans_diversity(ctx: Context) -> np.ndarray:
    """Cluster the unlabelled pool into k groups; take the clip nearest each centre."""
    Xu = ctx.X[ctx.unlabelled]
    seed = int(ctx.rng.integers(2**31))
    km = MiniBatchKMeans(n_clusters=ctx.k, n_init=3, random_state=seed, batch_size=1024).fit(Xu)
    d = km.transform(Xu)  # distance of every clip to every centre
    chosen: list[int] = []
    taken = np.zeros(len(Xu), dtype=bool)
    for c in range(ctx.k):  # nearest unused clip to each centre
        order = np.argsort(d[:, c])
        j = next(int(i) for i in order if not taken[i])
        taken[j] = True
        chosen.append(j)
    return ctx.unlabelled[np.array(chosen)]


def coreset(ctx: Context) -> np.ndarray:
    """Greedy k-centre: repeatedly take the clip farthest from everything labelled so far."""
    Xu = ctx.X[ctx.unlabelled]
    Xl = ctx.X[ctx.labelled]
    _, dist = pairwise_distances_argmin_min(Xu, Xl)  # chunked, so memory stays small
    min_d = dist**2
    chosen: list[int] = []
    for _ in range(ctx.k):
        j = int(np.argmax(min_d))
        chosen.append(j)
        min_d = np.minimum(min_d, ((Xu - Xu[j]) ** 2).sum(-1))
        min_d[j] = -np.inf
    return ctx.unlabelled[np.array(chosen)]


HYBRID_POOL_FACTOR = 10


def hybrid(ctx: Context) -> np.ndarray:
    """Uncertainty, then diversity: take the 10k least-confident clips, cluster them into k
    groups, and pick the most uncertain clip in each group. Avoids a batch of near-duplicates."""
    unc = 1.0 - _proba(ctx).max(axis=1)
    m = min(len(unc), HYBRID_POOL_FACTOR * ctx.k)
    if m <= ctx.k:
        return _top_k(unc, ctx)
    top = np.argsort(-unc, kind="stable")[:m]  # positions within ctx.unlabelled
    seed = int(ctx.rng.integers(2**31))
    km = MiniBatchKMeans(n_clusters=ctx.k, n_init=3, random_state=seed, batch_size=1024)
    groups = km.fit_predict(ctx.X[ctx.unlabelled[top]])
    chosen = []
    for g in range(ctx.k):
        members = top[groups == g]
        if len(members):
            chosen.append(members[np.argmax(unc[members])])
    rest = [i for i in top if i not in set(chosen)]  # an empty cluster: top up by uncertainty
    chosen += rest[: ctx.k - len(chosen)]
    return ctx.unlabelled[np.array(chosen)]


STRATEGIES: dict[str, Callable[[Context], np.ndarray]] = {
    "random": random_sampling,
    "least_confidence": least_confidence,
    "margin": margin,
    "entropy": entropy,
    "kmeans": kmeans_diversity,
    "coreset": coreset,
    "hybrid": hybrid,
}

FAMILY = {
    "random": "random",
    "least_confidence": "uncertainty",
    "margin": "uncertainty",
    "entropy": "uncertainty",
    "kmeans": "diversity",
    "coreset": "diversity",
    "hybrid": "hybrid",
}

# Fixed before any results were seen: the one variant per family shown on the headline plot.
HEADLINE = ("random", "least_confidence", "kmeans")
