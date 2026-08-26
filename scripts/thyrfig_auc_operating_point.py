"""Replace the complementarity mosaic with an AUC-led operating-point narrative.

The mosaic counts discordant cases at one arbitrary pair of thresholds, which invites the
mistaken reading that the Expert Team out-performs ThyroPADA. This figure states the
comparison the way it is actually defined: a threshold-free ROC comparison, the operative
high-specificity region where both decision rules actually sit, and the demonstration that
the mosaic is a single vertical slice through a threshold sweep whose sign is not a
property of diagnostic ability.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes

from scripts.integrated.thyrfig_common import (
    AI_COLOR,
    GREY,
    TEAM_COLOR,
    apply_style,
    panel_label,
    save_figure,
)

AI_THRESHOLD: Final = 0.5
TEAM_CUTOFF: Final = 0.5
TEAM_RULE_LEVEL: Final = 0.7
MATCHED_THRESHOLD: Final = 0.988
SWEEP_RANGE: Final = (0.10, 0.995)
SCALE_CUTS: Final = (1.0, 0.5, 0.3)


def render_auc_operating_point(
    case_path: Path, auc_path: Path, output_base: Path
) -> tuple[Path, Path, Path]:
    """Render the paired ROC, the operative region and the discordance threshold sweep."""
    truths, team, ai = _load_cases(case_path)
    stats = json.loads(auc_path.read_text(encoding="utf-8"))
    apply_style(plt)
    figure, axes = plt.subplots(1, 3, figsize=(7.2, 2.85))
    figure.subplots_adjust(left=0.062, right=0.988, bottom=0.20, top=0.80, wspace=0.34)
    _draw_roc(axes[0], truths, team, ai, stats)
    _draw_operative_region(axes[1], truths, team, ai)
    _draw_threshold_sweep(axes[2], truths, team, ai)
    figure.text(
        0.062,
        0.935,
        "Discrimination is threshold-free; the discordance mosaic is not",
        fontsize=8.0,
        fontweight="bold",
    )
    figure.text(
        0.062,
        0.875,
        "ThyroPADA and the Expert Team discriminate comparably; the reported 373-versus-262 "
        "split reflects where each rule sits on its own curve.",
        fontsize=5.6,
        color=GREY,
    )
    figure.text(
        0.006,
        0.018,
        "Paired Web-2000 cohort (n = 2,000; malignant = 472). Expert Team = modal five-point "
        "answer of four readers; a team answer of 'uncertain' is scored as not malignant and as "
        "an incorrect call. ThyroPADA scores are continuous probabilities; all counts are "
        "strict, over all 2,000 cases.",
        fontsize=4.9,
        color=GREY,
    )
    paths = save_figure(figure, output_base)
    plt.close(figure)
    return paths


def _load_cases(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Load the paired truth, Expert Team and ThyroPADA scores for one cohort."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = tuple(csv.DictReader(handle))
    truths = np.asarray([int(row["truth"]) for row in rows], dtype=int)
    team = np.asarray([float(row["expert_stack_oof"]) for row in rows], dtype=float)
    ai = np.asarray([float(row["ai_bal_p1"]) for row in rows], dtype=float)
    return truths, team, ai


def _roc(truths: np.ndarray, scores: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return the ROC coordinates, anchored at (0, 0) and (1, 1)."""
    order = np.argsort(-scores, kind="mergesort")
    ranked = truths[order]
    tps = np.cumsum(ranked)
    fps = np.cumsum(1 - ranked)
    distinct = np.append(scores[order][1:] != scores[order][:-1], True)
    n_pos = int(np.sum(truths == 1))
    n_neg = int(len(truths) - n_pos)
    fpr = np.concatenate(([0.0], fps[distinct] / n_neg, [1.0]))
    tpr = np.concatenate(([0.0], tps[distinct] / n_pos, [1.0]))
    return fpr, tpr


def _operating_point(
    truths: np.ndarray, scores: np.ndarray, threshold: float
) -> tuple[float, float]:
    """Return (1 - specificity, sensitivity) for one explicit decision threshold."""
    predicted = scores >= threshold
    n_pos = int(np.sum(truths == 1))
    n_neg = int(len(truths) - n_pos)
    return (
        float(np.sum(predicted & (truths == 0)) / n_neg),
        float(np.sum(predicted & (truths == 1)) / n_pos),
    )


def _decision_marker(axis: Axes, point: tuple[float, float], colour: str) -> None:
    """Draw one modality's actual clinical decision point."""
    axis.plot(
        *point,
        marker="D",
        markersize=5.0,
        color=colour,
        zorder=6,
        markeredgecolor="white",
        markeredgewidth=0.7,
    )


