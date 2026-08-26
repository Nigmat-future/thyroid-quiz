"""Difficulty, abstention and paired-ROC panels for the Expert Team."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes

from scripts.nature_strength.common import (
    AI,
    INK,
    MUTED,
    TEAM,
    add_header,
    add_panel_label,
    apply_style,
    label_bars,
    save_figure,
)
from scripts.nature_strength.models import ExpertTeamFigureData, RocComparison


def render_figure2_hard_uncertainty(
    data: ExpertTeamFigureData,
    out_dir: Path,
) -> tuple[Path, Path, Path, Path]:
    """Render team-level evidence for where the two methods differ."""
    apply_style()
    fig = plt.figure(figsize=(7.205, 5.15))
    add_header(
        fig,
        "ThyroPADA discriminates slightly better than the Expert Team",
        (
            "Paired ROC on four-reader consensus; the advantage is larger on hard "
            "and uncertain Expert Team decisions."
        ),
    )
    grid = fig.add_gridspec(1, 3, left=0.07, right=0.98, bottom=0.14, top=0.835, wspace=0.38)
    difficulty_axis = fig.add_subplot(grid[0, 0])
    _difficulty_panel(difficulty_axis, data)
    _abstention_panel(fig.add_subplot(grid[0, 1]), data)
    _roc_panel(fig.add_subplot(grid[0, 2]), data.roc)
    handles, labels = difficulty_axis.get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper right",
        bbox_to_anchor=(0.98, 0.948),
        fontsize=5.3,
        ncol=2,
        handletextpad=0.35,
        columnspacing=0.8,
        frameon=False,
    )
    fig.text(
        0.02,
        0.03,
        (
            "Difficulty = terciles of the mean four-reader distance from score 0.5. "
            "Expert Team abstentions are scored as not correct in strict accuracy. "
            "ΔAUC = ThyroPADA − Expert Team; P from DeLong's test of paired ROCs."
        ),
        fontsize=5.4,
        color=MUTED,
    )
    return save_figure(fig, out_dir / "figure2_hard_uncertain_rescue")


def _difficulty_panel(
    axis: Axes, data: ExpertTeamFigureData, *, letter: str = "a", scale: float = 1.0
) -> None:
    """Plot paired correctness discordance for easy, medium and hard cases."""
    add_panel_label(axis, letter, scale=scale)
    comparisons = data.difficulty
    labels = tuple(item.label for item in comparisons)
    team_accuracy = tuple(item.team_accuracy_pct for item in comparisons)
    ai_accuracy = tuple(item.ai_accuracy_pct for item in comparisons)
    x = np.arange(len(labels))
    width = 0.34
    axis.bar(x - width / 2, team_accuracy, width, color=TEAM, label="Expert Team")
    axis.bar(x + width / 2, ai_accuracy, width, color=AI, label="ThyroPADA")
    label_bars(axis, team_accuracy, x - width / 2, scale=scale)
    label_bars(axis, ai_accuracy, x + width / 2, scale=scale)
    axis.set_xticks(x)
    axis.set_xticklabels(labels)
    axis.set_ylim(0, 108)
    axis.set_ylabel("Strict accuracy (%)")
    axis.set_title("Accuracy by difficulty", loc="left", color=MUTED)


def _abstention_panel(
    axis: Axes, data: ExpertTeamFigureData, *, letter: str = "b", scale: float = 1.0
) -> None:
    """Show ThyroPADA performance on the team's explicitly uncertain calls."""
    add_panel_label(axis, letter, scale=scale)
    if data.abstained_n == 0:
        axis.text(
            0.5,
            0.54,
            "No Expert Team\nabstentions",
            transform=axis.transAxes,
            ha="center",
            va="center",
            fontsize=9 * scale,
            fontweight="bold",
            color=MUTED,
        )
        axis.set_title("When Expert Team abstains (n = 0)", loc="left", color=MUTED)
        axis.set_axis_off()
        return
    ai_correct = data.ai_correct_when_team_abstains
    ai_incorrect = data.abstained_n - ai_correct
    axis.pie(
        (ai_correct, ai_incorrect),
        colors=(AI, "#D0D4DA"),
        startangle=90,
        wedgeprops={"width": 0.42, "edgecolor": "white", "linewidth": 0.8},
    )
    axis.text(
        0,
        0.08,
        f"{100 * ai_correct / data.abstained_n:.0f}%",
        ha="center",
        va="center",
        fontsize=15 * scale,
        fontweight="bold",
        color=AI,
    )
    axis.text(
        0,
        -0.20,
        "ThyroPADA\ncorrect",
        ha="center",
        va="center",
        fontsize=6.4 * scale,
        color=MUTED,
    )
    axis.set_title(f"When Expert Team abstains (n = {data.abstained_n})", loc="left", color=MUTED)
    malignant_correct_pct = (
        100 * data.ai_correct_when_team_abstains_malignant / data.abstained_malignant_n
        if data.abstained_malignant_n
        else 0
    )
    malignant_note = (
        "No abstained malignancies"
        if data.abstained_malignant_n == 0
        else (
            "Among abstained malignancies "
            f"(n = {data.abstained_malignant_n}):\nThyroPADA correct in "
            f"{data.ai_correct_when_team_abstains_malignant} "
            f"({malignant_correct_pct:.0f}%)"
        )
    )
    axis.text(
        0.5,
        -0.16,
        malignant_note,
        transform=axis.transAxes,
        ha="center",
        va="top",
        fontsize=6.0 * scale,
        color=INK,
    )


def _roc_panel(
    axis: Axes,
    roc: RocComparison,
    *,
    letter: str = "c",
    scale: float = 1.0,
    compact: bool = False,
) -> None:
    """Show paired ROC curves so discrimination, not threshold accuracy, leads."""
    add_panel_label(axis, letter, scale=scale)
    axis.plot((0, 1), (0, 1), color="#B0B0B0", linewidth=0.7, linestyle="--")
    axis.plot(
        roc.team_fpr,
        roc.team_tpr,
        color=TEAM,
        linewidth=1.55 * scale,
        label=f"Expert Team  {roc.team_auc:.3f}",
    )
    axis.plot(
        roc.ai_fpr,
        roc.ai_tpr,
        color=AI,
        linewidth=1.55 * scale,
        label=f"ThyroPADA  {roc.ai_auc:.3f}",
    )
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1)
    axis.set_xlabel("False-positive rate")
    axis.set_ylabel("True-positive rate")
    axis.set_title("Paired ROC", loc="left", color=MUTED)
    legend_size = (5.6 if compact else 6.2) * scale
    axis.legend(loc="lower right", fontsize=legend_size, handlelength=1.2, borderpad=0.25)
    p_text = "P < 0.001" if roc.delong_p < 0.001 else f"P = {roc.delong_p:.3g}"
    note_size = (5.8 if compact else 6.4) * scale
    axis.text(
        0.04,
        0.96,
        f"ΔAUC = {roc.delta_auc:+.3f}\nDeLong {p_text}",
        transform=axis.transAxes,
        ha="left",
        va="top",
        fontsize=note_size,
        color=INK,
        linespacing=1.25,
    )
