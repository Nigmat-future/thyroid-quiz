"""Nature-style evaluation of ThyroPADA assistance for one stacked expert team."""

from __future__ import annotations

import csv
from collections.abc import Mapping, Sequence
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes

from scripts.integrated.thyrfig_common import (
    AI_COLOR,
    HARM_COLOR,
    TEAM_COLOR,
    apply_style,
    panel_label,
    save_figure,
)


def render_assistance(strategy_path: Path, output_base: Path) -> tuple[Path, Path, Path]:
    """Render fixed-policy AI assistance outcomes for the single expert-stack answer."""
    rows = _load_rows(strategy_path)
    apply_style(plt)
    figure, axes = plt.subplots(2, 2, figsize=(7.205, 4.85))
    figure.subplots_adjust(left=0.1, right=0.99, bottom=0.15, top=0.95, wspace=0.31, hspace=0.5)
    _draw_overall_accuracy(axes[0, 0], rows)
    _draw_route_tradeoff(axes[0, 1], rows)
    _draw_difficulty_lift(axes[1, 0], rows)
    _draw_fusion(axes[1, 1], rows)
    figure.text(
        0.01,
        0.025,
        "Expert Stack: majority consensus of four doctor scores. "
        "Low-confidence routing and fusion weights were fixed before outcome evaluation.",
        fontsize=5.3,
    )
    paths = save_figure(figure, output_base)
    plt.close(figure)
    return paths


def _load_rows(path: Path) -> tuple[Mapping[str, str], ...]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return tuple(row for row in csv.DictReader(handle) if row["reader"] == "ExpertStack")


def _draw_overall_accuracy(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    labels = ("Expert\nStack", "ThyroPADA", "Stack + AI\n(lowest 10%)")
    strategies = ("team_baseline", "ai_reference", "low_confidence_10")
    values = [100 * _row(rows, strategy, "all")["accuracy"] for strategy in strategies]
    axis.bar(range(3), values, color=(TEAM_COLOR, AI_COLOR, "#009E73"), width=0.62)
    for position, value in enumerate(values):
        axis.text(position, value + 0.7, f"{value:.1f}", ha="center", fontsize=5.4)
    axis.set(ylim=(0, 100), xticks=range(3), xticklabels=labels, ylabel="Strict accuracy (%)")
    panel_label(axis, "a")


def _draw_route_tradeoff(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    strategies = ("low_confidence_10", "low_confidence_25", "low_confidence_50")
    positions = np.arange(len(strategies))
    rescue = []
    harm = []
    net = []
    labels = []
    for strategy in strategies:
        row = _row(rows, strategy, "all")
        assisted = row["assisted_n"]
        rescue.append(100 * row["rescue"] / assisted)
        harm.append(100 * row["harm"] / assisted)
        net.append(100 * row["net_gain"] / assisted)
        labels.append(f"{int(100 * row['coverage'])}%")
    axis.bar(positions - 0.18, rescue, width=0.34, color=AI_COLOR, label="Rescued")
    axis.bar(positions + 0.18, harm, width=0.34, color=HARM_COLOR, label="Harmed")
    axis.plot(positions, net, color="black", marker="o", linewidth=1, label="Net")
    axis.set(
        xticks=positions,
        xticklabels=labels,
        xlabel="Pre-specified team routing coverage",
        ylabel="Cases per 100 routed",
    )
    axis.legend(fontsize=5.1, ncols=3)
    panel_label(axis, "b")


def _draw_difficulty_lift(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    strata = ("hard", "mid", "easy")
    strategies = ("low_confidence_10", "low_confidence_25")
    positions = np.arange(len(strata))
    for offset, strategy, color, label in (
        (-0.18, strategies[0], "#009E73", "Route 10%"),
        (0.18, strategies[1], TEAM_COLOR, "Route 25%"),
    ):
        values = []
        for stratum in strata:
            row = _row(rows, strategy, stratum)
            values.append(100 * row["net_gain"] / row["n"])
        axis.bar(positions + offset, values, width=0.34, color=color, label=label)
    axis.axhline(0, color="#6E6E6E", linewidth=0.7)
    axis.set(
        xticks=positions,
        xticklabels=tuple(stratum.title() for stratum in strata),
        ylabel="Net strict-accuracy change (pp)",
    )
    axis.legend(fontsize=5.1)
    panel_label(axis, "c")


def _draw_fusion(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    baseline = _row(rows, "team_baseline", "all")["accuracy"]
    strategies = ("fusion_alpha_025", "fusion_alpha_050", "fusion_alpha_075")
    labels = ("0.25", "0.50", "0.75")
    values = [100 * (_row(rows, strategy, "all")["accuracy"] - baseline) for strategy in strategies]
    colors = ["#009E73" if value >= 0 else HARM_COLOR for value in values]
    axis.bar(range(3), values, color=colors, width=0.62)
    axis.axhline(0, color="#6E6E6E", linewidth=0.7)
    for position, (strategy, value) in enumerate(zip(strategies, values, strict=True)):
        row = _row(rows, strategy, "all")
        vertical = value + 0.35 if value >= 0 else value / 2
        axis.text(
            position,
            vertical,
            f"R/H {row['rescue']:.0f}/{row['harm']:.0f}",
            ha="center",
            va="bottom" if value >= 0 else "center",
            color="black" if value >= 0 else "white",
            fontsize=4.9,
        )
    axis.set(
        xticks=range(3),
        xticklabels=labels,
        xlabel="AI weight (α) in fixed fusion",
        ylabel="Strict-accuracy change (pp)",
    )
    panel_label(axis, "d")


def _row(rows: Sequence[Mapping[str, str]], strategy: str, stratum: str) -> Mapping[str, float]:
    row = next(row for row in rows if row["strategy"] == strategy and row["stratum"] == stratum)
    ignored = {"strategy", "reader", "stratum"}
    return {
        key: float(value) if key not in ignored and value else 0.0 for key, value in row.items()
    }