def _draw_roc(
    axis: Axes,
    truths: np.ndarray,
    team: np.ndarray,
    ai: np.ndarray,
    stats: Mapping[str, Any],
) -> None:
    """Show the full paired ROC comparison with both AUCs and their difference."""
    ai_fpr, ai_tpr = _roc(truths, ai)
    team_fpr, team_tpr = _roc(truths, team)
    axis.plot((0, 1), (0, 1), color="#C4C4C4", linewidth=0.6, linestyle=(0, (3, 3)), zorder=1)
    axis.plot(team_fpr, team_tpr, color=TEAM_COLOR, linewidth=1.4, zorder=3, label="Expert Team")
    axis.plot(ai_fpr, ai_tpr, color=AI_COLOR, linewidth=1.4, zorder=3, label="ThyroPADA")
    _decision_marker(axis, _operating_point(truths, team, TEAM_RULE_LEVEL), TEAM_COLOR)
    _decision_marker(axis, _operating_point(truths, ai, AI_THRESHOLD), AI_COLOR)
    delta = stats["difference"]
    axis.text(
        0.235,
        0.055,
        "AUC  ThyroPADA   {:.3f} ({:.3f}–{:.3f})\n"
        "AUC  Expert Team  {:.3f} ({:.3f}–{:.3f})\n"
        "ΔAUC  {:+.3f} ({:+.3f} to {:+.3f})\n"
        "DeLong P = {:.3f}".format(
            stats["thyropada"]["auc"],
            *stats["thyropada"]["auc_ci95_bootstrap"],
            stats["expert_stack"]["auc"],
            *stats["expert_stack"]["auc_ci95_bootstrap"],
            delta["auc_thyropada_minus_expert_stack"],
            *delta["auc_ci95_bootstrap"],
            stats["delong"]["p_value"],
        ),
        fontsize=5.0,
        linespacing=1.5,
    )
    axis.text(
        0.28,
        0.575,
        "Diamonds mark each modality's\nown clinical decision rule",
        fontsize=5.0,
        color=GREY,
        linespacing=1.4,
    )
    axis.set(
        xlim=(-0.02, 1.02),
        ylim=(-0.02, 1.02),
        xlabel="1 − specificity",
        ylabel="Sensitivity",
        xticks=np.linspace(0, 1, 6),
        yticks=np.linspace(0, 1, 6),
    )
    axis.set_aspect("equal")
    axis.legend(loc="upper left", bbox_to_anchor=(0.28, 0.50), fontsize=5.6, handlelength=1.6)
    axis.set_title("Threshold-free comparison", loc="left", fontsize=6.0, color=GREY, pad=4)
    panel_label(axis, "e")


def _draw_operative_region(
    axis: Axes, truths: np.ndarray, team: np.ndarray, ai: np.ndarray
) -> None:
    """Zoom on the high-specificity region where both decision rules actually operate."""
    ai_fpr, ai_tpr = _roc(truths, ai)
    team_fpr, team_tpr = _roc(truths, team)
    grid = np.linspace(0.0, 0.30, 601)
    ai_curve = np.interp(grid, ai_fpr, ai_tpr)
    team_curve = np.interp(grid, team_fpr, team_tpr)
    axis.fill_between(
        grid,
        ai_curve,
        team_curve,
        where=team_curve > ai_curve,
        color=TEAM_COLOR,
        alpha=0.13,
        linewidth=0,
        zorder=2,
    )
    axis.plot(team_fpr, team_tpr, color=TEAM_COLOR, linewidth=1.4, zorder=3)
    axis.plot(ai_fpr, ai_tpr, color=AI_COLOR, linewidth=1.4, zorder=3)
    for level in SCALE_CUTS:
        axis.plot(
            *_operating_point(truths, team, level),
            marker="o",
            markersize=2.8,
            color=TEAM_COLOR,
            zorder=5,
        )
    team_point = _operating_point(truths, team, TEAM_RULE_LEVEL)
    ai_point = _operating_point(truths, ai, AI_THRESHOLD)
    axis.annotate(
        "",
        xy=ai_point,
        xytext=team_point,
        arrowprops={
            "arrowstyle": "-|>",
            "color": GREY,
            "linewidth": 0.8,
            "linestyle": (0, (2.5, 2)),
            "shrinkA": 6,
            "shrinkB": 6,
            "connectionstyle": "arc3,rad=-0.48",
        },
        zorder=4,
    )
    _decision_marker(axis, team_point, TEAM_COLOR)
    _decision_marker(axis, ai_point, AI_COLOR)
    axis.annotate(
        "Expert Team rule\n≥ likely malignant\nSens 45.8%  Spec 98.9%",
        team_point,
        textcoords="offset points",
        xytext=(7, -13),
        fontsize=4.9,
        color=TEAM_COLOR,
        linespacing=1.35,
    )
    axis.text(
        0.296,
        0.996,
        "ThyroPADA at 0.5\nSens 88.3%  Spec 74.9%",
        ha="right",
        va="top",
        fontsize=4.9,
        color=AI_COLOR,
        linespacing=1.35,
    )
    axis.text(
        0.296,
        0.325,
        "shaded: Expert Team\nabove ThyroPADA",
        ha="right",
        fontsize=4.8,
        color=TEAM_COLOR,
        linespacing=1.4,
    )
    axis.text(
        0.135,
        0.430,
        "the mosaic compares\nthese two points, not\nthe two curves",
        fontsize=5.0,
        color=GREY,
        style="italic",
        linespacing=1.4,
    )
    axis.set(
        xlim=(0, 0.30),
        ylim=(0.30, 1.0),
        xlabel="1 − specificity",
        ylabel="Sensitivity",
        xticks=(0, 0.1, 0.2, 0.3),
        yticks=(0.4, 0.6, 0.8, 1.0),
    )
    axis.set_title(
        "Operative region (specificity ≥ 70%)", loc="left", fontsize=6.0, color=GREY, pad=4
    )
    panel_label(axis, "f")


