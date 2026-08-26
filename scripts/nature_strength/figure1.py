"""Performance and malignancy-rescue panels for Expert Team versus ThyroPADA."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes

from scripts.nature_strength.common import (
    AI,
    LIGHT,
    MUTED,
    TEAM,
    add_header,
    add_panel_label,
    apply_style,
    save_figure,
)
from scripts.nature_strength.models import ExpertTeamFigureData


def render_figure1_performance(
    data: ExpertTeamFigureData,
    out_dir: Path,
) -> tuple[Path, Path, Path, Path]:
    """Render the requested all-metric Expert Team versus ThyroPADA comparison."""
    apply_style()
    fig = plt.figure(figsize=(7.205, 5.25))
    add_header(
        fig,
        "Expert Team and ThyroPADA provide complementary diagnostic profiles",
        (
            "Expert Team prioritizes specificity and PPV; ThyroPADA provides higher "
            "sensitivity, NPV and AUC."
        ),
    )
    grid = fig.add_gridspec(
        2,
        2,
        left=0.09,
        right=0.98,
        bottom=0.12,
        top=0.835,
        hspace=0.48,
        wspace=0.36,
        height_ratios=(1.05, 0.95),
    )
    metric_axis = fig.add_subplot(grid[0, 0])
    _metric_bar_chart(metric_axis, data)
    _operating_tradeoff(fig.add_subplot(grid[0, 1]), data)
    _malignancy_rescue(fig.add_subplot(grid[1, :]), data)
    handles, labels = metric_axis.get_legend_handles_labels()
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
        0.026,
        (
            "Web-2000 paired cohort (n = 2,000; malignant = 472). Expert Team is "
            "four-reader consensus; score = 0.5 is abstention. Accuracy is "
            "strict; Sensitivity, Specificity, PPV and NPV exclude abstentions."
        ),
        fontsize=5.3,
        color=MUTED,
    )
    return save_figure(fig, out_dir / "figure1_sensitivity_malignant_rescue")


def _metric_bar_chart(
    axis: Axes,
    data: ExpertTeamFigureData,
    *,
    letter: str = "a",
    scale: float = 1.0,
    compact: bool = False,
) -> None:
    """Show AUC first, then Accuracy and operating-point metrics."""
    add_panel_label(axis, letter, scale=scale)
    metric_labels = (data.metric_labels[1], data.metric_labels[0], *data.metric_labels[2:])
    team_metrics = data.metrics["Expert Team"].percent_values()
    ai_metrics = data.metrics["ThyroPADA"].percent_values()
    team_values = (team_metrics[1], team_metrics[0], *team_metrics[2:])
    ai_values = (ai_metrics[1], ai_metrics[0], *ai_metrics[2:])
    x = np.arange(len(metric_labels))
    width = 0.34
    axis.bar(x - width / 2, team_values, width, color=TEAM, label="Expert Team")
    axis.bar(x + width / 2, ai_values, width, color=AI, label="ThyroPADA")
    label_size = (5.8 if compact else 6.6) * scale
    for position, team_value, ai_value in zip(x, team_values, ai_values, strict=True):
        axis.text(
            position - width / 2,
            team_value + 1.2,
            f"{team_value:.1f}",
            ha="center",
            fontsize=label_size,
            color=TEAM,
        )
        axis.text(
            position + width / 2,
            ai_value + 1.2,
            f"{ai_value:.1f}",
            ha="center",
            fontsize=label_size,
            color=AI,
        )
    axis.set_xticks(x)
    axis.set_xticklabels(
        metric_labels,
        fontsize=(5.8 if compact else 6.4) * scale,
        rotation=20 if compact else 0,
        ha="right" if compact else "center",
    )
    axis.set_ylim(0, 112 if compact else 108)
    axis.set_ylabel("Performance (%)")
    axis.set_title("Performance at the pre-specified operating point", loc="left", color=MUTED)
    if compact:
        axis.tick_params(axis="x", pad=2)
        axis.margins(x=0.04)


def _operating_tradeoff(axis: Axes, data: ExpertTeamFigureData) -> None:
    """Visualize the sensitivity-specificity trade-off for the two methods only."""
    add_panel_label(axis, "b")
    team = data.metrics["Expert Team"]
    ai = data.metrics["ThyroPADA"]
    points = (("Expert Team", team, TEAM), ("ThyroPADA", ai, AI))
    for label, metrics, color in points:
        specificity = 100 * metrics.specificity
        sensitivity = 100 * metrics.sensitivity
        axis.scatter(
            specificity,
            sensitivity,
            s=72,
            color=color,
            edgecolor="white",
            linewidth=0.6,
            zorder=3,
        )
        axis.annotate(
            label,
            xy=(specificity, sensitivity),
            xytext=(5, 5 if label == "Expert Team" else -13),
            textcoords="offset points",
            color=color,
            fontsize=5.8,
            fontweight="normal",
        )
    axis.set_xlim(70, 101)
    axis.set_ylim(60, 95)
    axis.set_xlabel("Specificity (%)")
    axis.set_ylabel("Sensitivity (%)")
    axis.set_title("Operating trade-off", loc="left", color=MUTED)
    axis.axhline(80, color=LIGHT, linewidth=0.7)
    axis.axvline(90, color=LIGHT, linewidth=0.7)


def _malignancy_rescue(axis: Axes, data: ExpertTeamFigureData) -> None:
    """Show how many Expert Team malignant misses ThyroPADA can recover."""
    add_panel_label(axis, "c")
    missed = data.team_missed_malignancies
    recovered = data.ai_recovered_team_misses
    bars = axis.bar(
        (0,),
        (missed,),
        width=0.62,
        color="#D9DEE7",
        label="Malignancies missed by Expert Team",
    )
    axis.bar((0,), (recovered,), width=0.62, color=AI, label="Of those, recovered by ThyroPADA")
    y_max = max(1, missed) * 1.31
    if missed:
        axis.text(0, missed + 7, f"{missed} missed", ha="center", fontsize=6, color=MUTED)
        axis.text(
            0,
            recovered + 7,
            f"{recovered} recovered ({100 * recovered / missed:.0f}%)",
            ha="center",
            fontsize=6.2,
            color=AI,
            fontweight="bold",
        )
    else:
        axis.text(
            0,
            y_max * 0.70,
            "No malignant misses\nfor ThyroPADA to recover",
            ha="center",
            fontsize=6,
            color=MUTED,
        )
    bars[0].set_edgecolor("white")
    axis.set_xlim(-0.9, 0.9)
    axis.set_ylim(0, y_max)
    axis.set_xticks((0,))
    axis.set_xticklabels(("Expert Team",))
    axis.set_ylabel("Malignant cases (n)")
    axis.set_title("ThyroPADA recovery among Expert Team malignant misses", loc="left", color=MUTED)
    axis.legend(loc="upper center", bbox_to_anchor=(0.5, 1.0), fontsize=5.4, ncol=2)
