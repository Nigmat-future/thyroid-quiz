# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "pymupdf"]
# ///
"""Small vector renderers and PDF composers for the group-meeting revision."""

from __future__ import annotations

import csv
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import median
from typing import Final

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Circle, FancyArrow, FancyBboxPatch, Rectangle

from scripts.group_meeting_revision_data import AssistanceEffect
from scripts.nature_strength.common import AI, ASSISTED, INK, MUTED, TEAM, apply_style, save_figure
from scripts.pub_stratified_analysis import StratumReport

GREEN: Final = "#2F7D71"
CORAL: Final = "#B55A4F"
PLATE: Final = "#141414"
COMPLETE: Final = "#2F7D71"
PARTIAL: Final = "#9BB6B0"
WIN: Final = "#D7EDE6"
CHIP_COLORS: Final = ("#7A3B38", "#B55A4F", "#C8B48A", "#7FA39A", "#2F7D71")
CHIP_LABELS: Final = ("Malignant", "Favor malig.", "Indeterminate", "Favor benign", "Benign")
METRIC_ORDER: Final = ("AUC", "Accuracy", "Sensitivity", "Specificity", "PPV", "NPV")
DEFAULT_AI_METRICS: Final = {
    "AUC": 0.922,
    "Accuracy": 0.781,
    "Sensitivity": 0.883,
    "Specificity": 0.749,
    "PPV": 0.521,
    "NPV": 0.954,
}
DEFAULT_MEAN_METRICS: Final = {
    "AUC": 0.792,
    "Accuracy": 0.614,
    "Sensitivity": 0.778,
    "Specificity": 0.718,
    "PPV": 0.545,
    "NPV": 0.918,
}


def _stylized_ultrasound(seed: int) -> np.ndarray:
    """Fan-beam ultrasound field for schematics when a raster case is unavailable."""
    rng = np.random.RandomState(seed)
    height = width = 168
    rows, cols = np.mgrid[0:height, 0:width]
    cx, cy = width / 2.0, 10.0
    radius = np.sqrt((cols - cx) ** 2 + (rows - cy) ** 2)
    angle = np.degrees(np.arctan2(cols - cx, rows - cy))
    mask = (radius < 154) & (radius > 14) & (np.abs(angle) < 36)
    field = 0.22 + 0.55 * (radius / 154.0) + rng.normal(0.0, 0.07, (height, width))
    nodule_r = np.sqrt((cols - (cx - 8)) ** 2 + (rows - 78) ** 2)
    field -= 0.22 * np.exp(-((nodule_r / 16.0) ** 2))
    field += 0.12 * np.exp(-(((cols - (cx + 18)) / 7.0) ** 2) - (((rows - 108) / 28.0) ** 2))
    image = np.clip(field, 0.0, 1.0)
    image[~mask] = 0.0
    return image


