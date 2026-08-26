"""Conclusion-led comparison of ThyroPADA with a four-doctor consultation stack."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from sklearn.metrics import roc_curve

from scripts.integrated.thyrfig_common import AI_COLOR, TEAM_COLOR, save_figure
from scripts.integrated.thyrfig_story_common import (
    GAIN,
    INK,
    MUTED,
    label_panel,
    prepare_panel,
    prepare_story_figure,
    story_footer,
    story_header,
)
from scripts.thyrfig_team_comparison import Summary, TeamData, _load, _operating, _summarize


def render_story_team_comparison(
    score_path: Path, output_base: Path, *, bootstrap_iterations: int = 2_000
) -> tuple[Path, Path, Path]:
    """Render a hierarchy-led, paired comparison of AI and the team answer."""
    data = _load(score_path)
    summary = _summarize(data, bootstrap_iterations)
    figure = prepare_story_figure(plt)
    story_header(
        figure,
        1,
        "Team answer versus AI",
        "Comparable discrimination, but different diagnostic operating points",
        "ThyroPADA raises sensitivity at the fixed threshold; "
        "the consultation stack preserves specificity.",
    )
    figure.text(
        0.69,
        0.755,
        f"ΔAUC  {summary.ai_auc - summary.team_auc:+.3f}",
        color=GAIN,
        fontsize=11,
        fontweight="bold",
    )
    figure.text(
        0.69,
        0.72,
        f"95% paired bootstrap CI {summary.delta_ci[0]:+.3f} to {summary.delta_ci[1]:+.3f}",
        color=MUTED,
        fontsize=5.1,
    )
    grid = figure.add_gridspec(
        2,
        2,
        left=0.08,
        right=0.98,
        bottom=0.16,
        top=0.68,
        wspace=0.38,
        hspace=0.55,
        width_ratios=(1.2, 0.8),
        height_ratios=(1.06, 0.94),
    )
    _draw_roc(figure.add_subplot(grid[:, 0]), data, summary)
    _draw_operating_points(figure.add_subplot(grid[0, 1]), data)
    _draw_discordance(figure.add_subplot(grid[1, 1]), data)
    story_footer(
        figure,
        f"Paired Web-2000 cohort (n = {len(data.truths)}). Expert Stack: majority consensus "
        "of four doctors; AI was not a stack feature.",
    )
    paths = save_figure(figure, output_base)
    plt.close(figure)
    return paths


def _draw_roc(axis: Axes, data: TeamData, summary: Summary) -> None:
    prepare_panel(axis, "Discrimination across all thresholds")
    for scores, color, label, value in (
        (data.team_scores, TEAM_COLOR, "Expert Stack", summary.team_auc),
        (data.ai_scores, AI_COLOR, "ThyroPADA", summary.ai_auc),
    ):
        fpr, tpr, _ = roc_curve(data.truths, scores)
        axis.plot(fpr, tpr, color=color, linewidth=1.65, label=f"{label}  AUC {value:.3f}")
    axis.plot((0, 1), (0, 1), color="#A8B0B4", linewidth=0.7, linestyle="--")
    axis.set(xlim=(0, 1), ylim=(0, 1), xlabel="False-positive rate", ylabel="True-positive rate")
    axis.legend(loc="lower right", fontsize=5.2)
    label_panel(axis, "a")


def _draw_operating_points(axis: Axes, data: TeamData) -> None:
    prepare_panel(axis, "At the fixed 0.5 threshold")
    team = _operating(data.truths, data.team_scores)
    ai = _operating(data.truths, data.ai_scores)
    for position, (_metric, team_value, ai_value) in enumerate(
        (("Sensitivity", team[0], ai[0]), ("Specificity", team[1], ai[1]))
    ):
        axis.hlines(
            position,
            min(team_value, ai_value),
            max(team_value, ai_value),
            color="#B8C0C3",
            linewidth=1.1,
        )
        axis.scatter(team_value, position, color=TEAM_COLOR, s=26, zorder=3)
        axis.scatter(ai_value, position, color=AI_COLOR, s=26, zorder=3)
        axis.text(
            team_value,
            position - 0.16,
            f"{team_value:.1%}",
            ha="center",
            color=TEAM_COLOR,
            fontsize=4.9,
        )
        axis.text(
            ai_value, position + 0.13, f"{ai_value:.1%}", ha="center", color=AI_COLOR, fontsize=4.9
        )
    axis.set(
        xlim=(0.65, 1.01),
        ylim=(-0.55, 1.55),
        yticks=(0, 1),
        yticklabels=("Sensitivity", "Specificity"),
        xlabel="Performance",
    )
    axis.text(
        0.02,
        0.05,
        "● Expert Stack     ● ThyroPADA",
        transform=axis.transAxes,
        color=INK,
        fontsize=4.5,
    )
    label_panel(axis, "b")


def _draw_discordance(axis: Axes, data: TeamData) -> None:
    prepare_panel(axis, "Discordant errors are the opportunity")
    team_ok = (data.team_scores >= 0.5) == data.truths
    ai_ok = (data.ai_scores >= 0.5) == data.truths
    categories = (
        ("Both correct", "#85939B", team_ok & ai_ok),
        ("AI only", AI_COLOR, ~team_ok & ai_ok),
        ("Team only", TEAM_COLOR, team_ok & ~ai_ok),
        ("Both wrong", "#DDE1DF", ~team_ok & ~ai_ok),
    )
    left = 0.0
    for label, color, mask in categories:
        value = 100 * np.mean(mask)
        axis.barh(0, value, left=left, color=color, height=0.42)
        if value > 10:
            axis.text(
                left + value / 2,
                0,
                f"{label}\n{value:.1f}%",
                ha="center",
                va="center",
                color="white" if color != "#DDE1DF" else INK,
                fontsize=4.7,
            )
        elif label == "AI only":
            axis.text(
                left + value / 2,
                0.38,
                f"AI only\n{value:.1f}%",
                ha="center",
                va="bottom",
                color=AI_COLOR,
                fontsize=4.4,
            )
        left += value
    axis.set(xlim=(0, 100), ylim=(-0.7, 0.7), yticks=(), xlabel="Paired cases (%)")
    label_panel(axis, "c")
