"""Nature-style case-level complementarity of ThyroPADA and individual doctors."""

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
    GREY,
    HUMAN_COLOR,
    READER_LABELS,
    apply_style,
    panel_label,
    save_figure,
)


def render_complementarity(case_path: Path, output_base: Path) -> tuple[Path, Path, Path]:
    """Render individual-reader error complementarity without changing the primary cohort."""
    rows = _load_rows(case_path)
    apply_style(plt)
    figure, axes = plt.subplots(2, 2, figsize=(7.205, 4.85))
    figure.subplots_adjust(left=0.09, right=0.99, bottom=0.15, top=0.95, wspace=0.32, hspace=0.46)
    _draw_quadrants(axes[0, 0], rows)
    _draw_reader_advantage(axes[0, 1], rows)
    _draw_difficulty(axes[1, 0], rows)
    _draw_confidence(axes[1, 1], rows)
    figure.text(
        0.01,
        0.025,
        "Paired Web-2000 cohort: 2,000 cases × 4 individual readers. "
        "Correctness treats a reader score of 0.5 as abstained (not correct).",
        fontsize=5.3,
    )
    paths = save_figure(figure, output_base)
    plt.close(figure)
    return paths


def _load_rows(path: Path) -> tuple[Mapping[str, str], ...]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return tuple(row for row in csv.DictReader(handle) if row["reader"] in READER_LABELS)


def _draw_quadrants(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    categories = (
        ("Both correct", "#8C8C8C", lambda row: _doctor_ok(row) and _ai_ok(row)),
        ("AI only", AI_COLOR, lambda row: not _doctor_ok(row) and _ai_ok(row)),
        ("Doctor only", HUMAN_COLOR, lambda row: _doctor_ok(row) and not _ai_ok(row)),
        ("Both wrong", "#E5E5E5", lambda row: not _doctor_ok(row) and not _ai_ok(row)),
    )
    readers = tuple(READER_LABELS)
    for position, reader in enumerate(readers):
        subset = [row for row in rows if row["reader"] == reader]
        bottom = 0.0
        for label, color, condition in categories:
            value = sum(condition(row) for row in subset) / len(subset) * 100
            axis.bar(
                position,
                value,
                bottom=bottom,
                color=color,
                width=0.7,
                label=label if not position else None,
            )
            bottom += value
    axis.set(
        ylim=(0, 100),
        xticks=range(len(readers)),
        xticklabels=tuple(READER_LABELS[reader] for reader in readers),
        ylabel="Paired cases (%)",
    )
    axis.legend(loc="upper right", fontsize=4.9, ncols=2, columnspacing=0.8)
    panel_label(axis, "a")


def _draw_reader_advantage(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    readers = tuple(READER_LABELS)
    values = []
    for reader in readers:
        subset = [row for row in rows if row["reader"] == reader]
        ai_only = sum(not _doctor_ok(row) and _ai_ok(row) for row in subset)
        doctor_only = sum(_doctor_ok(row) and not _ai_ok(row) for row in subset)
        values.append(ai_only - doctor_only)
    colors = [AI_COLOR if value >= 0 else HUMAN_COLOR for value in values]
    axis.barh(range(len(readers)), values, color=colors, height=0.58)
    axis.axvline(0, color=GREY, linewidth=0.7, linestyle="--")
    axis.set(
        yticks=range(len(readers)),
        yticklabels=tuple(READER_LABELS[reader] for reader in readers),
        xlabel="AI-only minus doctor-only correct cases",
    )
    axis.invert_yaxis()
    panel_label(axis, "b")


def _draw_difficulty(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    labels = ("hard", "mid", "easy")
    ai_values = []
    doctor_values = []
    for label in labels:
        subset = [row for row in rows if row["difficulty"] == label]
        ai_only = sum(not _doctor_ok(row) and _ai_ok(row) for row in subset)
        doctor_only = sum(_doctor_ok(row) and not _ai_ok(row) for row in subset)
        ai_values.append(100 * ai_only / len(subset))
        doctor_values.append(100 * doctor_only / len(subset))
    positions = np.arange(len(labels))
    axis.bar(positions - 0.18, ai_values, width=0.34, color=AI_COLOR, label="AI only")
    axis.bar(positions + 0.18, doctor_values, width=0.34, color=HUMAN_COLOR, label="Doctor only")
    axis.set(
        xticks=positions,
        xticklabels=tuple(label.title() for label in labels),
        ylabel="Cases in correctness-only cell (%)",
    )
    axis.legend(loc="upper right", fontsize=5.2)
    panel_label(axis, "c")


def _draw_confidence(axis: Axes, rows: Sequence[Mapping[str, str]]) -> None:
    bands = (
        ("Uncertain\n(score = 0.5)", lambda row: row["doctor_abstained"] == "1"),
        ("Near cutoff\n(0.3 / 0.7)", _near_cutoff),
        ("High confidence\n(0 / 1)", _high_confidence),
    )
    doctor_values = []
    ai_values = []
    counts = []
    for _, condition in bands:
        subset = [row for row in rows if condition(row)]
        counts.append(len(subset))
        doctor_values.append(100 * np.mean([_doctor_ok(row) for row in subset]))
        ai_values.append(100 * np.mean([_ai_ok(row) for row in subset]))
    positions = np.arange(len(bands))
    axis.bar(positions - 0.18, doctor_values, width=0.34, color=HUMAN_COLOR, label="Doctor")
    axis.bar(positions + 0.18, ai_values, width=0.34, color=AI_COLOR, label="ThyroPADA")
    for position, count in zip(positions, counts, strict=True):
        axis.text(position, 112, f"n={count}", ha="center", fontsize=4.8)
    axis.set(
        ylim=(0, 118),
        xticks=positions,
        xticklabels=tuple(label for label, _ in bands),
        ylabel="Strict accuracy (%)",
    )
    axis.legend(loc="upper left", bbox_to_anchor=(0, 0.91), fontsize=5.2)
    panel_label(axis, "d")


def _doctor_ok(row: Mapping[str, str]) -> bool:
    return row["doctor_correct"] == "1"


def _ai_ok(row: Mapping[str, str]) -> bool:
    return row["ai_correct"] == "1"


def _near_cutoff(row: Mapping[str, str]) -> bool:
    return row["doctor_abstained"] == "0" and abs(float(row["doctor_score"]) - 0.5) <= 0.21


def _high_confidence(row: Mapping[str, str]) -> bool:
    return abs(float(row["doctor_score"]) - 0.5) > 0.21
