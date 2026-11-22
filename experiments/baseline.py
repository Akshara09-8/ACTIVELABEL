"""Full-data baseline (the ceiling) versus always guessing the majority class.

Usage:
    python -m experiments.baseline                          # synthetic pool
    python -m experiments.baseline data/mosei_facial_text_features.parquet

Writes experiments/results/baseline_<name>.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from al_core.data import Pool, load_features, make_synthetic_pool, split_pool
from al_core.model import evaluate, make_majority_baseline, make_model

RESULTS = Path(__file__).resolve().parent.parent / "results"


def train_test(argv: list[str]) -> tuple[str, Pool, Pool]:
    if not argv:
        train, test = split_pool(make_synthetic_pool(), test_size=0.2, seed=0)
        return "synthetic", train, test
    path = Path(argv[0])
    pool, split = load_features(path)
    if split is None:
        train, test = split_pool(pool, test_size=0.2, seed=0)
    else:
        is_test = (split == "test").to_numpy()
        train, test = pool.subset(~is_test), pool.subset(is_test)  # train + valid vs test
    return path.stem, train, test


def run(argv: list[str]) -> dict:
    name, train, test = train_test(argv)
    classes = train.classes
    full = make_model(seed=0).fit(train.X, train.y)
    majority = make_majority_baseline().fit(train.X, train.y)
    return {
        "source": name,
        "n_train": len(train),
        "n_test": len(test),
        "classes": train.class_counts(),
        "full_data": evaluate(full, test.X, test.y, classes),
        "majority": evaluate(majority, test.X, test.y, classes),
    }


def main(argv: list[str]) -> int:
    res = run(argv)
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"baseline_{res['source']}.json"
    out.write_text(json.dumps(res, indent=2), newline="\n")
    f, m = res["full_data"], res["majority"]
    print(f"source:     {res['source']}  train {res['n_train']} / test {res['n_test']}")
    print(f"full data:  macro-F1 {f['macro_f1']:.3f}  accuracy {f['accuracy']:.3f}")
    print(f"majority:   macro-F1 {m['macro_f1']:.3f}  accuracy {m['accuracy']:.3f}")
    print(f"saved:      {out}")
    if f["macro_f1"] <= m["macro_f1"]:
        print("WARNING: features carry no signal; active-learning results would be meaningless")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
