"""Shared Nature-style settings and export helpers for ThyroPADA figures."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from matplotlib.axes import Axes
from matplotlib.figure import Figure

READER_LABELS: Final = {
    "赵华": "Zhao H.",
    "霍媛媛": "Huo Y.",
    "袁莉": "Yuan L.",
    "范萍": "Fan P.",
}
AI_COLOR: Final = "#0072B2"
TEAM_COLOR: Final = "#D55E00"
HUMAN_COLOR: Final = "#CC79A7"
HARM_COLOR: Final = "#9B4F96"
GREY: Final = "#6E6E6E"


def apply_style(plt: object) -> None:
    """Use editable fonts, compact type, and clean Nature-compatible axes."""
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "font.size": 6.2,
            "pdf.fonttype": 42,
            "svg.fonttype": "none",
            "axes.linewidth": 0.7,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "xtick.major.width": 0.7,
            "ytick.major.width": 0.7,
        }
    )


def panel_label(axis: Axes, label: str) -> None:
    """Place a Nature-style bold lowercase panel identifier."""
    axis.text(-0.16, 1.04, label, transform=axis.transAxes, fontsize=8, fontweight="bold")


def save_figure(figure: Figure, output_base: Path) -> tuple[Path, Path, Path]:
    """Export a vector publication file plus SVG and high-resolution preview."""
    base = output_base.with_suffix("")
    base.parent.mkdir(parents=True, exist_ok=True)
    paths = tuple(base.with_suffix(suffix) for suffix in (".pdf", ".svg", ".png"))
    figure.savefig(paths[0], bbox_inches="tight")
    figure.savefig(paths[1], bbox_inches="tight")
    figure.savefig(paths[2], dpi=600, bbox_inches="tight")
    return paths
