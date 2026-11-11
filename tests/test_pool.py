from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from al_core.data import Pool, load_features, make_synthetic_pool, split_pool

FIXTURE = Path(__file__).parent / "fixtures" / "tiny_features.csv"


# --- major: loading a valid table ---------------------------------------------------
def test_load_csv_shapes_and_split():
    pool, split = load_features(FIXTURE)
    assert len(pool) == 6
    assert pool.X.shape == (6, 3)
    assert pool.clip_ids[0] == "c001"
    assert split.tolist().count("test") == 2


def test_load_parquet_roundtrip(tmp_path):
    pytest.importorskip("pyarrow")
    out = tmp_path / "f.parquet"
    pd.read_csv(FIXTURE).to_parquet(out)
    pool, _ = load_features(out)
    assert len(pool) == 6


# --- major: bad tables are rejected, not silently loaded ----------------------------
@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d.drop(columns="label"), "missing required"),
        (lambda d: d.drop(columns=["f_0", "f_1", "f_2"]), "no feature columns"),
        (lambda d: d.assign(clip_id=["a", "a", "b", "c", "d", "e"]), "duplicate clip_id"),
        (lambda d: d.assign(label=[0, None, 1, 1, 2, 2]), "no label"),
        (lambda d: d.assign(f_1=["x", 1, 1, 1, 1, 1]), "non-numeric"),
    ],
)
def test_invalid_tables_raise(tmp_path, mutate, message):
    bad = tmp_path / "bad.csv"
    mutate(pd.read_csv(FIXTURE)).to_csv(bad, index=False)
    with pytest.raises(ValueError, match=message):
        load_features(bad)


def test_missing_file_and_wrong_suffix(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_features(tmp_path / "nope.csv")
    txt = tmp_path / "f.txt"
    txt.write_text("x")
    with pytest.raises(ValueError, match="unsupported"):
        load_features(txt)


# --- major: split is stratified, disjoint and reproducible --------------------------
def test_split_disjoint_complete_and_deterministic():
    pool = make_synthetic_pool(n=1000, seed=1)
    a_train, a_test = split_pool(pool, 0.2, seed=7)
    _, b_test = split_pool(pool, 0.2, seed=7)
    assert set(a_train.clip_ids).isdisjoint(a_test.clip_ids)
    assert len(a_train) + len(a_test) == len(pool)
    assert np.array_equal(a_test.clip_ids, b_test.clip_ids)
    for c, n in pool.class_counts().items():
        assert abs(a_test.class_counts().get(c, 0) - 0.2 * n) <= 1


def test_split_rejects_bad_test_size():
    with pytest.raises(ValueError):
        split_pool(make_synthetic_pool(n=50), test_size=1.5)


# --- minor --------------------------------------------------------------------------
def test_synthetic_is_seeded_and_imbalanced():
    a, b = make_synthetic_pool(seed=3), make_synthetic_pool(seed=3)
    assert np.array_equal(a.X, b.X)
    counts = a.class_counts()
    assert set(counts) == {0, 1, 2, 3}
    assert counts[0] < counts[2]


def test_pool_rejects_mismatched_rows():
    with pytest.raises(ValueError):
        Pool(np.array(["a"]), np.zeros((2, 3)), np.array([0, 1]))


def test_header_whitespace_is_stripped(tmp_path):
    df = pd.read_csv(FIXTURE).rename(columns={"label": "label "})
    p = tmp_path / "ws.csv"
    df.to_csv(p, index=False)
    pool, _ = load_features(p)
    assert len(pool) == 6
