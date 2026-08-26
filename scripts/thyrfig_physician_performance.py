#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy"]
# ///
# ─── How to run ───
# uv run scripts/thyrfig_physician_performance.py --out-dir \
#     output/pub/thyropada_vs_physician_performance_zh
"""Render a paired ThyroPADA-versus-physician diagnostic-performance figure."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.integrated.thyrfig_physician_performance_data import (
    load_cases,
    load_scores,
    load_stats,
)
from scripts.integrated.thyrfig_physician_performance_panels import (
    add_header,
    apply_style,
    draw_difficulty_accuracy,
    draw_individual_auc,
    draw_operating_points,
    draw_roc,
)

ROOT: Final = Path(__file__).resolve().parents[1]
DEFAULT_SCORES: Final = ROOT / "output" / "integrated" / "expert_stack_oof_scores.csv"
DEFAULT_CASES: Final = ROOT / "output" / "integrated" / "ai_doctor_case_level_lift.csv"
DEFAULT_STATS: Final = ROOT / "output" / "integrated" / "thyropada_vs_expert_stack_auc.json"
MUTED: Final = "#6E6E6E"


@dataclass(frozen=True, slots=True)
class PerformanceMetrics:
    """Summary values rendered into the publication figure."""

    cohort_size: int
    malignant_count: int
    ai_auc: float
    team_auc: float


@dataclass(frozen=True, slots=True)
class FigureExports:
    """Generated figure files and the core paired-comparison metrics."""

    metrics: PerformanceMetrics
    pdf_path: Path
    exports: tuple[Path, ...]


@dataclass(frozen=True, slots=True)
class FigureOutputExistsError(FileExistsError):
    """Raised before an existing publication artifact would be overwritten."""

    path: Path

    def __str__(self) -> str:
        return f"refusing to overwrite existing figure output: {self.path}"


def render_paired_performance_figure(
    scores_path: Path, cases_path: Path, stats_path: Path, output_base: Path
) -> FigureExports:
    """Create one Chinese figure from paired Web-2000 expert and AI results."""
    exports = _export_paths(output_base)
    _require_new_outputs(exports)
    scores = load_scores(scores_path)
    cases = load_cases(cases_path)
    stats = load_stats(stats_path)
    apply_style()
    figure = plt.figure(figsize=(7.205, 5.1))
    grid = figure.add_gridspec(
        2, 2, left=0.08, right=0.985, bottom=0.12, top=0.81, wspace=0.31, hspace=0.48
    )
    add_header(figure)
    draw_roc(figure.add_subplot(grid[0, 0]), scores, stats)
    draw_individual_auc(figure.add_subplot(grid[0, 1]), cases, stats)
    draw_difficulty_accuracy(figure.add_subplot(grid[1, 0]), cases)
    draw_operating_points(figure.add_subplot(grid[1, 1]), cases, scores)
    figure.text(
        0.02,
        0.028,
        f"Web-2000 配对队列（n = {len(scores):,}；恶性 = {stats.malignant_count:,}）。"
        "医生 0.5 分计为弃权且不计入严格准确率；AUC 区间为分层配对自助法。",
        color=MUTED,
        fontsize=5.4,
    )
    for path in exports[:4]:
        save_args = {"bbox_inches": "tight"}
        if path.suffix in {".png", ".tiff"}:
            save_args["dpi"] = 600
        figure.savefig(path, **save_args)
    plt.close(figure)
    metrics = PerformanceMetrics(len(scores), stats.malignant_count, stats.ai_auc, stats.team_auc)
    exports[4].write_text(
        json.dumps(
            {
                "cohort": "Web-2000 paired",
                "n": metrics.cohort_size,
                "malignant": metrics.malignant_count,
                "thyropada_auc": metrics.ai_auc,
                "expert_stack_auc": metrics.team_auc,
                "delta_auc": stats.delta_auc,
                "delong_two_sided_p": stats.delong_p,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return FigureExports(metrics, exports[0], exports)


def _export_paths(output_base: Path) -> tuple[Path, Path, Path, Path, Path]:
    base = output_base.with_suffix("")
    return tuple(
        base.with_suffix(suffix) for suffix in (".pdf", ".svg", ".png", ".tiff", ".summary.json")
    )


def _require_new_outputs(paths: Sequence[Path]) -> None:
    existing = next((path for path in paths if path.exists()), None)
    if existing is not None:
        raise FigureOutputExistsError(existing)
    paths[0].parent.mkdir(parents=True, exist_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    output_base = args.out_dir / "figure_thyropada_vs_physician_performance_zh"
    result = render_paired_performance_figure(
        DEFAULT_SCORES, DEFAULT_CASES, DEFAULT_STATS, output_base
    )
    print(f"[ok] {result.pdf_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
