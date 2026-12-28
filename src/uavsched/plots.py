"""Figures from saved runs. Colours and markers stay fixed per method in every figure."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes

from .experiments import paired_difference
from .metrics import mean_ci

STYLE: dict[str, tuple[str, str, str]] = {
    "endurance-count": ("Endurance, most users", "#0072B2", "o"),
    "endurance-bits": ("Endurance, most data", "#56B4E9", "s"),
    "srpt-ca": ("SRPT, channel-aware", "#D55E00", "^"),
    "srpt": ("SRPT", "#E69F00", "<"),
    "mr": ("Max rate", "#CC79A7", "v"),
    "pf": ("Proportional fair", "#333333", "D"),
    "rr": ("Round robin", "#999999", "x"),
}
METRICS: dict[str, tuple[str, float]] = {
    "completed_share": ("Downloads finished (%)", 100.0),
    "useful_bits_per_joule": ("Useful data (kbit per joule)", 1e-3),
    "p5_throughput_bps": ("5th-percentile throughput (Mbit/s)", 1e-6),
    "mean_throughput_bps": ("Mean user throughput (Mbit/s)", 1e-6),
    "jain": ("Jain's fairness index", 1.0),
}


def _curve(ax: Axes, df: pd.DataFrame, metric: str) -> None:
    label, scale = METRICS[metric]
    numeric = pd.api.types.is_numeric_dtype(df["value"])
    for method, (name, colour, marker) in STYLE.items():
        part = df[df["method"] == method]
        if part.empty:
            continue
        xs = sorted(part["value"].unique())
        points = [mean_ci(part.loc[part["value"] == x, metric].to_numpy() * scale) for x in xs]
        ax.errorbar(
            xs,
            [m for m, _ in points],
            yerr=[h for _, h in points],
            label=name,
            color=colour,
            marker=marker,
            markersize=5,
            linewidth=1.6,
            linestyle="-" if numeric else "none",
            elinewidth=1.6,
            capsize=2,
        )
    ax.set_ylabel(label)
    ax.set_ylim(bottom=0)
    ax.grid(alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)


def plot_sweep(
    df: pd.DataFrame,
    x_label: str,
    out: Path,
    metrics: tuple[str, ...] = (
        "completed_share",
        "useful_bits_per_joule",
        "p5_throughput_bps",
        "jain",
    ),
) -> None:
    """One panel per metric against the swept setting, with 95% confidence intervals."""
    rows = (len(metrics) + 1) // 2
    fig, axes = plt.subplots(rows, 2, figsize=(10, 3.6 * rows), squeeze=False)
    for ax, metric in zip(axes.flat, metrics, strict=False):
        _curve(ax, df, metric)
        ax.set_xlabel(x_label)
    for ax in axes.flat[len(metrics) :]:
        ax.set_visible(False)
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.92 if rows > 1 else 0.85))
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=160)
    plt.close(fig)


BASELINES = ("pf", "srpt", "srpt-ca", "mr")
ABLATIONS = ("endurance-pf", "endurance-blind")


def paired_table(df: pd.DataFrame) -> pd.DataFrame:
    """Endurance minus each baseline on the same flights, with 95% confidence intervals."""
    parts = []
    for ours in ("endurance-count", "endurance-bits"):
        for baseline in (*BASELINES, *ABLATIONS):
            for metric in METRICS:
                diff = paired_difference(df, metric, ours, baseline)
                parts.append(diff.assign(method=ours, baseline=baseline, metric=metric))
    return pd.concat(parts)[["metric", "method", "baseline", "value", "mean", "ci95", "n"]]


def plot_paired(df: pd.DataFrame, x_label: str, out: Path) -> None:
    """Gain of our scheduler over each baseline. Above zero means ours is better."""
    numeric = pd.api.types.is_numeric_dtype(df["value"])
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    panels = (("completed_share", "endurance-count"), ("useful_bits_per_joule", "endurance-bits"))
    for ax, (metric, ours) in zip(axes, panels, strict=True):
        label, scale = METRICS[metric]
        for baseline in BASELINES:
            name, colour, marker = STYLE[baseline]
            d = paired_difference(df, metric, ours, baseline)
            ax.errorbar(
                d["value"],
                d["mean"] * scale,
                yerr=d["ci95"] * scale,
                label=f"vs {name}",
                color=colour,
                marker=marker,
                markersize=5,
                linewidth=1.6,
                linestyle="-" if numeric else "none",
                elinewidth=1.6,
                capsize=2,
            )
        ax.axhline(0, color="black", linewidth=0.8)
        ax.set_title(f"{STYLE[ours][0]} minus baseline", fontsize=10)
        ax.set_ylabel(f"Difference: {label.replace('(%)', '(percentage points)')}")
        ax.set_xlabel(x_label)
        ax.grid(alpha=0.25)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=160)
    plt.close(fig)
