"""Conclusion-led display of where ThyroPADA and physicians complement each other."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes

from scripts.integrated.thyrfig_common import AI_COLOR, READER_LABELS, TEAM_COLOR, save_figure
from scripts.integrated.thyrfig_story_common import (
    INK,
    MUTED,
    label_panel,
    prepare_panel,
    prepare_story_figure,
    story_footer,
    story_header,
)
from scripts.thyrfig_complementarity import (
    _ai_ok,
    _doctor_ok,
    _high_confidence,
    _load_rows,
    _near_cutoff,
)


def render_story_complementarity(case_path: Path, output_base: Path) -> tuple[Path, Path, Path]:
    """Render a narrative figure that locates AI help rather than averaging it away."""
    rows = _load_rows(case_path)
    figure = prepare_story_figure(plt)
    story_header(
        figure,
        2,
        "Where assistance belongs",
        "AI help concentrates in difficult or physician-uncertain evaluations",
        "Doctors retain the advantage in easier, more confident judgements—supporting "
        "selective assistance rather than blanket substitution.",
    )
    grid = figure.add_gridspec(
        2,
        2,
        left=0.08,
        right=0.98,
        bottom=0.16,
        top=0.75,
        wspace=0.38,
        hspace=0.58,
        width_ratios=(1.22, 0.78),
        height_ratios=(1.06, 0.94),
    )
    _draw_difficulty(figure.add_subplot(grid[:, 0]), rows)
    _draw_confidence(figure.add_subplot(grid[0, 1]), rows)
    _draw_readers(figure.add_subplot(grid[1, 1]), rows)
    story_footer(
        figure,
        "Paired Web-2000 cohort: 2,000 cases × 4 individual readers. Strict accuracy counts "
        "a doctor score of 0.5 as an abstention, not a correct decision.",
    )
    paths = save_figure(figure, output_base)
    plt.close(figure)
    return paths


def _draw_difficulty(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    prepare_panel(axis, "Discordant correct answers cluster in hard cases")
    labels = ("Hard", "Medium", "Easy")
    values = []
    for difficulty in ("hard", "mid", "easy"):
        subset = [row for row in rows if row["difficulty"] == difficulty]
        values.append(
            (
                100 * np.mean([not _doctor_ok(row) and _ai_ok(row) for row in subset]),
                100 * np.mean([_doctor_ok(row) and not _ai_ok(row) for row in subset]),
            )
        )
    for position, (ai_value, doctor_value) in enumerate(values):
        axis.hlines(
            position,
            min(ai_value, doctor_value),
            max(ai_value, doctor_value),
            color="#B8C0C3",
            linewidth=1.35,
        )
        axis.scatter(ai_value, position, s=38, color=AI_COLOR, zorder=3)
        axis.scatter(doctor_value, position, s=38, color=TEAM_COLOR, zorder=3)
        axis.text(
            ai_value, position + 0.13, f"{ai_value:.1f}%", ha="center", fontsize=5.3, color=AI_COLOR
        )
        axis.text(
            doctor_value,
            position - 0.16,
            f"{doctor_value:.1f}%",
            ha="center",
            fontsize=5.3,
            color=TEAM_COLOR,
        )
    hard_gap = values[0][0] - values[0][1]
    axis.text(
        0.02,
        0.04,
        f"Hard cases: AI-only advantage {hard_gap:+.1f} percentage points",
        transform=axis.transAxes,
        fontsize=4.9,
        color=INK,
        fontweight="bold",
    )
    axis.set(
        xlim=(0, max(max(pair) for pair in values) + 6),
        ylim=(-0.55, 2.55),
        yticks=range(3),
        yticklabels=labels,
        xlabel="Discordant correct cases (%)",
    )
    axis.invert_yaxis()
    label_panel(axis, "a")


def _draw_confidence(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    prepare_panel(axis, "Confidence reverses the advantage")
    bands = (
        ("Uncertain", lambda row: row["doctor_abstained"] == "1"),
        ("Near cutoff", _near_cutoff),
        ("High confidence", _high_confidence),
    )
    for position, (_label, condition) in enumerate(bands):
        subset = [row for row in rows if condition(row)]
        doctor = 100 * np.mean([_doctor_ok(row) for row in subset])
        ai = 100 * np.mean([_ai_ok(row) for row in subset])
        axis.hlines(position, min(doctor, ai), max(doctor, ai), color="#B8C0C3", linewidth=1.0)
        axis.scatter(doctor, position, color=TEAM_COLOR, s=23, zorder=3)
        axis.scatter(ai, position, color=AI_COLOR, s=23, zorder=3)
        axis.text(
            52,
            position + 0.18,
            f"n={len(subset)}",
            va="center",
            ha="center",
            color=MUTED,
            fontsize=4.4,
        )
    axis.set(
        xlim=(0, 100),
        ylim=(-0.55, 2.55),
        yticks=range(3),
        yticklabels=tuple(label for label, _ in bands),
        xlabel="Strict accuracy (%)",
    )
    axis.invert_yaxis()
    axis.text(
        0.02, 0.06, "● Doctors     ● ThyroPADA", transform=axis.transAxes, fontsize=4.4, color=MUTED
    )
    label_panel(axis, "b")


def _draw_readers(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    prepare_panel(axis, "Each reader retains doctor-only correct answers")
    values = []
    labels = []
    for reader, label in READER_LABELS.items():
        subset = [row for row in rows if row["reader"] == reader]
        values.append(
            sum(not _doctor_ok(row) and _ai_ok(row) for row in subset)
            - sum(_doctor_ok(row) and not _ai_ok(row) for row in subset)
        )
        labels.append(label)
    positions = np.arange(len(labels))
    axis.barh(
        positions,
        values,
        color=[AI_COLOR if value >= 0 else TEAM_COLOR for value in values],
        height=0.58,
    )
    axis.axvline(0, color="#7F8B90", linewidth=0.7)
    for position, value in enumerate(values):
        axis.text(
            value + (3 if value >= 0 else -3),
            position,
            f"{value:+d}",
            va="center",
            ha="left" if value >= 0 else "right",
            fontsize=4.9,
        )
    axis.set(yticks=positions, yticklabels=labels, xlabel="Net paired cases")
    axis.invert_yaxis()
    label_panel(axis, "c")
