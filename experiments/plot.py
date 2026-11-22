"""Learning-curve plot: macro-F1 and accuracy against labelled clips, mean of seeds with spread."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

# Scheme A (Lab Calm) strategy colours; the line style separates variants within a family.
COLOR = {"uncertainty": "#0F766E", "diversity": "#7C3AED", "random": "#8A949E", "hybrid": "#B45309"}
STYLE = {
    "random": "--",
    "least_confidence": "-",
    "margin": (0, (6, 2)),
    "entropy": ":",
    "kmeans": "-",
    "coreset": (0, (6, 2)),
    "hybrid": "-",
}
LABEL = {
    "random": "Random",
    "least_confidence": "Uncertainty (least confidence)",
    "margin": "Uncertainty (margin)",
    "entropy": "Uncertainty (entropy)",
    "kmeans": "Diversity (k-means)",
    "coreset": "Diversity (core-set)",
    "hybrid": "Hybrid (uncertain, then spread out)",
}
INK, MUTED, GRID = "#16212C", "#52606D", "#E3E8ED"


def plot_curves(
    curves: pd.DataFrame, top: dict, name: str, n_pool: int, strategies, out: Path
) -> plt.Figure:
    """Save the plot to out and return the figure (caller closes it)."""
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), dpi=150)
    for ax, metric, title in [
        (axes[0], "macro_f1", "Macro-F1 (main metric)"),
        (axes[1], "accuracy", "Accuracy"),
    ]:
        for s in strategies:
            g = curves[curves["strategy"] == s].groupby("frac")[metric]
            mean, lo, hi = g.mean(), g.min(), g.max()
            x = mean.index * 100
            fam = curves.loc[curves["strategy"] == s, "family"].iloc[0]
            ax.fill_between(x, lo, hi, color=COLOR[fam], alpha=0.12, linewidth=0)
            ax.plot(x, mean, color=COLOR[fam], linestyle=STYLE[s], linewidth=2, label=LABEL[s])
        ax.axhline(top[metric], color=MUTED, linestyle=(0, (2, 3)), linewidth=1.2)
        ax.annotate(
            f"All labels (100%): {top[metric]:.3f}",
            (100 * curves["frac"].max(), top[metric]),
            xytext=(0, 5),
            textcoords="offset points",
            ha="right",
            fontsize=9,
            color=MUTED,
        )
        ax.axvline(5, color=GRID, linewidth=1, zorder=0)
        ax.set_title(title, loc="left", fontsize=11, color=INK)
        ax.set_xlabel(f"Clips labelled (% of pool of {n_pool:,})", color=MUTED)
        ax.set_ylabel(title.split(" (")[0], color=MUTED)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID)
        ax.tick_params(colors=MUTED, labelsize=9)
        ticks = sorted(curves["frac"].unique())
        ax.set_xticks([100 * t for t in ticks])
        ax.set_xticklabels([f"{100 * t:.0f}%" for t in ticks])
    seeds = curves["seed"].nunique()
    axes[0].legend(frameon=False, fontsize=9, loc="lower right")
    fig.suptitle(
        f"Which clips to label? {name}: mean of {seeds} seeds, band = min to max",
        x=0.01,
        ha="left",
        fontsize=12,
        color=INK,
    )
    fig.tight_layout()
    fig.savefig(out, facecolor="white")
    return fig
