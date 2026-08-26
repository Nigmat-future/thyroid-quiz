"""Fig08: Paired-case waterfall of consensus errors recovered by ThyroPADA."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.consensus_ai_viz.common import (
    AI,
    MUTED,
    TABLES,
    TEAM,
    ai_ok,
    apply_plot_style,
    doctor_ok,
    ensure_dirs,
    load_cohort,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)

def run() -> dict[str, Any]:
    """Waterfall of consensus-incorrect cases ordered by AI recovery."""
    ensure_dirs()
    cohort = load_cohort()
    team_ok = doctor_ok(cohort.truths, cohort.team)
    a_ok = ai_ok(cohort.truths, cohort.ai)
    miss = np.flatnonzero(~team_ok)
    recovered = miss[a_ok[miss]]
    unrecovered = miss[~a_ok[miss]]

    def sort_key(indices: np.ndarray) -> np.ndarray:
        truth = cohort.truths[indices]
        conf = np.where(truth == 1, cohort.ai[indices], 1.0 - cohort.ai[indices])
        order = np.lexsort((-conf, -truth))
        return indices[order]

    ordered = np.concatenate([sort_key(recovered), sort_key(unrecovered)])

    rows = []
    heights = []
    colors = []
    for rank, index in enumerate(ordered, start=1):
        rescued = bool(a_ok[index])
        malignant = int(cohort.truths[index]) == 1
        height = 1 if rescued else -1
        if rescued and malignant:
            color = AI
        elif rescued and not malignant:
            color = "#E89A9C"
        elif malignant:
            color = "#6E6E6E"
        else:
            color = "#B0B0B0"
        heights.append(height)
        colors.append(color)
        rows.append(
            {
                "rank": rank,
                "question_id": cohort.question_ids[int(index)],
                "truth": int(cohort.truths[index]),
                "consensus": float(cohort.team[index]),
                "ai": float(cohort.ai[index]),
                "rescued_by_ai": int(rescued),
                "difficulty": cohort.difficulty[index],
            }
        )
    write_csv(TABLES / "fig08_waterfall_cases.csv", rows)

    apply_plot_style(plt)
    fig, ax = plt.subplots(figsize=(9.0, 3.6))
    x = np.arange(len(heights))
    ax.bar(x, heights, color=colors, width=1.0, linewidth=0)
    ax.axhline(0, color="#333333", linewidth=0.8)
    ax.set_ylim(-1.35, 1.55)
    ax.set_yticks([-1, 1])
    ax.set_yticklabels(["Not recovered", "Recovered by AI"])
    ax.set_xlabel("Consensus-incorrect cases (ordered)")
    ax.set_title(
        "Waterfall of consensus errors: which ones ThyroPADA recovers",
        loc="left",
        fontsize=9.5,
        fontweight="bold",
    )
    n_miss = int(np.sum(~team_ok))
    n_rec = int(np.sum(~team_ok & a_ok))
    n_mal_miss = int(np.sum(~team_ok & (cohort.truths == 1)))
    n_mal_rec = int(np.sum(~team_ok & a_ok & (cohort.truths == 1)))
    ax.text(
        0.99,
        0.98,
        f"Consensus misses={n_miss}; AI recovers={n_rec}\n"
        f"Malignant misses={n_mal_miss}; recovered={n_mal_rec}",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=6.5,
        color=MUTED,
    )
    from matplotlib.patches import Patch

    ax.legend(
        handles=[
            Patch(facecolor=AI, label="Recovered malignant"),
            Patch(facecolor="#E89A9C", label="Recovered benign"),
            Patch(facecolor="#6E6E6E", label="Unrecovered malignant"),
            Patch(facecolor="#B0B0B0", label="Unrecovered benign"),
        ],
        fontsize=6.2,
        ncol=2,
        loc="lower right",
    )
    fig.text(
        0.01,
        -0.02,
        "Consensus = four-reader majority; abstention (0.5) counted as incorrect. "
        f"All {n_miss} consensus-incorrect cases shown.",
        fontsize=5.8,
        color="#666666",
    )
    paths = save_figure(fig, "fig08_waterfall")
    plt.close(fig)

    write_narrative(
        "fig08_waterfall",
        f"共识错误病例瀑布图显示 ThyroPADA 救回 {n_rec}/{n_miss}，"
        f"其中恶性漏诊救回 {n_mal_rec}/{n_mal_miss}。",
        f"The consensus-error waterfall shows ThyroPADA recovering {n_rec}/{n_miss} misses, "
        f"including {n_mal_rec}/{n_mal_miss} missed malignancies.",
    )
    details = {
        "consensus_misses": n_miss,
        "recovered": n_rec,
        "malignant_recovered": n_mal_rec,
        "figures": [str(p) for p in paths],
    }
    update_manifest("fig08_waterfall", "ok", details)
    return details
