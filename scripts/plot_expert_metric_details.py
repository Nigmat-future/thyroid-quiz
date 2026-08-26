#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib"]
# ///

# ─── How to run ───
# 1. Install uv (if not installed):
#      curl -LsSf https://astral.sh/uv/install.sh | sh
# 2. Run directly (no venv, no pip install needed):
#      uv run scripts/plot_expert_metric_details.py
# 3. Or make executable and run:
#      chmod +x scripts/plot_expert_metric_details.py && ./scripts/plot_expert_metric_details.py
# ──────────────────
"""Create an individual expert and ThyroPADA metric detail table."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import matplotlib as mpl
import matplotlib.pyplot as plt

ROOT: Final = Path(__file__).resolve().parents[1]
METRICS_PATH: Final = ROOT / ".tmp" / "stack_four_metrics.json"
OUT_STEM: Final = ROOT / "output" / "stack_four_nature" / "fig_expert_metric_details"
EXPERTS: Final = (
    ("Zhao Hua", "赵华"),
    ("Huo Yuanyuan", "霍媛媛"),
    ("Yuan Li", "袁莉"),
    ("Fan Ping", "范萍"),
)


@dataclass(frozen=True, slots=True)
class MetricSpec:
    """Define one metric row and whether its stored value is a count."""

    label: str
    source_key: str
    report_as_rate: bool = False


@dataclass(frozen=True, slots=True)
class MetricRow:
    """One row containing four individual experts and ThyroPADA."""

    label: str
    expert_values: tuple[float, ...]
    thyropada_value: float


METRICS: Final = (
    MetricSpec("AUC", "auc"),
    MetricSpec("Accuracy", "accuracy"),
    MetricSpec("Sensitivity", "sensitivity"),
    MetricSpec("Specificity", "specificity"),
    MetricSpec("PPV", "ppv"),
    MetricSpec("NPV", "npv"),
    MetricSpec("Uncertain rate", "uncertain", True),
)


def metric_value(record: Mapping[str, float], spec: MetricSpec) -> float:
    """Read one metric and convert uncertainty counts to a rate."""
    value = float(record[spec.source_key])
    if spec.report_as_rate:
        return value / float(record["n"])
    return value


def load_metric_details() -> tuple[MetricRow, ...]:
    """Load each individual reader and ThyroPADA without averaging readers."""
    payload = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    records = payload["metrics"]
    return tuple(
        MetricRow(
            label=spec.label,
            expert_values=tuple(
                metric_value(records[f"Ind_{name}"], spec) for _, name in EXPERTS
            ),
            thyropada_value=metric_value(records["AI_bal_gbm45"], spec),
        )
        for spec in METRICS
    )


def configure_style() -> None:
    """Set editable typography and restrained Nature-style table colours."""
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.size": 8,
            "axes.linewidth": 0.65,
        }
    )


def draw_table(axis: plt.Axes, rows: tuple[MetricRow, ...]) -> None:
    """Draw the individual detail table with expert and AI method families."""
    headers = ("Metric", *(label for label, _ in EXPERTS), "ThyroPADA")
    cell_text = [
        [row.label, *(f"{value:.3f}" for value in row.expert_values), f"{row.thyropada_value:.3f}"]
        for row in rows
    ]
    table = axis.table(
        cellText=cell_text,
        colLabels=headers,
        cellLoc="center",
        colLoc="center",
        colWidths=(0.19, 0.16, 0.18, 0.15, 0.15, 0.17),
        bbox=(0.03, 0.27, 0.94, 0.56),
    )
    table.auto_set_font_size(False)
    table.set_fontsize(8.2)
    table.scale(1, 1.55)
    for (row_index, column_index), cell in table.get_celld().items():
        cell.set_edgecolor("#D5DAE0")
        cell.set_linewidth(0.6)
        if row_index == 0:
            cell.set_text_props(weight="bold", color="white")
            cell.set_facecolor("#C44E52" if column_index == 5 else "#4878B7" if column_index else "#59636E")
        elif column_index == 0:
            cell.set_text_props(weight="bold", color="#3E4650")
            cell.set_facecolor("#F4F5F7")
        elif column_index == 5:
            cell.set_text_props(color="#A63E43", weight="bold")
            cell.set_facecolor("#FBF0F0")
        else:
            cell.set_text_props(color="#355E92")
            cell.set_facecolor("#F1F5FA")
    axis.axis("off")


def save_figure(fig: plt.Figure) -> None:
    """Export a vector PDF plus PNG and editable SVG previews."""
    OUT_STEM.parent.mkdir(parents=True, exist_ok=True)
    for suffix in (".png", ".pdf", ".svg"):
        fig.savefig(OUT_STEM.with_suffix(suffix), dpi=600, bbox_inches="tight", facecolor="white")


def main() -> None:
    """Generate the third-page individual metric detail table."""
    configure_style()
    figure, axis = plt.subplots(figsize=(8.5, 4.8))
    draw_table(axis, load_metric_details())
    figure.text(0.05, 0.93, "Individual expert details and ThyroPADA metrics", fontsize=13, weight="bold")
    figure.text(0.05, 0.875, "Each expert is shown separately; no expert averaging is used on this page.", fontsize=8.5, color="#59636E")
    figure.text(0.05, 0.20, "n = 2,000 paired cases. Uncertain rate = uncertain cases / 2,000. Operating metrics use each method's recorded diagnostic threshold and uncertainty policy.", fontsize=7.2, color="#59636E")
    figure.text(0.05, 0.12, "Blue columns: individual expert readers     Red column: ThyroPADA", fontsize=7.2, color="#59636E")
    figure.subplots_adjust(left=0, right=1, top=0.99, bottom=0.01)
    save_figure(figure)
    plt.close(figure)
    print(f"saved: {OUT_STEM}.png/.pdf/.svg")


if __name__ == "__main__":
    main()
