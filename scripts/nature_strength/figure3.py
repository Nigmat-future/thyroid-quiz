"""Selective Expert Team assistance panels for the Nature-strength figure suite."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes

from scripts.nature_strength.common import (
    AI,
    ASSISTED,
    MUTED,
    TEAM,
    add_header,
    add_panel_label,
    apply_style,
    label_bars,
    save_figure,
)
from scripts.nature_strength.models import ExpertTeamFigureData


def render_figure3_assistance(
    data: ExpertTeamFigureData,
    out_dir: Path,
) -> tuple[Path, Path, Path, Path]:
    """Render one Expert Team's pre-specified low-confidence AI assistance policy."""
    apply_style()
    fig = plt.figure(figsize=(7.205, 5.05))
    add_header(
        fig,
        "Selective ThyroPADA assistance improves Expert Team decisions",
        (
            "Replacing the Expert Team's lowest-confidence 10% of cases yields a positive "
            "net gain on the pre-specified route."
        ),
    )
    grid = fig.add_gridspec(1, 3, left=0.08, right=0.98, bottom=0.14, top=0.835, wspace=0.36)
    _accuracy_lift(fig.add_subplot(grid[0, 0]), data)
    _rescue_harm(fig.add_subplot(grid[0, 1]), data)
    _hard_sensitivity(fig.add_subplot(grid[0, 2]), data)
    fig.text(
        0.02,
        0.03,
        (
            "Policy fixed a priori: replace the Expert Team's 200 lowest-confidence calls "
            "(10% of Web-2000) with ThyroPADA. Hard stratum = team-confidence tercile."
        ),
        fontsize=5.3,
        color=MUTED,
    )
    return save_figure(fig, out_dir / "figure3_selective_assistance")


def _accuracy_lift(
    axis: Axes,
    data: ExpertTeamFigureData,
    *,
    letter: str = "a",
    scale: float = 1.0,
    compact: bool = False,
) -> None:
    """Compare strict team accuracy before and after selective AI routing."""
    add_panel_label(axis, letter, scale=scale)
    baseline = 100 * data.assistance.baseline.accuracy
    assisted = 100 * data.assistance.assisted.accuracy
    delta = assisted - baseline
    x = np.arange(2)
    axis.bar(x, (baseline, assisted), width=0.52, color=(TEAM, ASSISTED), zorder=2)
    label_bars(axis, (baseline, assisted), x, scale=scale)
    if compact:
        axis.annotate(
            "",
            xy=(1.28, assisted),
            xytext=(1.28, baseline),
            arrowprops={
                "arrowstyle": "<|-|>",
                "color": MUTED,
                "lw": 0.95,
                "shrinkA": 0,
                "shrinkB": 0,
            },
        )
        axis.text(
            1.40,
            (baseline + assisted) / 2,
            f"+{delta:.1f}\npp",
            ha="left",
            va="center",
            fontsize=6.8 * scale,
            color=ASSISTED,
            fontweight="bold",
        )
        axis.set_xlim(-0.55, 1.85)
        axis.set_ylim(74, 100)
        tick_labels = ("Team", "Team +\nAI (10%)")
        tick_size = 6.8 * scale
    else:
        axis.annotate(
            "",
            xy=(1, assisted - 0.2),
            xytext=(0, baseline + 0.2),
            arrowprops={
                "arrowstyle": "-|>",
                "color": MUTED,
                "lw": 0.95,
                "connectionstyle": "arc3,rad=0.08",
                "shrinkA": 2,
                "shrinkB": 2,
            },
        )
        axis.text(
            0.5,
            max(baseline, assisted) + 2.0,
            f"+{delta:.1f} pp",
            ha="center",
            fontsize=7.0 * scale,
            color=ASSISTED,
            fontweight="bold",
        )
        axis.set_xlim(-0.55, 1.55)
        axis.set_ylim(75, 102)
        tick_labels = ("Expert Team", "Expert Team +\nThyroPADA (10%)")
        tick_size = 6.4 * scale
    axis.set_xticks(x)
    axis.set_xticklabels(tick_labels, fontsize=tick_size)
    axis.set_ylabel("Strict accuracy (%)")
    axis.set_title("Accuracy before vs after routing", loc="left", color=MUTED)


def _rescue_harm(axis: Axes, data: ExpertTeamFigureData) -> None:
    """Display rescues, harms and their net case-level effect for the one team."""
    add_panel_label(axis, "b")
    values = (data.assistance.rescue, data.assistance.harm, data.assistance.net_gain)
    labels = ("Rescued", "Harmed", "Net gain")
    colors = (ASSISTED, AI, TEAM)
    x = np.arange(len(labels))
    axis.bar(x, values, width=0.58, color=colors)
    label_offset = max(max(values), 1) * 0.04
    for value, position in zip(values, x, strict=True):
        axis.text(
            position,
            value + label_offset,
            f"{value}",
            ha="center",
            fontsize=6,
            color=colors[position],
            fontweight="bold",
        )
    axis.set_xticks(x)
    axis.set_xticklabels(labels)
    axis.set_ylabel(f"Cases among {data.assistance.assisted_n} routed")
    axis.set_ylim(0, max(max(values), 1) * 1.24 + 1)
    axis.set_title("Case-level effect of 10% routing", loc="left", color=MUTED)


def _hard_sensitivity(
    axis: Axes,
    data: ExpertTeamFigureData,
    *,
    letter: str = "c",
    scale: float = 1.0,
    compact: bool = False,
) -> None:
    """Compare team and AI sensitivity on the pre-specified hard-case stratum."""
    add_panel_label(axis, letter, scale=scale)
    team = 100 * data.assistance.hard_team.sensitivity
    ai = 100 * data.assistance.hard_ai.sensitivity
    delta = ai - team
    x = np.arange(2)
    axis.bar(x, (team, ai), width=0.52, color=(TEAM, AI), zorder=2)
    label_bars(axis, (team, ai), x, scale=scale)
    if compact:
        axis.annotate(
            "",
            xy=(1.28, ai),
            xytext=(1.28, team),
            arrowprops={
                "arrowstyle": "<|-|>",
                "color": MUTED,
                "lw": 0.95,
                "shrinkA": 0,
                "shrinkB": 0,
            },
        )
        axis.text(
            1.40,
            (team + ai) / 2,
            f"+{delta:.1f}\npp",
            ha="left",
            va="center",
            fontsize=6.8 * scale,
            color=AI,
            fontweight="bold",
        )
        axis.set_xlim(-0.55, 1.85)
        axis.set_ylim(0, 108)
        tick_labels = ("Team", "AI")
        tick_size = 6.8 * scale
    else:
        axis.annotate(
            "",
            xy=(1, ai - 0.4),
            xytext=(0, team + 0.4),
            arrowprops={
                "arrowstyle": "-|>",
                "color": MUTED,
                "lw": 0.95,
                "connectionstyle": "arc3,rad=0.08",
                "shrinkA": 2,
                "shrinkB": 2,
            },
        )
        axis.text(
            0.5,
            max(team, ai) + 3.2,
            f"+{delta:.1f} pp",
            ha="center",
            fontsize=7.0 * scale,
            color=AI,
            fontweight="bold",
        )
        axis.set_xlim(-0.55, 1.55)
        axis.set_ylim(0, 115)
        tick_labels = ("Expert Team", "ThyroPADA")
        tick_size = 6.4 * scale
    axis.set_xticks(x)
    axis.set_xticklabels(tick_labels, fontsize=tick_size)
    axis.set_ylabel("Sensitivity on hard cases (%)")
    axis.set_title("Hard-case sensitivity", loc="left", color=MUTED)
