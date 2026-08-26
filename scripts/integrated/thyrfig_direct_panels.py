"""Panel drawing helpers for the conventional direct-comparison figure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

from matplotlib.axes import Axes

from scripts.thyropada_figure_metrics import (
    MODEL_LABELS,
    DirectMetric,
    paired_auc_difference,
)

COLORS: Final[Mapping[str, str]] = {
    "ThyroPADA": "#0072B2",
    "SoftMean": "#D55E00",
    "赵华": "#009E73",
    "霍媛媛": "#CC79A7",
    "袁莉": "#E69F00",
    "范萍": "#5C5C5C",
}
DISPLAY_LABELS: Final[Mapping[str, str]] = {
    "ThyroPADA": "ThyroPADA",
    "SoftMean": "Expert mean",
    "赵华": "Zhao H.",
    "霍媛媛": "Huo Y.",
    "袁莉": "Yuan L.",
    "范萍": "Fan P.",
}


def draw_roc(
    axis: Axes,
    truths: Sequence[int],
    score_sets: Mapping[str, Sequence[float]],
    metrics: Mapping[str, DirectMetric],
) -> None:
    """Draw ROC curves for the paired AI and conventional expert summaries."""
    axis.plot((0, 1), (0, 1), color="#A6A6A6", linewidth=0.7, linestyle="--")
    for label in MODEL_LABELS:
        fpr, tpr = roc_points(truths, score_sets[label])
        axis.plot(
            fpr,
            tpr,
            color=COLORS[label],
            linewidth=1.1,
            label=f"{DISPLAY_LABELS[label]} ({metrics[label].auc:.3f})",
        )
    axis.set(xlim=(0, 1), ylim=(0, 1), xlabel="False-positive rate", ylabel="True-positive rate")
    axis.legend(loc="lower right", fontsize=5.2, handlelength=1.5)
    panel_label(axis, "a")


def draw_auc(axis: Axes, metrics: Mapping[str, DirectMetric]) -> None:
    """Draw AUC point estimates and stratified bootstrap confidence intervals."""
    positions = tuple(range(len(MODEL_LABELS)))
    values = tuple(metrics[label].auc for label in MODEL_LABELS)
    lower = tuple(metrics[label].auc - metrics[label].auc_ci_low for label in MODEL_LABELS)
    upper = tuple(metrics[label].auc_ci_high - metrics[label].auc for label in MODEL_LABELS)
    for position, label, value, lo, hi in zip(
        positions, MODEL_LABELS, values, lower, upper, strict=True
    ):
        axis.errorbar(position, value, yerr=((lo,), (hi,)), color=COLORS[label], fmt="o", capsize=2)
    axis.set(
        xticks=positions,
        xticklabels=tuple(DISPLAY_LABELS[label] for label in MODEL_LABELS),
        ylabel="AUC (95% stratified bootstrap CI)",
        ylim=(0.5, 1.02),
    )
    axis.tick_params(axis="x", rotation=30)
    panel_label(axis, "b")


def draw_auc_differences(
    axis: Axes,
    truths: Sequence[int],
    score_sets: Mapping[str, Sequence[float]],
    bootstrap_iterations: int,
) -> None:
    """Draw paired AUC differences between ThyroPADA and each comparator."""
    comparators = MODEL_LABELS[1:]
    values = []
    lowers = []
    uppers = []
    for index, label in enumerate(comparators):
        difference = paired_auc_difference(
            truths,
            score_sets["ThyroPADA"],
            score_sets[label],
            bootstrap_iterations=bootstrap_iterations,
            seed=20260717 + index,
        )
        values.append(difference.delta_auc)
        lowers.append(difference.delta_auc - difference.ci_low)
        uppers.append(difference.ci_high - difference.delta_auc)
    positions = tuple(range(len(comparators)))
    axis.axvline(0, color="#777777", linewidth=0.7, linestyle="--")
    axis.errorbar(
        values, positions, xerr=(lowers, uppers), fmt="o", color=COLORS["ThyroPADA"], capsize=2
    )
    axis.set(
        yticks=positions,
        yticklabels=tuple(DISPLAY_LABELS[label] for label in comparators),
        xlabel="ΔAUC (ThyroPADA − comparator)",
        ylim=(len(comparators) - 0.5, -0.5),
    )
    panel_label(axis, "c")


def draw_operating_points(axis: Axes, metrics: Mapping[str, DirectMetric]) -> None:
    """Draw threshold performance, keeping reader abstentions explicit in the label."""
    for label in MODEL_LABELS:
        point = metrics[label].operating_point
        axis.scatter(
            point.specificity,
            point.sensitivity,
            color=COLORS[label],
            s=19,
            zorder=3,
            label=DISPLAY_LABELS[label],
        )
    axis.set(
        xlim=(0.45, 1.02),
        ylim=(0.45, 1.02),
        xlabel="Specificity at 0.5\n(reader abstentions excluded)",
        ylabel="Sensitivity at 0.5\n(reader abstentions excluded)",
    )
    axis.legend(loc="lower left", fontsize=5.0, handletextpad=0.35, ncols=2)
    panel_label(axis, "d")


def roc_points(
    truths: Sequence[int], scores: Sequence[float]
) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Return stepped ROC coordinates for a score sequence."""
    positives = sum(truths)
    negatives = len(truths) - positives
    ordered = sorted(zip(scores, truths, strict=True), key=lambda item: item[0], reverse=True)
    true_positive = 0
    false_positive = 0
    fpr = [0.0]
    tpr = [0.0]
    for _, truth in ordered:
        if truth == 1:
            true_positive += 1
        else:
            false_positive += 1
        fpr.append(false_positive / negatives)
        tpr.append(true_positive / positives)
    return tuple(fpr), tuple(tpr)


def panel_label(axis: Axes, label: str) -> None:
    """Add a bold lowercase Nature-style panel identifier."""
    axis.text(-0.15, 1.04, label, transform=axis.transAxes, fontsize=8, fontweight="bold")
