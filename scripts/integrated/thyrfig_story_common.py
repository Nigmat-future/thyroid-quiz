"""Shared narrative layout primitives for the ThyroPADA publication figures."""

from __future__ import annotations

from typing import Final

from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

from scripts.integrated.thyrfig_common import apply_style

INK: Final = "#1E2A33"
MUTED: Final = "#66747F"
PAPER: Final = "#FBFAF7"
PANEL: Final = "#F3F4F3"
GAIN: Final = "#16843B"
HARM: Final = "#B4413D"


def prepare_story_figure(plt: object) -> Figure:
    """Create a compact, print-oriented double-column canvas."""
    apply_style(plt)
    figure = plt.figure(figsize=(7.205, 4.85), facecolor=PAPER)
    return figure


def story_header(figure: Figure, number: int, eyebrow: str, title: str, subtitle: str) -> None:
    """Set one conclusion-led figure heading with an evidence-preserving subtitle."""
    figure.text(0.07, 0.947, f"FIGURE {number}  |  {eyebrow.upper()}", color=MUTED, fontsize=5.5)
    figure.text(0.07, 0.897, title, color=INK, fontsize=10, fontweight="bold")
    figure.text(0.07, 0.858, subtitle, color=MUTED, fontsize=5.8)
    figure.add_artist(
        Line2D(
            (0.07, 0.98),
            (0.833, 0.833),
            transform=figure.transFigure,
            color="#D6D9D8",
            linewidth=0.65,
        )
    )


def story_footer(figure: Figure, text: str) -> None:
    """Keep study design and denominator visible without competing with the result."""
    figure.text(0.07, 0.055, text, color=MUTED, fontsize=5.05)


def prepare_panel(axis: Axes, title: str, detail: str = "") -> None:
    """Apply quiet panel styling and a compact explanatory heading."""
    axis.set_facecolor(PANEL)
    axis.set_title(title, loc="left", fontsize=5.8, fontweight="bold", color=INK, y=1.055, pad=0)
    if detail:
        axis.text(0, 1.005, detail, transform=axis.transAxes, color=MUTED, fontsize=4.25)
    axis.grid(axis="x", color="#FFFFFF", linewidth=0.8)
    axis.set_axisbelow(True)


def label_panel(axis: Axes, label: str) -> None:
    """Place a high-visibility Nature-style panel marker."""
    axis.text(
        -0.14, 1.055, label, transform=axis.transAxes, fontsize=7, fontweight="bold", color=INK
    )
