"""Nature-style comparison of ThyroPADA with one stacked four-doctor team answer."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from sklearn.metrics import roc_auc_score, roc_curve

from scripts.integrated.thyrfig_common import (
    AI_COLOR,
    TEAM_COLOR,
    apply_style,
    panel_label,
    save_figure,
)


@dataclass(frozen=True, slots=True)
class TeamData:
    """Paired truth, AI, and cross-fitted consultation scores."""

    truths: np.ndarray
    ai_scores: np.ndarray
    team_scores: np.ndarray


@dataclass(frozen=True, slots=True)
class Summary:
    """Discrimination and paired-bootstrap summaries for the team comparison."""

    team_auc: float
    ai_auc: float
    team_ci: tuple[float, float]
    ai_ci: tuple[float, float]
    delta_ci: tuple[float, float]


def render_team_comparison(
    score_path: Path, output_base: Path, *, bootstrap_iterations: int = 2_000
) -> tuple[Path, Path, Path]:
    """Render the sole stacked expert-team answer against ThyroPADA."""
    data = _load(score_path)
    summary = _summarize(data, bootstrap_iterations)
    apply_style(plt)
    figure, axes = plt.subplots(2, 2, figsize=(7.205, 4.85))
    figure.subplots_adjust(left=0.09, right=0.99, bottom=0.15, top=0.95, wspace=0.3, hspace=0.45)
    _draw_roc(axes[0, 0], data, summary)
    _draw_auc(axes[0, 1], summary)
    _draw_operating_points(axes[1, 0], data)
    _draw_quadrants(axes[1, 1], data)
    figure.text(
        0.01,
        0.025,
        f"Paired Web-2000 cohort: n = {len(data.truths)}. Expert Stack = majority consensus "
        "of four doctors; ThyroPADA is not a stack feature.",
        fontsize=5.3,
    )
    paths = save_figure(figure, output_base)
    plt.close(figure)
    return paths


def _load(path: Path) -> TeamData:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = tuple(csv.DictReader(handle))
    return TeamData(
        np.asarray([int(row["truth"]) for row in rows]),
        np.asarray([float(row["ai_bal_p1"]) for row in rows]),
        np.asarray([float(row["expert_stack_oof"]) for row in rows]),
    )


def _summarize(data: TeamData, iterations: int) -> Summary:
    rng = np.random.default_rng(20_260_716)
    positives = np.flatnonzero(data.truths == 1)
    negatives = np.flatnonzero(data.truths == 0)
    samples = np.empty((iterations, 3))
    for index in range(iterations):
        selected = np.concatenate(
            (rng.choice(positives, len(positives)), rng.choice(negatives, len(negatives)))
        )
        team_auc = roc_auc_score(data.truths[selected], data.team_scores[selected])
        ai_auc = roc_auc_score(data.truths[selected], data.ai_scores[selected])
        samples[index] = (team_auc, ai_auc, ai_auc - team_auc)
    quantiles = np.quantile(samples, (0.025, 0.975), axis=0)
    return Summary(
        float(roc_auc_score(data.truths, data.team_scores)),
        float(roc_auc_score(data.truths, data.ai_scores)),
        tuple(float(value) for value in quantiles[:, 0]),
        tuple(float(value) for value in quantiles[:, 1]),
        tuple(float(value) for value in quantiles[:, 2]),
    )


def _draw_roc(axis: Axes, data: TeamData, summary: Summary) -> None:
    for scores, color, label, value in (
        (data.team_scores, TEAM_COLOR, "Expert Stack", summary.team_auc),
        (data.ai_scores, AI_COLOR, "ThyroPADA", summary.ai_auc),
    ):
        fpr, tpr, _ = roc_curve(data.truths, scores)
        axis.plot(fpr, tpr, color=color, linewidth=1.4, label=f"{label} ({value:.3f})")
    axis.plot((0, 1), (0, 1), color="#A6A6A6", linewidth=0.7, linestyle="--")
    axis.set(xlim=(0, 1), ylim=(0, 1), xlabel="False-positive rate", ylabel="True-positive rate")
    axis.legend(loc="lower right", fontsize=5.5)
    panel_label(axis, "a")


def _draw_auc(axis: Axes, summary: Summary) -> None:
    labels = ("Expert Stack", "ThyroPADA")
    values = (summary.team_auc, summary.ai_auc)
    intervals = (summary.team_ci, summary.ai_ci)
    for position, value, interval, color in zip(
        range(2), values, intervals, (TEAM_COLOR, AI_COLOR), strict=True
    ):
        axis.errorbar(
            position,
            value,
            yerr=((value - interval[0],), (interval[1] - value,)),
            color=color,
            fmt="o",
            capsize=2,
        )
        axis.text(position, value + 0.006, f"{value:.3f}", ha="center", fontsize=5.3)
    axis.set(
        ylim=(0.75, 1.02),
        xticks=range(2),
        xticklabels=labels,
        ylabel="AUC (95% bootstrap CI)",
    )
    axis.tick_params(axis="x", rotation=15)
    axis.text(
        0.03,
        0.05,
        f"AI − team ΔAUC CI: {summary.delta_ci[0]:+.3f} to {summary.delta_ci[1]:+.3f}",
        transform=axis.transAxes,
        fontsize=5.1,
    )
    panel_label(axis, "b")


def _draw_operating_points(axis: Axes, data: TeamData) -> None:
    for scores, color, label in (
        (data.team_scores, TEAM_COLOR, "Expert Stack"),
        (data.ai_scores, AI_COLOR, "ThyroPADA"),
    ):
        sensitivity, specificity = _operating(data.truths, scores)
        axis.scatter(specificity, sensitivity, color=color, s=28, label=label)
    axis.set(
        xlim=(0.65, 1.02),
        ylim=(0.65, 1.02),
        xlabel="Specificity at 0.5",
        ylabel="Sensitivity at 0.5",
    )
    axis.legend(loc="lower left", fontsize=5.3)
    panel_label(axis, "c")


def _draw_quadrants(axis: Axes, data: TeamData) -> None:
    team_ok = (data.team_scores >= 0.5) == data.truths
    ai_ok = (data.ai_scores >= 0.5) == data.truths
    categories = (
        ("Both correct", "#8C8C8C", team_ok & ai_ok),
        ("AI only", AI_COLOR, ~team_ok & ai_ok),
        ("Team only", TEAM_COLOR, team_ok & ~ai_ok),
        ("Both wrong", "#E5E5E5", ~team_ok & ~ai_ok),
    )
    bottom = 0.0
    for label, color, mask in categories:
        value = 100 * np.mean(mask)
        axis.bar(0, value, bottom=bottom, color=color, width=0.55, label=label)
        bottom += value
    axis.set(
        xlim=(-0.7, 1.25),
        ylim=(0, 100),
        xticks=(0,),
        xticklabels=("Paired cases",),
        ylabel="Cases (%)",
    )
    axis.legend(loc="center left", bbox_to_anchor=(0.57, 0.5), fontsize=5.1)
    panel_label(axis, "d")


def _operating(truths: np.ndarray, scores: np.ndarray) -> tuple[float, float]:
    predictions = scores >= 0.5
    sensitivity = np.mean(predictions[truths == 1])
    specificity = np.mean(~predictions[truths == 0])
    return float(sensitivity), float(specificity)
