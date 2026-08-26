"""Fig11: Both-wrong profile / UpSet-style co-occurrence of failure contexts."""

from __future__ import annotations

from collections import Counter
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
    refine_consensus,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)


def run() -> dict[str, Any]:
    """Profile cases where both consensus and ThyroPADA are wrong."""
    ensure_dirs()
    cohort = load_cohort()
    both_wrong = ~doctor_ok(cohort.truths, cohort.team) & ~ai_ok(cohort.truths, cohort.ai)
    idx = np.flatnonzero(both_wrong)
    strata = [refine_consensus(cohort.experts[i]) for i in idx]
    difficulties = [cohort.difficulty[i] for i in idx]
    truths = cohort.truths[idx]

    rows = []
    for i in idx:
        rows.append(
            {
                "question_id": cohort.question_ids[int(i)],
                "truth": int(cohort.truths[i]),
                "consensus": float(cohort.team[i]),
                "ai": float(cohort.ai[i]),
                "difficulty": cohort.difficulty[i],
                "stratum": refine_consensus(cohort.experts[i]),
                "center": cohort.centers[i],
            }
        )
    write_csv(TABLES / "fig11_both_wrong_cases.csv", rows)

    # UpSet-like combinations of {malignant, hard, conflict}
    combo_counts: Counter[str] = Counter()
    for i in idx:
        flags = []
        if cohort.truths[i] == 1:
            flags.append("malignant")
        if cohort.difficulty[i] == "hard":
            flags.append("hard")
        if refine_consensus(cohort.experts[i]) == "conflict":
            flags.append("conflict")
        key = "+".join(flags) if flags else "other"
        combo_counts[key] += 1

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 3, figsize=(9.2, 3.4))

    # truth split
    mal = int(np.sum(truths == 1))
    ben = int(np.sum(truths == 0))
    axes[0].bar(["Benign", "Malignant"], [ben, mal], color=[TEAM, AI], width=0.65)
    axes[0].set_title("a  By truth", loc="left")
    axes[0].set_ylabel("Both-wrong n")
    for x, v in enumerate([ben, mal]):
        axes[0].text(x, v + 0.3, str(v), ha="center", fontsize=7)

    # difficulty
    diff_order = ("easy", "mid", "hard")
    diff_counts = [difficulties.count(d) for d in diff_order]
    axes[1].bar(diff_order, diff_counts, color=["#8FAADC", "#DD8452", "#C44E52"], width=0.65)
    axes[1].set_title("b  By difficulty", loc="left")
    for x, v in enumerate(diff_counts):
        axes[1].text(x, v + 0.3, str(v), ha="center", fontsize=7)

    # combo bars
    combo_items = sorted(combo_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    labels = [k for k, _ in combo_items]
    values = [v for _, v in combo_items]
    axes[2].barh(range(len(labels)), values, color=MUTED)
    axes[2].set_yticks(range(len(labels)))
    axes[2].set_yticklabels(labels, fontsize=6.2)
    axes[2].invert_yaxis()
    axes[2].set_title("c  Context combinations", loc="left")
    axes[2].set_xlabel("n")

    fig.suptitle(
        f"Both-wrong profile (n={len(idx)}): shared failure contexts",
        fontsize=9.5,
        fontweight="bold",
        y=1.03,
    )
    fig.text(
        0.01,
        -0.04,
        "Descriptive only. Consensus = four-reader majority; abstention counted incorrect.",
        fontsize=5.8,
        color="#666666",
    )
    paths = save_figure(fig, "fig11_both_wrong_profile")
    plt.close(fig)

    write_narrative(
        "fig11_both_wrong_profile",
        f"双方皆错共 {len(idx)} 例，按真相/难度/冲突组合描述失败上下文，不作因果外推。",
        f"Both methods are wrong on {len(idx)} cases; truth/difficulty/conflict combinations "
        "are descriptive only and not causal.",
    )
    details = {"n_both_wrong": len(idx), "figures": [str(p) for p in paths]}
    update_manifest("fig11_both_wrong_profile", "ok", details)
    return details
