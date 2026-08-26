#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib"]
# ///

# ─── How to run ───
# 1. Install uv (if not installed):
#      curl -LsSf https://astral.sh/uv/install.sh | sh
# 2. Run directly:
#      uv run scripts/plot_ground_truth_distribution.py
# 3. Or run with the project interpreter:
#      python scripts/plot_ground_truth_distribution.py
# ──────────────────
"""Plot the pooled benign/malignant composition of the 2,000 evaluation cases."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import matplotlib as mpl
import matplotlib.pyplot as plt

ROOT: Final = Path(__file__).resolve().parents[1]
SCORES_PATH: Final = ROOT / ".tmp" / "stack_four_ai_scores.csv"
OUT_STEM: Final = ROOT / "output" / "stack_four_nature" / "fig7_ground_truth_distribution"


class GroundTruthDataError(ValueError):
    """Raised when the evaluation CSV does not contain binary ground-truth labels."""


@dataclass(frozen=True, slots=True)
class GroundTruthCounts:
    """Pooled counts for benign and malignant gold-standard labels."""

    benign: int
    malignant: int

    @property
    def total(self) -> int:
        """Return the total number of evaluation cases."""
        return self.benign + self.malignant


def count_ground_truth(path: Path) -> GroundTruthCounts:
    """Read the original binary truth labels and pool them across all cases."""
    benign = 0
    malignant = 0
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row_number, row in enumerate(reader, start=2):
            raw_truth = row.get("truth")
            if raw_truth is None:
                raise GroundTruthDataError(f"Missing truth at CSV row {row_number}")
            try:
                truth = int(raw_truth)
            except ValueError as error:
                raise GroundTruthDataError(
                    f"Non-binary truth {raw_truth!r} at CSV row {row_number}"
                ) from error
            if truth == 0:
                benign += 1
            elif truth == 1:
                malignant += 1
            else:
                raise GroundTruthDataError(
                    f"Non-binary truth {truth!r} at CSV row {row_number}"
                )
    return GroundTruthCounts(benign=benign, malignant=malignant)


def configure_style() -> None:
    """Configure the compact publication-style chart."""
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.size": 7,
            "axes.labelsize": 7,
            "axes.titlesize": 8,
            "xtick.labelsize": 6.5,
            "ytick.labelsize": 6,
            "axes.linewidth": 0.6,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.dpi": 600,
        }
    )


def plot_ground_truth_distribution(counts: GroundTruthCounts, output_stem: Path) -> None:
    """Render and save the pooled ground-truth count chart."""
    configure_style()
    labels = ("Benign", "Malignant")
    values = (counts.benign, counts.malignant)
    colors = ("#8FB4D4", "#C44E52")
    figure, axis = plt.subplots(figsize=(2.7, 2.25))
    bars = axis.bar(labels, values, color=colors, width=0.56, edgecolor="white", linewidth=0.5)
    y_top = max(values) * 1.25
    axis.set_ylim(0, y_top)
    axis.set_ylabel("Cases (n)")
    axis.set_title(
        f"Ground-truth composition (n={counts.total:,})",
        loc="left",
        fontweight="bold",
        pad=6,
    )
    axis.tick_params(direction="out", length=2.5, width=0.6, pad=2)
    for bar, value in zip(bars, values, strict=True):
        percentage = value / counts.total * 100
        axis.text(
            bar.get_x() + bar.get_width() / 2,
            value + y_top * 0.025,
            f"{value:,}\n({percentage:.1f}%)",
            ha="center",
            va="bottom",
            fontsize=6.5,
            color="#1A1A1A",
        )
    figure.text(
        0.02,
        0.01,
        "Original gold standard; centers pooled.",
        fontsize=5,
        color="#8A8A8A",
        ha="left",
    )
    figure.subplots_adjust(left=0.18, right=0.98, top=0.82, bottom=0.20)
    output_stem.parent.mkdir(parents=True, exist_ok=True)
    for suffix in (".png", ".pdf", ".svg", ".tiff"):
        figure.savefig(output_stem.with_suffix(suffix), bbox_inches="tight", facecolor="white")
    plt.close(figure)


def main() -> int:
    """Create the pooled 2,000-case ground-truth chart."""
    counts = count_ground_truth(SCORES_PATH)
    plot_ground_truth_distribution(counts, OUT_STEM)
    print(
        f"saved {OUT_STEM.with_suffix('.png')} | "
        f"benign={counts.benign}, malignant={counts.malignant}, total={counts.total}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
