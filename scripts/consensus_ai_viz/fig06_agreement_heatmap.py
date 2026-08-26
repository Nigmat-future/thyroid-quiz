"""Fig06: Four-reader agreement heatmap with AI and truth overlays."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import BoundaryNorm, ListedColormap

from scripts.consensus_ai_viz.common import (
    EXPERT_NAMES,
    TABLES,
    ai_ok,
    apply_plot_style,
    doctor_ok,
    ensure_dirs,
    load_cohort,
    refine_consensus,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)

N_CASES = 48
LEVELS = (0.0, 0.3, 0.5, 0.7, 1.0)


def _nearest(score: float) -> float:
    return min(LEVELS, key=lambda value: abs(value - score))


def run() -> dict[str, Any]:
    """Heatmap of conflict/uncertain cases with consensus, AI, and truth."""
    ensure_dirs()
    cohort = load_cohort()
    labels = np.asarray([refine_consensus(row) for row in cohort.experts], dtype=object)
    team_ok = doctor_ok(cohort.truths, cohort.team)
    a_ok = ai_ok(cohort.truths, cohort.ai)

    # Prefer conflict, then uncertain, then disagreement with AI
    priority = np.zeros(len(cohort.truths), dtype=float)
    priority[labels == "conflict"] = 3
    priority[labels == "any_uncertain"] = 2
    priority[(labels == "partial_agreement")] = 1
    priority[~team_ok & a_ok] += 0.5
    priority[team_ok & ~a_ok] += 0.25
    # stable secondary key by |AI-consensus|
    score = priority * 10 + np.abs(cohort.ai - cohort.team)
    order = np.argsort(-score)
    chosen = order[:N_CASES]

    matrix = np.asarray([[_nearest(float(v)) for v in cohort.experts[i]] for i in chosen], dtype=float)
    meta_rows = []
    for rank, index in enumerate(chosen, start=1):
        meta_rows.append(
            {
                "rank": rank,
                "question_id": cohort.question_ids[int(index)],
                "truth": int(cohort.truths[index]),
                "consensus": float(cohort.team[index]),
                "ai": float(cohort.ai[index]),
                "stratum": str(labels[index]),
                "team_correct": int(team_ok[index]),
                "ai_correct": int(a_ok[index]),
                **{EXPERT_NAMES[j]: float(cohort.experts[index, j]) for j in range(4)},
            }
        )
    write_csv(TABLES / "fig06_agreement_heatmap_cases.csv", meta_rows)

    apply_plot_style(plt)
    fig = plt.figure(figsize=(9.2, 6.4))
    gs = fig.add_gridspec(1, 2, width_ratios=(4.2, 1.3), wspace=0.18)
    ax = fig.add_subplot(gs[0, 0])
    ax_side = fig.add_subplot(gs[0, 1], sharey=ax)

    cmap = ListedColormap(["#4C72B0", "#8FAADC", "#DDDDDD", "#E89A9C", "#C44E52"])
    norm = BoundaryNorm([-0.15, 0.15, 0.4, 0.6, 0.85, 1.15], cmap.N)
    im = ax.imshow(matrix, aspect="auto", cmap=cmap, norm=norm, interpolation="nearest")
    ax.set_xticks(range(4))
    ax.set_xticklabels(EXPERT_NAMES, rotation=20, ha="right")
    ax.set_yticks(range(len(chosen)))
    ax.set_yticklabels([cohort.question_ids[i] for i in chosen], fontsize=5.2)
    ax.set_title("a  Four-reader scores (conflict-enriched)", loc="left")
    cbar = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cbar.set_ticks(LEVELS)
    cbar.set_label("FNA score")

    side = np.column_stack(
        [
            cohort.team[chosen],
            cohort.ai[chosen],
            cohort.truths[chosen].astype(float),
        ]
    )
    ax_side.imshow(side, aspect="auto", cmap=cmap, norm=norm, interpolation="nearest")
    ax_side.set_xticks([0, 1, 2])
    ax_side.set_xticklabels(["Consensus", "AI", "Truth"], rotation=20, ha="right")
    ax_side.set_title("b  Overlay", loc="left")
    for i, index in enumerate(chosen):
        mark = ""
        if a_ok[index] and not team_ok[index]:
            mark = "AI+"
        elif team_ok[index] and not a_ok[index]:
            mark = "C+"
        if mark:
            ax_side.text(2.55, i, mark, va="center", fontsize=5.5, color="#333333", clip_on=False)

    fig.suptitle(
        "Where readers disagree: consensus vs ThyroPADA on conflict-enriched cases",
        fontsize=9.5,
        fontweight="bold",
        y=0.98,
    )
    fig.text(
        0.01,
        0.01,
        "Consensus = majority of four readers. AI+ = ThyroPADA only correct; C+ = consensus only correct.",
        fontsize=5.8,
        color="#666666",
    )
    paths = save_figure(fig, "fig06_agreement_heatmap")
    plt.close(fig)

    write_narrative(
        "fig06_agreement_heatmap",
        "在冲突/不确定富集病例上，四人意见热图叠加共识与 AI，直接展示“共识破裂区才该辅助”。",
        "On conflict/uncertain-enriched cases, the four-reader heatmap with consensus and AI overlays "
        "shows where assistance is most plausible.",
    )
    details = {"n_cases": len(chosen), "figures": [str(p) for p in paths]}
    update_manifest("fig06_agreement_heatmap", "ok", details)
    return details
