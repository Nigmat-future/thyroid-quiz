"""Conclusion-led display of pre-specified AI assistance for the four-doctor team."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.patches import FancyBboxPatch

from scripts.integrated.thyrfig_common import AI_COLOR, TEAM_COLOR, save_figure
from scripts.integrated.thyrfig_story_common import (
    GAIN,
    HARM,
    INK,
    MUTED,
    label_panel,
    prepare_panel,
    prepare_story_figure,
    story_footer,
    story_header,
)
from scripts.thyrfig_assistance import _load_rows, _row


def render_story_assistance(strategy_path: Path, output_base: Path) -> tuple[Path, Path, Path]:
    """Render the targeted hand-off policy as the main clinical decision finding."""
    rows = _load_rows(strategy_path)
    baseline = _row(rows, "team_baseline", "all")
    route_10 = _row(rows, "low_confidence_10", "all")
    delta = 100 * (route_10["accuracy"] - baseline["accuracy"])
    figure = prepare_story_figure(plt)
    story_header(
        figure,
        3,
        "Actionable team–AI policy",
        "Only the lowest-confidence 10% hand-off improves the team result",
        "A pre-specified targeted route adds correct decisions; wider substitution and simple "
        "score fusion erode strict accuracy.",
    )
    figure.text(0.72, 0.755, f"+{delta:.2f} pp", color=GAIN, fontsize=11, fontweight="bold")
    figure.text(
        0.72, 0.72, f"{int(route_10['net_gain'])} net correct cases", color=MUTED, fontsize=5.2
    )
    outer = figure.add_gridspec(
        2,
        2,
        left=0.08,
        right=0.98,
        bottom=0.16,
        top=0.68,
        wspace=0.4,
        hspace=0.56,
        width_ratios=(1.08, 0.92),
    )
    left = outer[:, 0].subgridspec(2, 1, hspace=0.62, height_ratios=(1.1, 0.9))
    _draw_policy(figure.add_subplot(left[0]), route_10)
    _draw_difficulty(figure.add_subplot(left[1]), rows)
    _draw_route_scale(figure.add_subplot(outer[0, 1]), rows, baseline)
    _draw_fusion(figure.add_subplot(outer[1, 1]), rows, baseline)
    story_footer(
        figure,
        "Expert Stack: majority consensus of four doctor scores. "
        "Routing coverage and fusion weights were fixed before outcome evaluation; "
        "outcome is strict all-case accuracy.",
    )
    paths = save_figure(figure, output_base)
    plt.close(figure)
    return paths


def _draw_policy(axis: Axes, route: Mapping[str, float]) -> None:
    axis.axis("off")
    axis.set_title(
        "Pre-specified selective hand-off",
        loc="left",
        fontsize=5.8,
        fontweight="bold",
        color=INK,
        y=1.055,
        pad=0,
    )
    boxes = (
        (0.02, 0.5, 0.2, "Four doctors", "independent scores", TEAM_COLOR),
        (0.38, 0.5, 0.2, "OOF stack", "one team answer", "#E2A060"),
        (0.74, 0.5, 0.23, "AI review", "lowest 10% only", AI_COLOR),
    )
    for x, y, width, title, detail, color in boxes:
        axis.add_patch(
            FancyBboxPatch(
                (x, y),
                width,
                0.26,
                boxstyle="round,pad=0.012,rounding_size=0.02",
                facecolor=color,
                edgecolor="none",
                transform=axis.transAxes,
            )
        )
        axis.text(
            x + width / 2,
            y + 0.17,
            title,
            ha="center",
            va="center",
            transform=axis.transAxes,
            color="white",
            fontsize=5.3,
            fontweight="bold",
        )
        axis.text(
            x + width / 2,
            y + 0.08,
            detail,
            ha="center",
            va="center",
            transform=axis.transAxes,
            color="white",
            fontsize=4.3,
        )
    for start in (0.23, 0.59):
        axis.annotate(
            "",
            xy=(start + 0.12, 0.63),
            xytext=(start, 0.63),
            xycoords="axes fraction",
            arrowprops={"arrowstyle": "->", "color": "#7F8B90", "lw": 1},
        )
    axis.add_patch(
        FancyBboxPatch(
            (0.15, 0.05),
            0.7,
            0.24,
            boxstyle="round,pad=0.02,rounding_size=0.02",
            facecolor="#EAF4EC",
            edgecolor="none",
            transform=axis.transAxes,
        )
    )
    axis.text(
        0.5,
        0.2,
        f"200 routed  |  {int(route['rescue'])} rescued  |  {int(route['harm'])} harmed",
        ha="center",
        transform=axis.transAxes,
        fontsize=6.1,
        color=INK,
        fontweight="bold",
    )
    axis.text(
        0.5,
        0.1,
        f"Net gain: {int(route['net_gain']):+d} correct cases",
        ha="center",
        transform=axis.transAxes,
        fontsize=5.2,
        color=GAIN,
    )
    label_panel(axis, "a")


def _draw_difficulty(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    prepare_panel(axis, "The gain is confined to difficult cases")
    labels = ("Hard", "Medium", "Easy")
    values = [
        100
        * _row(rows, "low_confidence_10", stratum)["net_gain"]
        / _row(rows, "low_confidence_10", stratum)["n"]
        for stratum in ("hard", "mid", "easy")
    ]
    axis.bar(range(3), values, color=[GAIN if value >= 0 else HARM for value in values], width=0.58)
    axis.axhline(0, color="#7F8B90", linewidth=0.7)
    for position, value in enumerate(values):
        axis.text(
            position,
            value - 0.22 if value > 0 else value + 0.2,
            f"{value:+.2f}",
            ha="center",
            va="top" if value > 0 else "bottom",
            fontsize=5.1,
            color="white" if value > 0 else INK,
        )
    axis.set(xticks=range(3), xticklabels=labels, ylabel="Change (pp)")
    label_panel(axis, "b")


def _draw_route_scale(
    axis: Axes, rows: Sequence[Mapping[str, str]], baseline: Mapping[str, float]
) -> None:
    prepare_panel(axis, "More routing is not better")
    strategies = ("team_baseline", "low_confidence_10", "low_confidence_25", "low_confidence_50")
    labels = ("Team", "10%", "25%", "50%")
    values = [100 * _row(rows, strategy, "all")["accuracy"] for strategy in strategies]
    colors = ["#84939B", GAIN, HARM, HARM]
    axis.bar(range(4), values, color=colors, width=0.58)
    axis.axhline(100 * baseline["accuracy"], color="#47555E", linewidth=0.75, linestyle="--")
    for position, value in enumerate(values):
        axis.text(position, value + 0.33, f"{value:.1f}", ha="center", fontsize=4.8)
    axis.set(ylim=(84, 94), xticks=range(4), xticklabels=labels, ylabel="Strict accuracy (%)")
    label_panel(axis, "c")


def _draw_fusion(
    axis: Axes, rows: Sequence[Mapping[str, str]], baseline: Mapping[str, float]
) -> None:
    prepare_panel(axis, "Global fusion is not a safe substitute")
    strategies = ("fusion_alpha_025", "fusion_alpha_050", "fusion_alpha_075")
    values = [
        100 * (_row(rows, strategy, "all")["accuracy"] - baseline["accuracy"])
        for strategy in strategies
    ]
    axis.bar(range(3), values, color=[GAIN if value >= 0 else HARM for value in values], width=0.6)
    axis.axhline(0, color="#7F8B90", linewidth=0.7)
    for position, value in enumerate(values):
        axis.text(
            position,
            value + 0.22 if value >= 0 else value - 0.22,
            f"{value:+.2f}",
            ha="center",
            va="bottom" if value >= 0 else "top",
            fontsize=4.9,
        )
    axis.set(
        xticks=range(3),
        xticklabels=("0.25", "0.50", "0.75"),
        xlabel="AI weight (α)",
        ylabel="Change (pp)",
    )
    label_panel(axis, "d")
