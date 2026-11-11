"""Phase 1 major test: the features carry signal (full-data model beats the majority guess)."""

import numpy as np

from al_core.data import make_synthetic_pool, split_pool
from al_core.model import evaluate, make_model
from experiments.baseline import run


def test_full_data_beats_majority_on_synthetic():
    res = run([])
    assert res["full_data"]["macro_f1"] > res["majority"]["macro_f1"] + 0.2
    assert res["n_train"] + res["n_test"] == 2000


def test_baseline_uses_split_column(tmp_path):
    pool = make_synthetic_pool(n=300, seed=2)
    import pandas as pd

    df = pd.DataFrame(pool.X, columns=[f"f_{i}" for i in range(pool.X.shape[1])])
    df.insert(0, "clip_id", pool.clip_ids)
    df.insert(1, "label", pool.y)
    df.insert(2, "split", ["test" if i % 5 == 0 else "train" for i in range(300)])
    p = tmp_path / "t.csv"
    df.to_csv(p, index=False)
    res = run([str(p)])
    assert res["n_test"] == 60


def test_model_is_deterministic_and_metrics_complete():
    train, test = split_pool(make_synthetic_pool(n=500, seed=4), 0.2, seed=0)
    a = make_model(seed=1).fit(train.X, train.y).predict(test.X)
    b = make_model(seed=1).fit(train.X, train.y).predict(test.X)
    assert np.array_equal(a, b)
    m = evaluate(make_model().fit(train.X, train.y), test.X, test.y, train.classes)
    assert set(m["recall"]) == {"0", "1", "2", "3"}
    assert 0 <= m["macro_f1"] <= 1
