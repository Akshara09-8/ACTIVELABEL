"""Export CMU-MOSEI .csd files to one features table (one row per labelled clip).

Usage:
    python -m experiments.export_mosei \
        --labels data/mosei/CMU_MOSEI_Labels.csd \
        --features data/mosei/CMU_MOSEI_VisualFacet42.csd [more .csd files] \
        --out data/mosei_facial_text_features.parquet
"""

from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path

from al_core.data.mosei import build_table


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--labels", required=True, type=Path)
    p.add_argument("--features", required=True, type=Path, nargs="+", help="one or more .csd files")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    t0 = time.perf_counter()
    df = build_table(args.labels, args.features, seed=args.seed)
    secs = time.perf_counter() - t0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.suffix == ".csv":
        df.to_csv(args.out, index=False)
    else:
        df.to_parquet(args.out, index=False)

    n_feat = sum(c.startswith("f_") for c in df.columns)
    print(f"wrote {args.out}: {len(df)} clips, {n_feat} features")
    print(f"labels: {df['label'].value_counts().sort_index().to_dict()}  (0 neg, 1 neu, 2 pos)")
    print(f"splits: {df['split'].value_counts().to_dict()}")
    print(f"time:   {secs:.1f} s total, {100 * secs / len(df):.2f} s per 100 clips")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
