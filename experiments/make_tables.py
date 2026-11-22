"""Write the results tables into README.md and docs/report.md from the CSVs in results/.

Every number in those tables comes from here, so the write-up cannot drift from the data.
Blocks live between markers:  <!-- results:NAME -->  ...  <!-- /results:NAME -->

Usage:
    python -m experiments.make_tables          # rewrite the blocks
    python -m experiments.make_tables --check  # exit 1 if a document is out of date
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
DOCS = [ROOT / "README.md", ROOT / "docs" / "report.md"]

DATASETS = [  # (results name, baseline file, column title)
    ("mosei_facial_text", "baseline_mosei_facial_text_features", "MOSEI facial + text"),
    ("mosei_text", "baseline_mosei_text_features", "MOSEI text"),
    ("mosei_facial", "baseline_mosei_facial_features", "MOSEI facial"),
    ("synthetic", "baseline_synthetic", "Synthetic"),
]
ORDER = ["random", "least_confidence", "margin", "entropy", "kmeans", "coreset", "hybrid"]
NAMES = {
    "random": "Random",
    "least_confidence": "Uncertainty: least confidence",
    "margin": "Uncertainty: margin",
    "entropy": "Uncertainty: entropy",
    "kmeans": "Diversity: k-means",
    "coreset": "Diversity: core-set",
    "hybrid": "Hybrid: uncertain, then spread out",
}
HEADLINE = "least_confidence"


def curves(name: str) -> pd.DataFrame:
    return pd.read_csv(RESULTS / f"al_{name}.csv")


def baseline(file: str) -> dict:
    return json.loads((RESULTS / f"{file}.json").read_text())


def at_budget(df: pd.DataFrame, frac: float = 0.05) -> tuple[int, pd.DataFrame]:
    """Rows at the budget closest to frac, pivoted to seed x strategy macro-F1."""
    sizes = df.groupby("n_labelled")["frac"].first()
    n = int((sizes - frac).abs().idxmin())
    return n, df[df["n_labelled"] == n].pivot(index="seed", columns="strategy", values="macro_f1")


def labels_for_random_to_match(df: pd.DataFrame, target: float) -> tuple[int | None, float | None]:
    """Smallest budget at which random's mean macro-F1 reaches target."""
    mean = df[df["strategy"] == "random"].groupby("n_labelled")[["macro_f1", "frac"]].mean()
    hit = mean[mean["macro_f1"] >= target - 5e-4]
    if hit.empty:
        return None, None
    return int(hit.index[0]), float(hit["frac"].iloc[0])


def headline_block() -> str:
    df = curves("mosei_facial_text")
    n, p = at_budget(df)
    unc, rnd = p[HEADLINE].mean(), p["random"].mean()
    wins = int(((p[HEADLINE] - p["random"]) > 0).sum())
    n_match, frac_match = labels_for_random_to_match(df, unc)
    pool = int(round(n / df[df["n_labelled"] == n]["frac"].iloc[0]))
    match = (
        f"random picking needs {n_match:,} labels ({frac_match:.0%} of the pool) to reach the same"
        if n_match
        else "random picking does not reach it within 10% of the pool"
    )
    return (
        f"**With facial + text features, label the clips the model is least sure about.** "
        f"At a 5% budget ({n:,} of {pool:,} clips), uncertainty sampling reaches macro-F1 "
        f"{unc:.3f} against {rnd:.3f} for random, better in {wins} of {p.shape[0]} seeds; "
        f"{match}."
    )


def table_block() -> str:
    cols = []
    for name, _, title in DATASETS:
        n, p = at_budget(curves(name))
        cols.append((title, n, p))
    head = "| strategy | " + " | ".join(f"{t} ({n:,} labels)" for t, n, _ in cols) + " |"
    sep = "|---" * (len(cols) + 1) + "|"
    rows = [head, sep]
    for s in ORDER:
        cells = []
        for _, _, p in cols:
            if s not in p:
                cells.append("—")
                continue
            m = p[s].mean()
            if s == "random":
                cells.append(f"{m:.3f}")
            else:
                d = p[s] - p["random"]
                cell = f"{m:.3f} ({d.mean():+.3f}, {int((d > 0).sum())}/{len(d)})"
                cells.append(f"**{cell}**" if (d > 0).all() else cell)
        rows.append(f"| {NAMES[s]} | " + " | ".join(cells) + " |")
    ceil = [f"*{baseline(b)['full_data']['macro_f1']:.3f}*" for _, b, _ in DATASETS]
    rows.append("| *All labels (ceiling)* | " + " | ".join(ceil) + " |")
    note = (
        "\n\nMacro-F1 at 5% of the pool, mean of 5 seeds. In brackets: the mean difference from "
        "random (paired by seed) and the number of seeds where the strategy beat random. **Bold**: "
        "better than random in every seed. Source: `results/al_*.csv`, `results/baseline_*.json`."
    )
    return "\n".join(rows) + note


def ceilings_block() -> str:
    rows = [
        "| data | features | clips (pool / test) | macro-F1 | accuracy | majority-class macro-F1 |",
        "|---|---|---|---|---|---|",
    ]
    for name, b, title in reversed(DATASETS):
        r = baseline(b)
        nfeat = {"synthetic": 32, "mosei_facial": 35, "mosei_text": 300}.get(name, 335)
        rows.append(
            f"| {title} | {nfeat} | {r['n_train']:,} / {r['n_test']:,} | "
            f"{r['full_data']['macro_f1']:.3f} | {r['full_data']['accuracy']:.3f} | "
            f"{r['majority']['macro_f1']:.3f} |"
        )
    return "\n".join(rows)


BLOCKS = {"headline": headline_block, "table": table_block, "ceilings": ceilings_block}


def render(text: str) -> str:
    for name, fn in BLOCKS.items():
        pattern = re.compile(rf"(<!-- results:{name} -->).*?(<!-- /results:{name} -->)", re.S)
        if pattern.search(text):
            body = fn()
            text = pattern.sub(lambda m, b=body: f"{m.group(1)}\n{b}\n{m.group(2)}", text)
    return text


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--check", action="store_true")
    args = p.parse_args(argv)
    stale = []
    for doc in DOCS:
        if not doc.exists():
            continue
        old = doc.read_text(encoding="utf-8")
        new = render(old)
        if new != old:
            stale.append(doc.relative_to(ROOT).as_posix())
            if not args.check:
                doc.write_text(new, encoding="utf-8", newline="\n")
    if args.check and stale:
        print(f"out of date with results/: {stale} (run python -m experiments.make_tables)")
        return 1
    print("updated: " + (", ".join(stale) or "nothing to change"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
