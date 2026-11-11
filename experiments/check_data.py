"""Print a summary of a features table, or of the synthetic pool if no path is given.

Usage:
    python -m experiments.check_data                 # synthetic
    python -m experiments.check_data path/to/file.parquet
"""

from __future__ import annotations

import sys

from al_core.data import load_features, make_synthetic_pool, split_pool


def main(argv: list[str]) -> int:
    if argv:
        pool, split = load_features(argv[0])
        source = argv[0]
    else:
        pool, split = make_synthetic_pool(), None
        source = "synthetic"
    train, test = split_pool(pool, test_size=0.2, seed=0)
    print(f"source:      {source}")
    print(f"clips:       {len(pool)}  features: {pool.X.shape[1]}")
    print(f"classes:     {pool.class_counts()}")
    if split is not None:
        print(f"split col:   {split.value_counts().to_dict()}")
    print(f"pool / test: {len(train)} / {len(test)}")
    print(f"5% budget:   {round(0.05 * len(train))} labels")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