def _draw_threshold_sweep(
    axis: Axes, truths: np.ndarray, team: np.ndarray, ai: np.ndarray
) -> None:
    """Show discordant-case counts as a function of the ThyroPADA decision threshold."""
    team_ok = ~np.isclose(team, TEAM_CUTOFF) & ((team > TEAM_CUTOFF) == (truths == 1))
    grid = np.linspace(*SWEEP_RANGE, 449)
    team_only = np.asarray(
        [int(np.sum(team_ok & ~((ai >= t) == (truths == 1)))) for t in grid], dtype=int
    )
    ai_only = np.asarray(
        [int(np.sum(~team_ok & ((ai >= t) == (truths == 1)))) for t in grid], dtype=int
    )
    for mask, colour in ((team_only >= ai_only, TEAM_COLOR), (ai_only > team_only, AI_COLOR)):
        axis.fill_between(
            grid, team_only, ai_only, where=mask, color=colour, alpha=0.11, linewidth=0
        )
    axis.plot(grid, team_only, color=TEAM_COLOR, linewidth=1.4, label="Expert Team only")
    axis.plot(grid, ai_only, color=AI_COLOR, linewidth=1.4, label="ThyroPADA only")
    crossing = float(grid[int(np.argmin(np.abs(team_only - ai_only)))])
    axis.axvline(crossing, color=GREY, linewidth=0.6, linestyle=(0, (2, 2)), zorder=1)
    axis.annotate(
        "counts equal\nat {:.2f}".format(crossing),
        (crossing, 730),
        textcoords="offset points",
        xytext=(4, 0),
        va="top",
        fontsize=5.0,
        color=GREY,
        linespacing=1.35,
    )
    for threshold, note, colour, offset, align, above in (
        (AI_THRESHOLD, "reported mosaic\n373 vs 262", TEAM_COLOR, (5, 9), "left", True),
        (MATCHED_THRESHOLD, "at matched specificity\n107 vs 179", AI_COLOR, (-4, -4), "right", False),
    ):
        index = int(np.argmin(np.abs(grid - threshold)))
        span = (min(ai_only[index], team_only[index]), max(ai_only[index], team_only[index]))
        axis.plot(
            (threshold, threshold),
            span,
            color=colour,
            linewidth=0.9,
            linestyle=(0, (1.5, 1.5)),
            zorder=4,
        )
        axis.plot(
            (threshold, threshold),
            span,
            marker="o",
            markersize=2.6,
            color=colour,
            linestyle="none",
            zorder=5,
        )
        axis.annotate(
            note,
            (threshold, span[1] if above else span[0]),
            textcoords="offset points",
            xytext=offset,
            ha=align,
            va="bottom" if above else "top",
            fontsize=5.0,
            color=colour,
            fontweight="bold",
            linespacing=1.35,
        )
    axis.set(
        xlim=SWEEP_RANGE,
        ylim=(0, 830),
        xlabel="ThyroPADA decision threshold",
        ylabel="Discordant cases (n)",
        xticks=(0.2, 0.4, 0.6, 0.8, 1.0),
    )
    axis.legend(loc="lower left", bbox_to_anchor=(-0.012, -0.025), fontsize=5.4, handlelength=1.4)
    axis.set_title("The mosaic is one slice of this sweep", loc="left", fontsize=6.0, color=GREY, pad=4)
    panel_label(axis, "g")


def main() -> int:
    """Render the replacement panels into the integrated output directory."""
    root = Path(__file__).resolve().parents[1]
    paths = render_auc_operating_point(
        root / "output" / "integrated" / "expert_stack_case_level.csv",
        root / "output" / "integrated" / "thyropada_vs_expert_stack_auc.json",
        root / "output" / "integrated" / "figure_auc_operating_point",
    )
    for path in paths:
        print("[ok] {}".format(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