def _load_ultrasound_image(path: Path | str | None, seed: int) -> np.ndarray:
    """Load a de-identified FNA field; fall back to a stylized sector."""
    if path:
        file_path = Path(path)
        if file_path.exists():
            from PIL import Image

            raster = np.asarray(Image.open(file_path).convert("RGB"), dtype=float)
            if raster.max() > 1.0:
                raster = raster / 255.0
            side = min(raster.shape[0], raster.shape[1])
            row0 = max((raster.shape[0] - side) // 2, 0)
            col0 = max((raster.shape[1] - side) // 2, 0)
            return raster[row0 : row0 + side, col0 : col0 + side]
    gray = _stylized_ultrasound(seed)
    return np.repeat(gray[:, :, None], 3, axis=2)


def _circular_field(image: np.ndarray) -> np.ndarray:
    """Mask a square crop to a circular FOV on a dark plate."""
    side = min(image.shape[0], image.shape[1])
    yy, xx = np.ogrid[:side, :side]
    radius = (side - 1) / 2.0
    mask = (xx - radius) ** 2 + (yy - radius) ** 2 <= (radius * 0.98) ** 2
    field = np.ones((side, side, 4), dtype=float)
    field[:, :, :3] = image[:side, :side, :3]
    field[:, :, 3] = mask.astype(float)
    return field


def _write_workload_source(path: Path, workloads: Sequence[int]) -> Path:
    """Write one row per reader so the figure cannot be read as n × 2,000."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("reader_index", "n_cases", "complete_full_task"))
        for index, n_cases in enumerate(sorted(workloads, reverse=True), start=1):
            writer.writerow((index, int(n_cases), int(n_cases >= 1990)))
    return path


def _panel(axis: Axes, x: float, y: float, width: float, height: float) -> None:
    axis.add_patch(
        FancyBboxPatch(
            (x, y),
            width,
            height,
            boxstyle="round,pad=0.004,rounding_size=0.012",
            linewidth=0.7,
            edgecolor="#D5E3DE",
            facecolor="#FBFCFB",
            zorder=0,
        )
    )


def _draw_ultrasound_plate(
    fig: Figure,
    image_paths: Sequence[Path | str],
    labels: Sequence[str] = ("Malignant", "Benign", "Benign"),
) -> None:
    """Dark circular FOV plate; thin white rings replace hand-drawn red circles."""
    plate = fig.add_axes((0.030, 0.195, 0.208, 0.545))
    plate.set_xlim(0, 1)
    plate.set_ylim(0, 1)
    plate.axis("off")
    plate.set_facecolor(PLATE)
    for spine in plate.spines.values():
        spine.set_visible(True)
        spine.set_color("#1B1B1B")
        spine.set_linewidth(0.6)
    frames = (
        (0.35, 0.66, 0.30, 0),
        (0.35, 0.34, 0.30, 1),
        (0.35, 0.02, 0.30, 2),
    )
    for x, y, size, index in frames:
        inset = plate.inset_axes((x, y, size, size))
        field = _circular_field(
            _load_ultrasound_image(
                image_paths[index] if index < len(image_paths) else None, 11 + index
            )
        )
        inset.imshow(field, origin="upper")
        inset.set_xticks([])
        inset.set_yticks([])
        for spine in inset.spines.values():
            spine.set_visible(False)
        ring = Circle(
            (0.5, 0.5), 0.49, transform=inset.transAxes, fill=False, ec="#F3F3F3", lw=0.9, zorder=5
        )
        inset.add_patch(ring)
        inset.text(
            0.5,
            0.08,
            labels[index],
            transform=inset.transAxes,
            ha="center",
            va="bottom",
            fontsize=5.2,
            color="white",
            zorder=7,
            bbox={"facecolor": "#141414", "edgecolor": "none", "pad": 1.1, "alpha": 0.55},
        )


def _draw_workload_bars(fig: Figure, workloads: Sequence[int]) -> None:
    """One bar per physician: assigned overlapping subsets, not n × 2,000."""
    axis = fig.add_axes((0.278, 0.305, 0.375, 0.36))
    ordered = sorted((int(value) for value in workloads), reverse=True)
    positions = np.arange(len(ordered))
    colors = [COMPLETE if value >= 1990 else PARTIAL for value in ordered]
    axis.barh(positions, ordered, height=0.78, color=colors, edgecolor="none", zorder=2)
    axis.axvline(2000, color="#C5CFCC", lw=0.6, ls=":", zorder=1)
    axis.set_xlim(0, 2150)
    axis.set_ylim(len(ordered) - 0.6, -0.6)
    axis.set_yticks([])
    axis.tick_params(axis="x", labelsize=5.6, length=2.2, width=0.5, colors=MUTED, pad=1.5)
    axis.set_xticks((0, 1000, 2000), ("0", "1,000", "2,000"))
    for spine in ("top", "right"):
        axis.spines[spine].set_visible(False)
    axis.spines["left"].set_visible(False)
    axis.spines["bottom"].set_color("#C9D4D0")
    axis.spines["bottom"].set_linewidth(0.6)
    axis.set_facecolor("#F7FBFA")
    axis.text(
        1.0,
        -0.12,
        "Cases / reader",
        transform=axis.transAxes,
        ha="right",
        fontsize=5.8,
        color=MUTED,
    )


def render_study_schematic(
    out_dir: Path,
    *,
    workloads: Sequence[int] | None = None,
    n_physicians: int | None = None,
    n_responses: int | None = None,
    workload: tuple[int, int, int] | None = None,
    n_image_centers: int = 7,
    n_reader_centers: int = 18,
    physician_auc: float,
    ai_auc: float,
    physician_metrics: Mapping[str, float] | None = None,
    ai_metrics: Mapping[str, float] | None = None,
    image_paths: Sequence[Path | str] = (),
) -> tuple[Path, Path, Path, Path]:
    """Render a Nature-style study schematic with per-reader workload explicit."""
    if workloads is None:
        if workload is None or n_physicians is None:
            raise ValueError("workloads, or n_physicians plus workload, is required")
        low, mid, high = workload
        workloads = tuple(
            high
            if index < max(n_physicians - 2, 1)
            else (mid if index == n_physicians - 2 else low)
            for index in range(n_physicians)
        )
    counts = tuple(int(value) for value in workloads)
    n_readers = n_physicians or len(counts)
    n_answers = n_responses if n_responses is not None else sum(counts)
    n_complete = sum(value >= 1990 for value in counts)
    n_partial = n_readers - n_complete
    low, mid, high = min(counts), int(median(counts)), max(counts)
    human = dict(DEFAULT_MEAN_METRICS)
    human.update(physician_metrics or {})
    human["AUC"] = physician_auc
    machine = dict(DEFAULT_AI_METRICS)
    machine.update(ai_metrics or {})
    machine["AUC"] = ai_auc

    apply_style(scale=1.0)
    fig = plt.figure(figsize=(7.28, 2.92))
    fig.patch.set_facecolor("white")
    axis = fig.add_axes((0.0, 0.0, 1.0, 1.0))
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1)
    axis.axis("off")

    axis.text(
        0.01,
        0.965,
        "Physician–AI comparative study",
        fontsize=9.6,
        fontweight="bold",
        color=INK,
        va="top",
    )
    axis.text(
        0.01,
        0.905,
        "Independent overlapping reads of a shared 2,000-case thyroid FNA bank",
        fontsize=6.3,
        color=MUTED,
        va="top",
    )

    _panel(axis, 0.01, 0.08, 0.24, 0.76)
    _panel(axis, 0.265, 0.08, 0.415, 0.76)
    _panel(axis, 0.695, 0.08, 0.295, 0.76)

    axis.text(0.022, 0.80, "Case bank", fontsize=7.2, fontweight="bold", color=INK)
    axis.text(
        0.022,
        0.145,
        f"2,000 thyroid FNA images\nStandardized cytology set from {n_image_centers} centers",
        fontsize=5.9,
        color=MUTED,
        va="top",
        linespacing=1.35,
    )

    axis.text(
        0.278, 0.80, "Independent multicenter reading", fontsize=7.2, fontweight="bold", color=INK
    )
    axis.text(
        0.278,
        0.755,
        (
            f"{n_reader_centers} reader centers  ·  {n_readers} physicians"
            "  ·  5-category ordinal scale"
        ),
        fontsize=5.8,
        color=MUTED,
    )
    chip_x = 0.278
    for label, color in zip(CHIP_LABELS, CHIP_COLORS, strict=True):
        axis.add_patch(
            Rectangle((chip_x, 0.685), 0.072, 0.042, facecolor=color, edgecolor="none", zorder=2)
        )
        axis.text(
            chip_x + 0.036,
            0.706,
            label,
            ha="center",
            va="center",
            fontsize=4.4,
            color="white",
            zorder=3,
        )
        chip_x += 0.077
    axis.text(
        0.278,
        0.168,
        f"Each physician independently scored an assigned subset "
        f"(median {mid:,}; range {low:,}–{high:,}).",
        fontsize=5.8,
        color=INK,
        va="top",
    )
    axis.text(
        0.278,
        0.132,
        f"{n_complete} completed 2,000  ·  {n_partial} partial  ·  "
        f"{n_answers:,} independent reads, not {n_readers} × 2,000.",
        fontsize=5.8,
        color=INK,
        va="top",
        fontweight="bold",
    )
    axis.add_patch(Rectangle((0.278, 0.088), 0.018, 0.012, facecolor=COMPLETE, edgecolor="none"))
    axis.text(0.300, 0.094, "Full task", fontsize=5.3, color=MUTED, va="center")
    axis.add_patch(Rectangle((0.368, 0.088), 0.018, 0.012, facecolor=PARTIAL, edgecolor="none"))
    axis.text(0.390, 0.094, "Partial", fontsize=5.3, color=MUTED, va="center")
    axis.add_patch(Rectangle((0.455, 0.088), 0.018, 0.012, facecolor=AI, edgecolor="none"))
    axis.text(0.477, 0.094, "ThyroPADA: all 2,000", fontsize=5.3, color=MUTED, va="center")

    axis.text(0.708, 0.80, "Capability comparison", fontsize=7.2, fontweight="bold", color=INK)
    axis.text(0.708, 0.755, "ThyroPADA vs mean reader", fontsize=5.8, color=MUTED)
    table_y = 0.685
    axis.text(0.708, table_y, "Metric", fontsize=5.7, fontweight="bold", color=MUTED)
    axis.text(0.812, table_y, "ThyroPADA", fontsize=5.7, fontweight="bold", color=AI, ha="center")
    axis.text(0.922, table_y, "Mean", fontsize=5.7, fontweight="bold", color=GREEN, ha="center")
    for name in METRIC_ORDER:
        table_y -= 0.078
        ai_value = float(machine[name])
        mean_value = float(human[name])
        ai_wins = ai_value >= mean_value
        if ai_wins:
            axis.add_patch(
                Rectangle((0.772, table_y - 0.024), 0.080, 0.062, facecolor=WIN, edgecolor="none")
            )
        else:
            axis.add_patch(
                Rectangle(
                    (0.882, table_y - 0.024), 0.080, 0.062, facecolor="#F6E8E5", edgecolor="none"
                )
            )
        axis.text(0.708, table_y, name, fontsize=6.0, color=INK, va="center")
        axis.text(
            0.812,
            table_y,
            f"{ai_value:.3f}",
            fontsize=6.3,
            color=INK,
            ha="center",
            va="center",
            fontweight="bold" if ai_wins else "normal",
        )
        axis.text(
            0.922,
            table_y,
            f"{mean_value:.3f}",
            fontsize=6.3,
            color=INK,
            ha="center",
            va="center",
            fontweight="bold" if not ai_wins else "normal",
        )

    for x0, x1 in ((0.250, 0.262), (0.680, 0.692)):
        axis.add_patch(
            FancyArrow(
                x0,
                0.46,
                x1 - x0,
                0.0,
                width=0.006,
                head_width=0.028,
                head_length=0.008,
                length_includes_head=True,
                facecolor=GREEN,
                edgecolor="none",
            )
        )

    _draw_ultrasound_plate(fig, image_paths, labels=("Malignant", "Benign", "Benign"))
    _draw_workload_bars(fig, counts)
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_workload_source(out_dir / "figure4_study_schematic_source.csv", counts)
    return save_figure(fig, out_dir / "figure4_study_schematic")


def render_assistance_effects(
    title_effects: Sequence[AssistanceEffect],
    center_effects: Sequence[AssistanceEffect],
    out_dir: Path,
) -> tuple[Path, Path, Path, Path]:
    """Show pre-specified 10% AI routing with gains and losses visible."""
    apply_style(scale=1.0)
    fig, axes = plt.subplots(1, 2, figsize=(7.8, 2.65), gridspec_kw={"wspace": 0.42})
    fig.subplots_adjust(left=0.12, right=0.97, bottom=0.18, top=0.78, wspace=0.46)
    for axis, effects, title in zip(
        axes,
        (title_effects, center_effects),
        ("Professional-rank strata", "Five lowest-AUC sites"),
        strict=True,
    ):
        y_positions = list(range(len(effects)))[::-1]
        for y, effect in zip(y_positions, effects, strict=True):
            color = ASSISTED if effect.delta_auc >= 0 else CORAL
            axis.plot([effect.baseline_auc, effect.assisted_auc], [y, y], color=color, lw=2)
            axis.scatter(
                effect.baseline_auc,
                y,
                s=23,
                color=TEAM,
                zorder=3,
                label="Observed" if y == y_positions[0] else None,
            )
            axis.scatter(
                effect.assisted_auc,
                y,
                s=25,
                color=color,
                marker="D",
                zorder=3,
                label="AI-assisted" if y == y_positions[0] else None,
            )
            axis.text(
                max(effect.baseline_auc, effect.assisted_auc) + 0.007,
                y,
                f"{effect.delta_auc:+.3f}",
                va="center",
                fontsize=6.2,
                color=color,
            )
        axis.set_yticks(y_positions, [effect.label for effect in effects])
        axis.set_xlim(0.54, 0.88)
        axis.set_xlabel("AUC")
        axis.set_title(title, loc="left", pad=5)
        axis.grid(axis="x", color="#D9DEDC", lw=0.6)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.02))
    return save_figure(fig, out_dir / "ai_assistance_sensitivity")


def render_center_forest(
    reports: Sequence[StratumReport],
    out_dir: Path,
    *,
    ai_auc: float,
) -> tuple[Path, Path, Path, Path]:
    """Render anonymized center AUCs with sample size and uncertainty visible."""
    apply_style(scale=1.0)
    fig, axis = plt.subplots(figsize=(7.8, 4.0))
    y_positions = list(range(len(reports)))[::-1]
    for y, report in zip(y_positions, reports, strict=True):
        point = report.auc or 0.0
        low, _, high = report.auc_ci
        color = GREEN if report.n_physicians > 1 else MUTED
        axis.errorbar(
            point,
            y,
            xerr=[[max(0.0, point - low)], [max(0.0, high - point)]],
            fmt="o",
            ms=3.8,
            lw=0.8,
            capsize=1.8,
            color=color,
        )
        axis.text(
            0.97,
            y,
            f"{report.n_physicians} reader"
            f"{'s' if report.n_physicians != 1 else ''}; {report.n_answers:,} items",
            ha="right",
            va="center",
            fontsize=5.8,
            color=MUTED,
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.5},
        )
    axis.axvline(ai_auc, color=AI, lw=1.0, ls="--", label=f"ThyroPADA AUC {ai_auc:.3f}")
    axis.set_xlim(0.35, 0.98)
    axis.set_ylim(-0.8, len(reports) - 0.2)
    axis.set_yticks(y_positions, [f"Site {index:02d}" for index in range(1, len(reports) + 1)])
    axis.set_xlabel("AUC (95% bootstrap CI)")
    axis.set_title(
        "Center-level performance is descriptive, not an institutional ranking", loc="left", pad=7
    )
    axis.grid(axis="x", color="#D9DEDC", lw=0.55)
    axis.legend(loc="upper left")
    fig.text(
        0.01,
        0.01,
        "Single-reader sites use within-reader item bootstrap. Estimates remain "
        "vulnerable to reader composition, workload, response style, and case mix.",
        fontsize=6.0,
        color=MUTED,
    )
    return save_figure(fig, out_dir / "center_auc_forest_corrected")
