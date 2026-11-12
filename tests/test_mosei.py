"""Phase 1 tests for the CMU-MOSEI exporter, run against small fake .csd files."""

import numpy as np
import pandas as pd
import pytest

h5py = pytest.importorskip("h5py")

from al_core.data import load_features  # noqa: E402
from al_core.data.mosei import (  # noqa: E402
    assign_video_splits,
    bin_sentiment,
    build_table,
    segment_mean,
)
from experiments.export_mosei import main as export_main  # noqa: E402


def write_csd(path, name, videos):
    with h5py.File(path, "w") as f:
        data = f.create_group(name).create_group("data")
        for vid, (iv, x) in videos.items():
            g = data.create_group(vid)
            g["intervals"] = np.asarray(iv, dtype=float)
            g["features"] = np.asarray(x, dtype=float)


@pytest.fixture
def fake_mosei(tmp_path):
    # 2 videos, 2 labelled segments each; features at 1 frame per second, 3 dims
    labels = {
        "vidA": ([[0, 2], [2, 4]], [[1.5, 0, 0, 0, 0, 0, 0], [-0.4, 0, 0, 0, 0, 0, 0]]),
        "vidB": ([[0, 2], [10, 12]], [[0.0, 0, 0, 0, 0, 0, 0], [2.0, 0, 0, 0, 0, 0, 0]]),
        "vidC": ([[0, 1]], [[1.0, 0, 0, 0, 0, 0, 0]]),  # no features for this video
    }
    frames = [[t, t + 1] for t in range(4)]
    feats = {
        "vidA": (frames, [[1, 1, 1], [3, 3, 3], [5, 5, 5], [7, 7, 7]]),
        # vidB second segment (10-12 s) has no frames; one frame has an inf value
        "vidB": (frames, [[0, 0, np.inf], [2, 2, 2], [4, 4, 4], [6, 6, 6]]),
    }
    lp, fp = tmp_path / "labels.csd", tmp_path / "facet.csd"
    write_csd(lp, "All Labels", labels)
    write_csd(fp, "FACET 4.2", feats)
    return lp, fp


# --- major: every exported clip has exactly one clean, same-length vector -------------
def test_build_table_one_clean_row_per_usable_clip(fake_mosei, caplog):
    df = build_table(*fake_mosei)
    assert df["clip_id"].tolist() == ["vidA[0]", "vidA[1]", "vidB[0]"]
    fcols = [c for c in df.columns if c.startswith("f_")]
    assert len(fcols) == 3
    assert not df[fcols].isna().any().any()
    assert df.loc[0, fcols].tolist() == [2.0, 2.0, 2.0]  # mean of frames 0-1 and 1-2
    assert df.loc[2, "f_2"] == 2.0  # inf ignored, mean of the remaining finite value
    assert df["label"].tolist() == [2, 0, 1]
    assert "skipped clips" in caplog.text  # vidB[1] and vidC[0] logged, not crashed


def test_export_cli_writes_a_loadable_table(fake_mosei, tmp_path, capsys):
    out = tmp_path / "mosei.parquet"
    assert (
        export_main(
            ["--labels", str(fake_mosei[0]), "--features", str(fake_mosei[1]), "--out", str(out)]
        )
        == 0
    )
    pool, split = load_features(out)
    assert len(pool) == 3
    assert set(split) <= {"train", "valid", "test"}
    assert "per 100 clips" in capsys.readouterr().out


def test_split_is_by_video_and_seeded():
    vids = [f"v{i}" for i in range(100)]
    a, b = assign_video_splits(vids, seed=5), assign_video_splits(vids, seed=5)
    assert a == b
    counts = pd.Series(a).value_counts().to_dict()
    assert counts == {"train": 70, "test": 20, "valid": 10}


# --- minor ------------------------------------------------------------------------------
def test_export_is_deterministic(fake_mosei):
    pd.testing.assert_frame_equal(build_table(*fake_mosei), build_table(*fake_mosei))


@pytest.mark.parametrize(("score", "cls"), [(-3, 0), (-0.01, 0), (0, 1), (0.01, 2), (3, 2)])
def test_bin_sentiment(score, cls):
    assert bin_sentiment(score) == cls


def test_segment_mean_edge_cases():
    iv = np.array([[0, 1], [1, 2]], dtype=float)
    x = np.array([[np.nan, 1], [np.nan, 3]])
    assert segment_mean(iv, x, 5, 6) is None  # no overlap
    assert segment_mean(iv, x, 0, 2) is None  # a whole column is missing


def test_rejects_non_csd_file(tmp_path, fake_mosei):
    bad = tmp_path / "bad.h5"
    with h5py.File(bad, "w") as f:
        f.create_group("a")
        f.create_group("b")
    with pytest.raises(ValueError, match="computational-sequence"):
        build_table(bad, fake_mosei[1])


# --- text features: several files side by side ------------------------------------------
@pytest.fixture
def fake_words(tmp_path):
    # word vectors (2 dims); vidA's second segment (2-4 s) only has a silence (all zeros)
    words = {
        "vidA": ([[0, 1], [1, 2], [2, 4]], [[1, 0], [3, 2], [0, 0]]),
        "vidB": ([[0, 2]], [[5, 5]]),
    }
    p = tmp_path / "words.csd"
    write_csd(p, "glove_vectors", words)
    return p


def test_combines_feature_files_side_by_side(fake_mosei, fake_words):
    labels, facet = fake_mosei
    df = build_table(labels, [facet, fake_words])
    # vidA[1] has only a silence in the words file, so it is dropped; vidB[0] keeps both
    assert df["clip_id"].tolist() == ["vidA[0]", "vidB[0]"]
    fcols = [c for c in df.columns if c.startswith("f_")]
    assert len(fcols) == 3 + 2
    assert df.loc[0, fcols].tolist() == [2.0, 2.0, 2.0, 2.0, 1.0]  # facet mean, then word mean


def test_all_zero_frames_are_ignored():
    iv = np.array([[0, 1], [1, 2], [2, 3]], dtype=float)
    x = np.array([[0.0, 0.0], [4.0, 2.0], [0.0, 0.0]])
    assert segment_mean(iv, x, 0, 3).tolist() == [4.0, 2.0]
    assert segment_mean(iv, x, 2, 3) is None


def test_export_cli_accepts_several_feature_files(fake_mosei, fake_words, tmp_path):
    out = tmp_path / "both.csv"
    args = ["--labels", str(fake_mosei[0]), "--features", str(fake_mosei[1]), str(fake_words)]
    assert export_main([*args, "--out", str(out)]) == 0
    pool, _ = load_features(out)
    assert pool.X.shape == (2, 5)
