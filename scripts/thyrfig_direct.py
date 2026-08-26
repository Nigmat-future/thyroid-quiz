"""Nature-style direct comparison of ThyroPADA and four expert readers."""

# ruff: noqa: I001  # Agg must be selected before importing pyplot.

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from scripts.thyropada_figure_metrics import (
    CohortRecord,
    DirectMetric,
    direct_comparison,
)
from scripts.integrated.thyrfig_direct_panels import (
    draw_auc,
    draw_auc_differences,
    draw_operating_points,
    draw_roc,
)


@dataclass(frozen=True, slots=True)
class DirectFigureResult:
    """Paths and paired statistics produced for the direct-comparison page."""

    metrics: Mapping[str, DirectMetric]
    pdf_path: Path
    png_path: Path
    svg_path: Path


def render_direct_comparison(
    records: Sequence[CohortRecord], output_base: Path, *, bootstrap_iterations: int
) -> DirectFigureResult:
    """Render one double-column figure using a pre-specified 0.5 operating threshold."""
    _apply_style()
    metrics = direct_comparison(records, bootstrap_iterations=bootstrap_iterations, seed=20260716)
    score_sets = _score_sets(records)
    truths = tuple(record.truth for record in records)
    figure, axes = plt.subplots(2, 2, figsize=(7.205, 4.724))
    figure.subplots_adjust(left=0.09, right=0.99, bottom=0.16, top=0.95, wspace=0.2, hspace=0.38)
    draw_roc(axes[0, 0], truths, score_sets, metrics)
    draw_auc(axes[0, 1], metrics)
    draw_auc_differences(axes[1, 0], truths, score_sets, bootstrap_iterations)
    draw_operating_points(axes[1, 1], metrics)
    _add_footer(figure, len(records), sum(truths))
    paths = _save_figure(figure, output_base)
    plt.close(figure)
    return DirectFigureResult(metrics, paths["pdf"], paths["png"], paths["svg"])


def _apply_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "font.size": 6.2,
            "pdf.fonttype": 42,
            "svg.fonttype": "none",
            "axes.linewidth": 0.7,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "xtick.major.width": 0.7,
            "ytick.major.width": 0.7,
        }
    )


def _score_sets(records: Sequence[CohortRecord]) -> Mapping[str, tuple[float, ...]]:
    return {
        "ThyroPADA": tuple(record.ai_score for record in records),
        "SoftMean": tuple(record.soft_mean for record in records),
        "赵华": tuple(record.zhao_hua for record in records),
        "霍媛媛": tuple(record.huo_yuan_yuan for record in records),
        "袁莉": tuple(record.yuan_li for record in records),
        "范萍": tuple(record.fan_ping for record in records),
    }


def _add_footer(figure: plt.Figure, total: int, positives: int) -> None:
    figure.text(
        0.01,
        0.025,
        (
            f"Paired Web-2000 cohort: n = {total} ({positives} malignant). "
            "AUC CIs: stratified case bootstrap; reader scores = 0.5 are abstentions "
            "in operating rates."
        ),
        ha="left",
        va="bottom",
        fontsize=5.3,
    )


def _save_figure(figure: plt.Figure, output_base: Path) -> Mapping[str, Path]:
    base = output_base.with_suffix("")
    base.parent.mkdir(parents=True, exist_ok=True)
    paths = {name: base.with_suffix(f".{name}") for name in ("pdf", "png", "svg")}
    figure.savefig(paths["pdf"], bbox_inches="tight")
    figure.savefig(paths["svg"], bbox_inches="tight")
    figure.savefig(paths["png"], dpi=600, bbox_inches="tight")
    return paths
