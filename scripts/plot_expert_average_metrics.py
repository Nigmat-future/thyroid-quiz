#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy"]
# ///

# ─── How to run ───
# 1. Install uv (if not installed):
#      curl -LsSf https://astral.sh/uv/install.sh | sh
# 2. Run directly (no venv, no pip install needed):
#      uv run scripts/plot_expert_average_metrics.py
# 3. Or make executable and run:
#      chmod +x scripts/plot_expert_average_metrics.py && ./scripts/plot_expert_average_metrics.py
# ──────────────────
"""Compare ThyroPADA and the four-reader majority-consensus team answer."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

ROOT: Final = Path(__file__).resolve().parents[1]
METRICS_PATH: Final = ROOT / ".tmp" / "stack_four_metrics.json"
OUT_STEM: Final = ROOT / "output" / "stack_four_nature" / "fig_expert_average_vs_thyropada_metrics"


@dataclass(frozen=True, slots=True)
class MetricSpec:
    """Define one displayed metric and the direction considered favourable."""

    label: str
    source_key: str
    higher_is_better: bool
    report_as_rate: bool = False


METRICS: Final = (
    MetricSpec("AUC", "auc", True),
    MetricSpec("Accuracy", "accuracy", True),
    MetricSpec("Sensitivity", "sensitivity", True),
    MetricSpec("Specificity", "specificity", True),
    MetricSpec("PPV", "ppv", True),
    MetricSpec("NPV", "npv", True),
    MetricSpec("Uncertain rate", "uncertain", False, True),
)


@dataclass(frozen=True, slots=True)
class ComparisonMetrics:
    """Values for ThyroPADA and the four-reader majority-consensus team answer."""

    expert: Mapping[str, float]
    thyropada: Mapping[str, float]


def configure_style() -> None:
    """Set compact, editable typography for a journal-ready figure."""
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.size": 7,
            "axes.labelsize": 7,
            "axes.titlesize": 8,
            "xtick.labelsize": 6.2,
            "ytick.labelsize": 7,
            "axes.linewidth": 0.65,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )


def load_comparison_metrics() -> ComparisonMetrics:
    """Load ThyroPADA vs majority-consensus team metrics (MajVote5); never SoftMean."""
    payload = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    records = payload["metrics"]
    team_key = "MajVote5" if "MajVote5" in records else "BinMaj"
    expert_values = {spec.label: metric_value(records[team_key], spec) for spec in METRICS}
    ai_values = {spec.label: metric_value(records["AI_bal_gbm45"], spec) for spec in METRICS}
    return ComparisonMetrics(
        expert=MappingProxyType(expert_values),
        thyropada=MappingProxyType(ai_values),
    )


def metric_value(record: Mapping[str, float], spec: MetricSpec) -> float:
    """Return a stored metric, converting uncertainty counts into a comparable rate."""
    raw_value = float(record[spec.source_key])
    if spec.report_as_rate:
        return raw_value / float(record["n"])
    return raw_value


def draw_profile(ax: plt.Axes, comparison: ComparisonMetrics) -> None:
    """Draw a paired dot profile across AUC and all recorded operating metrics."""
    expert_color = "#4878B7"
    ai_color = "#C44E52"
    connector_color = "#BBC3CC"
    positions = np.arange(len(METRICS))[::-1]
    ax.axhspan(positions[0] - 0.47, positions[0] + 0.47, color="#F5F0F0", zorder=0)
    for position, spec in zip(positions, METRICS, strict=True):
        expert_value = comparison.expert[spec.label]
        ai_value = comparison.thyropada[spec.label]
        delta = ai_value - expert_value
        ax.plot((expert_value, ai_value), (position, position), color=connector_color, linewidth=1.25, zorder=1)
        ax.scatter(expert_value, position, s=42, color=expert_color, edgecolor="white", linewidth=0.65, zorder=3)
        ax.scatter(ai_value, position, s=42, color=ai_color, edgecolor="white", linewidth=0.65, zorder=3)
        label = f"{spec.label} {'↑' if spec.higher_is_better else '↓'}"
        ax.text(-0.025, position, label, transform=ax.get_yaxis_transform(), ha="right", va="center")
        ax.text(1.015, position, f"Δ {delta:+.3f}", transform=ax.get_yaxis_transform(), ha="left", va="center", color="#3E4650", fontsize=6.4)
        ax.text(expert_value, position + 0.18, f"{expert_value:.3f}", ha="center", va="bottom", color=expert_color, fontsize=5.8)
        ax.text(ai_value, position - 0.18, f"{ai_value:.3f}", ha="center", va="top", color=ai_color, fontsize=5.8)
    ax.set(
        xlim=(-0.01, 1.0),
        ylim=(-0.65, len(METRICS) - 0.35),
        xlabel="Metric value",
        yticks=(),
    )
    ax.set_xticks((0.0, 0.2, 0.4, 0.6, 0.8, 1.0))
    ax.grid(axis="x", color="#E4E7EB", linewidth=0.6, zorder=0)
    ax.set_title("a  AUC and operating characteristics", loc="left", fontweight="bold")


def draw_legend(ax: plt.Axes) -> None:
    """Add a direct, compact method key above the comparison profile."""
    ax.scatter([], [], s=42, color="#4878B7", label="Majority consensus (4 experts)")
    ax.scatter([], [], s=42, color="#C44E52", label="ThyroPADA")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.18), ncol=2, frameon=False, fontsize=6.5)


def save_figure(fig: plt.Figure) -> None:
    """Export PNG, PDF, and editable SVG versions of the supplementary figure."""
    OUT_STEM.parent.mkdir(parents=True, exist_ok=True)
    for suffix in (".png", ".pdf", ".svg"):
        fig.savefig(OUT_STEM.with_suffix(suffix), dpi=600, bbox_inches="tight", facecolor="white")


def main() -> None:
    """Generate the all-metric comparison following the primary AUC figure."""
    configure_style()
    comparison = load_comparison_metrics()
    fig, axis = plt.subplots(figsize=(7.2, 4.35))
    draw_profile(axis, comparison)
    draw_legend(axis)
    fig.suptitle(
        "ThyroPADA versus four-reader majority consensus: performance profile",
        x=0.03,
        ha="left",
        y=0.99,
        fontsize=9,
        fontweight="bold",
    )
    fig.text(
        0.03,
        0.015,
        "Expert result = majority consensus of four readers (3:1 follows the three; 2:2 uses binary "
        "malignancy majority, else uncertain 0.5). Never SoftMean. Δ = ThyroPADA − expert team. "
        "↑ higher is favourable; ↓ lower is favourable.",
        fontsize=5.6,
        color="#59636E",
    )
    fig.subplots_adjust(left=0.18, right=0.84, top=0.80, bottom=0.16)
    save_figure(fig)
    plt.close(fig)
    print(f"saved: {OUT_STEM}.png/.pdf/.svg")


if __name__ == "__main__":
    main()
