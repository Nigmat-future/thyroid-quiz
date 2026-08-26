"""Matplotlib panels for the paired ThyroPADA-versus-physician figure."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes

from scripts.integrated.thyrfig_physician_performance_data import (
    EXPERTS,
    AucStats,
    CaseRecord,
    ScoreRecord,
    auc,
    correct_rate,
    operating_point,
    operating_scores,
    roc_points,
)

AI: Final = "#C44E52"
HUMAN: Final = "#4C72B0"
TEAM: Final = "#8172B2"
MUTED: Final = "#6E6E6E"


def apply_style() -> None:
    """Use editable Chinese-capable fonts and compact publication axes."""
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": [
                "Microsoft YaHei",
                "SimHei",
                "Arial Unicode MS",
                "Arial",
                "DejaVu Sans",
            ],
            "axes.unicode_minus": False,
            "font.size": 7,
            "pdf.fonttype": 42,
            "svg.fonttype": "none",
            "axes.linewidth": 0.75,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
        }
    )


def add_header(figure: plt.Figure) -> None:
    """Add the figure claim and scope statement above the panel grid."""
    figure.text(
        0.02,
        0.975,
        "ThyroPADA 与医生在配对队列中的诊断性能对比",
        fontsize=11,
        fontweight="bold",
        va="top",
    )
    figure.text(
        0.02,
        0.925,
        "总体判别能力、单医生表现、病例难度与固定工作点。",
        fontsize=7.2,
        color=MUTED,
        va="top",
    )


def draw_roc(axis: Axes, scores: Sequence[ScoreRecord], stats: AucStats) -> None:
    """Draw the paired ROC hero comparison for the expert team and AI."""
    truths = tuple(record.truth for record in scores)
    for values, color, label, auc_value, ci in (
        (
            tuple(record.team_score for record in scores),
            TEAM,
            "专家团多数一致",
            stats.team_auc,
            stats.team_ci,
        ),
        (
            tuple(record.ai_score for record in scores),
            AI,
            "ThyroPADA",
            stats.ai_auc,
            stats.ai_ci,
        ),
    ):
        fpr, tpr = roc_points(truths, values)
        axis.plot(
            fpr,
            tpr,
            color=color,
            linewidth=1.5,
            label=f"{label}  AUC={auc_value:.3f} ({ci[0]:.3f}–{ci[1]:.3f})",
        )
    axis.plot((0, 1), (0, 1), color="#B7BDC7", linewidth=0.7, linestyle="--")
    axis.set(
        xlim=(0, 1),
        ylim=(0, 1),
        xlabel="假阳性率",
        ylabel="真阳性率",
        title="配对 ROC 与 AUC",
    )
    axis.legend(loc="lower right", fontsize=5.3)
    axis.text(
        0.04,
        0.57,
        f"ΔAUC = {stats.delta_auc:+.3f}\nDeLong P = {stats.delong_p:.4f}",
        transform=axis.transAxes,
        color=AI,
        fontsize=6.1,
        fontweight="bold",
    )
    _panel(axis, "a")


def draw_individual_auc(axis: Axes, cases: Sequence[CaseRecord], stats: AucStats) -> None:
    """Show the four individual readers against team and AI AUC references."""
    values = []
    for reader in EXPERTS:
        records = tuple(record for record in cases if record.reader == reader)
        values.append(
            auc(
                tuple(record.truth for record in records),
                tuple(record.doctor_score for record in records),
            )
        )
    positions = np.arange(len(EXPERTS))
    axis.scatter(positions, values, s=36, color=HUMAN, zorder=3, label="单医生")
    axis.axhline(
        stats.team_auc,
        color=TEAM,
        linewidth=1.2,
        linestyle="--",
        label="专家团多数一致",
    )
    axis.axhline(stats.ai_auc, color=AI, linewidth=1.5, label="ThyroPADA")
    for position, value in zip(positions, values, strict=True):
        axis.text(
            position,
            value + 0.003,
            f"{value:.3f}",
            ha="center",
            fontsize=5.4,
            color=HUMAN,
        )
    axis.set(
        xticks=positions,
        xticklabels=EXPERTS,
        ylim=(0.84, 0.94),
        ylabel="AUC",
        title="四位医生与 ThyroPADA 的 AUC",
    )
    axis.legend(loc="lower left", fontsize=5.2)
    _panel(axis, "b")


def draw_difficulty_accuracy(axis: Axes, cases: Sequence[CaseRecord]) -> None:
    """Compare strict AI and mean-reader accuracy across difficulty tiers."""
    labels = ("易", "中", "难")
    groups = ("easy", "mid", "hard")
    doctor = [100 * correct_rate(cases, group, doctor=True) for group in groups]
    ai = [100 * correct_rate(cases, group, doctor=False) for group in groups]
    positions = np.arange(len(groups))
    axis.hlines(positions, doctor, ai, color="#C5CBD3", linewidth=1.4)
    axis.scatter(doctor, positions, s=42, color=HUMAN, zorder=3, label="医生均值")
    axis.scatter(ai, positions, s=42, color=AI, zorder=3, label="ThyroPADA")
    for position, value in zip(positions, doctor, strict=True):
        axis.text(
            value - 0.5,
            position - 0.18,
            f"{value:.1f}%",
            ha="right",
            fontsize=5.3,
            color=HUMAN,
        )
    for position, value in zip(positions, ai, strict=True):
        axis.text(
            value + 0.5,
            position + 0.12,
            f"{value:.1f}%",
            fontsize=5.3,
            color=AI,
        )
    axis.set(
        yticks=positions,
        yticklabels=labels,
        xlim=(0, 100),
        xlabel="严格准确率（%）",
        title="按病例难度的直接性能比较",
    )
    axis.legend(loc="lower right", fontsize=5.2)
    _panel(axis, "c")


def draw_operating_points(
    axis: Axes, cases: Sequence[CaseRecord], scores: Sequence[ScoreRecord]
) -> None:
    """Compare sensitivity-specificity operating points at the fixed threshold."""
    for index, reader in enumerate(EXPERTS):
        records = tuple(record for record in cases if record.reader == reader)
        specificity, sensitivity = operating_point(records, doctor=True)
        axis.scatter(
            specificity,
            sensitivity,
            color=HUMAN,
            s=24,
            alpha=0.86,
            label="4 位医生" if index == 0 else None,
        )
    team_specificity, team_sensitivity = operating_scores(scores, team=True)
    ai_specificity, ai_sensitivity = operating_scores(scores, team=False)
    axis.scatter(
        team_specificity,
        team_sensitivity,
        color=TEAM,
        s=46,
        marker="D",
        label="专家团多数一致",
    )
    axis.scatter(
        ai_specificity,
        ai_sensitivity,
        color=AI,
        s=50,
        label="ThyroPADA",
    )
    axis.set(
        xlim=(0.65, 1.01),
        ylim=(0.55, 1.01),
        xlabel="特异度",
        ylabel="灵敏度",
        title="固定工作点（阈值 = 0.5）",
    )
    axis.legend(loc="lower left", fontsize=5.1)
    _panel(axis, "d")


def _panel(axis: Axes, label: str) -> None:
    axis.text(
        -0.16,
        1.07,
        label,
        transform=axis.transAxes,
        fontsize=9,
        fontweight="bold",
    )
