"""Shared publication styling and export helpers for Nature-strength figures."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Final

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.figure import Figure

TEAM: Final = "#4C72B0"
AI: Final = "#C44E52"
ASSISTED: Final = "#55A868"
MUTED: Final = "#6E6E6E"
INK: Final = "#222222"
LIGHT: Final = "#E8ECF0"


def apply_style(*, scale: float = 1.0) -> None:
    """Apply compact Nature-compatible styling with editable vector text."""
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.size": 7 * scale,
            "axes.labelsize": 7.5 * scale,
            "axes.titlesize": 8.0 * scale,
            "xtick.labelsize": 6.6 * scale,
            "ytick.labelsize": 6.6 * scale,
            "axes.linewidth": 0.8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "axes.titleweight": "bold",
        }
    )


def add_panel_label(axis: Axes, letter: str, *, scale: float = 1.0) -> None:
    """Add one lower-case bold panel label."""
    axis.text(
        -0.12,
        1.0,
        letter,
        transform=axis.transAxes + axis.titleOffsetTrans,
        fontsize=10 * scale,
        fontweight="bold",
        color=INK,
        va="baseline",
    )


def add_header(fig: Figure, title: str, subtitle: str) -> None:
    """Place a two-line manuscript-figure header."""
    fig.text(0.02, 0.985, title, ha="left", va="top", fontsize=9.5, fontweight="bold", color=INK)
    fig.text(0.02, 0.940, subtitle, ha="left", va="top", fontsize=7, color=MUTED)


def save_figure(fig: Figure, stem: Path) -> tuple[Path, Path, Path, Path]:
    """Export one figure as editable vector and high-resolution raster files."""
    stem.parent.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for suffix in (".pdf", ".svg", ".png", ".tiff"):
        path = stem.with_suffix(suffix)
        kwargs = {"bbox_inches": "tight", "facecolor": "white"}
        if suffix in {".png", ".tiff"}:
            kwargs["dpi"] = 600
        fig.savefig(path, **kwargs)
        paths.append(path)
    plt.close(fig)
    pdf, svg, png, tiff = paths
    return pdf, svg, png, tiff


def label_bars(
    axis: Axes,
    values: Iterable[float],
    x_positions: Iterable[float],
    *,
    scale: float = 1.0,
) -> None:
    """Add compact percentage labels above bars."""
    for value, x_position in zip(values, x_positions, strict=True):
        axis.text(
            x_position,
            value + 1.2,
            f"{value:.1f}",
            ha="center",
            va="bottom",
            fontsize=7.0 * scale,
        )
