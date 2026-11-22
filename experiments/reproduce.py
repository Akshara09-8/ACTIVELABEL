"""Reproduce every result in the write-up with one command.

    python -m experiments.reproduce                 # synthetic always; MOSEI if its files are there
    python -m experiments.reproduce --download      # also fetch the 3 MOSEI files (~3.2 GB) first
    python -m experiments.reproduce --synthetic-only

Steps: baseline + active-learning sweep for each dataset -> results/*.csv, docs/figures/*.png,
then the tables in README.md and docs/report.md are rewritten from those CSVs.
"""

from __future__ import annotations

import argparse
import time
import urllib.request
from pathlib import Path

from experiments import baseline, export_mosei, make_tables, run_al

ROOT = Path(__file__).resolve().parent.parent
MOSEI = ROOT / "data" / "mosei"
MIRROR = "https://huggingface.co/datasets/reeha-parkar/cmu-mosei-comp-seq/resolve/main/data/"
LABELS = "CMU_MOSEI_Labels.csd"
FACET = "CMU_MOSEI_VisualFacet42.csd"
WORDS = "CMU_MOSEI_TimestampedWordVectors.csd"
TABLES = {
    "mosei_facial": [FACET],
    "mosei_text": [WORDS],
    "mosei_facial_text": [FACET, WORDS],
}


def download(name: str) -> None:
    dest = MOSEI / name
    if dest.exists():
        return
    MOSEI.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(".part")
    print(f"downloading {name} …", flush=True)
    with urllib.request.urlopen(MIRROR + name, timeout=60) as r, open(part, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    part.replace(dest)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Reproduce every result")
    p.add_argument("--download", action="store_true", help="fetch the MOSEI files first")
    p.add_argument("--synthetic-only", action="store_true")
    p.add_argument("--seeds", type=int, default=5)
    args = p.parse_args(argv)
    t0 = time.perf_counter()

    baseline.main([])
    run_al.main(["--seeds", str(args.seeds)])

    if not args.synthetic_only:
        if args.download:
            for f in [LABELS, FACET, WORDS]:
                download(f)
        if all((MOSEI / f).exists() for f in [LABELS, FACET, WORDS]):
            for name, feats in TABLES.items():
                table = ROOT / "data" / f"{name}_features.parquet"
                if not table.exists():
                    export_mosei.main(
                        ["--labels", str(MOSEI / LABELS), "--features"]
                        + [str(MOSEI / f) for f in feats]
                        + ["--out", str(table)]
                    )
                baseline.main([str(table)])
                run_al.main([str(table), "--seeds", str(args.seeds)])
        else:
            print("MOSEI files not found in data/mosei/; skipped (use --download to fetch them)")

    make_tables.main([])
    print(f"done in {(time.perf_counter() - t0) / 60:.1f} min")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
