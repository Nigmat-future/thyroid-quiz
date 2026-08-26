"""W7: Profile cases where both ExpertStack and AI are wrong."""

from __future__ import annotations

from collections import Counter
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.ai_team_enriched.common import (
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
    write_json,
    write_narrative,
)


def run() -> dict[str, Any]:
    """List and summarize irreducible (both-wrong) cases."""
    ensure_dirs()
    cohort = load_cohort()
    t_ok = doctor_ok(cohort.truths, cohort.team)
    a_ok = ai_ok(cohort.truths, cohort.ai)
    both_wrong = ~t_ok & ~a_ok
    cases = []
    for i in np.where(both_wrong)[0]:
        cases.append(
            {
                "question_id": cohort.question_ids[i],
                "truth": int(cohort.truths[i]),
                "team_score": float(cohort.team[i]),
                "ai_score": float(cohort.ai[i]),
                "difficulty": cohort.difficulty[i],
                "center": cohort.centers[i],
                "feedback": int(cohort.feedback[i]),
                "consensus": refine_consensus(cohort.experts[i]),
                "expert_spread": float(np.std(cohort.experts[i])),
                "mean_abs_conf": float(np.mean(np.abs(cohort.experts[i] - 0.5))),
            }
        )
    write_csv(TABLES / "both_wrong_case_list.csv", cases)
    summary = {
        "n": len(cases),
        "malignant_n": sum(1 for c in cases if c["truth"] == 1),
        "benign_n": sum(1 for c in cases if c["truth"] == 0),
        "by_difficulty": dict(Counter(c["difficulty"] for c in cases)),
        "by_center": dict(Counter(c["center"] or "unknown" for c in cases)),
        "feedback_n": sum(c["feedback"] for c in cases),
        "by_consensus": dict(Counter(c["consensus"] for c in cases)),
        "ai_score_mean": float(np.mean([c["ai_score"] for c in cases])) if cases else None,
        "team_score_mean": float(np.mean([c["team_score"] for c in cases])) if cases else None,
        "note": "Descriptive only; n is small and not for causal claims.",
    }
    write_json(TABLES / "both_wrong_summary.json", summary)

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 3.2), constrained_layout=True)
    if cases:
        diff_counts = Counter(c["difficulty"] for c in cases)
        axes[0].bar(list(diff_counts.keys()), list(diff_counts.values()), color="#6E6E6E")
        axes[0].set_title(f"Both-wrong by difficulty (n={len(cases)})")
        axes[0].set_ylabel("Cases")
        truths = [c["truth"] for c in cases]
        axes[1].bar(["Benign", "Malignant"], [truths.count(0), truths.count(1)], color=["#4C72B0", "#C44E52"])
        axes[1].set_title("Both-wrong by truth")
    fig.suptitle("W7 Shared failures: descriptive irreducible set", fontsize=9)
    paths = save_figure(fig, "fig_both_wrong_profile")
    plt.close(fig)

    zh = (
        f"ExpertStack 与 AI 同时错误共 {summary['n']} 例（恶性 {summary['malignant_n']}，良性 {summary['benign_n']}），"
        f"难度分布 {summary['by_difficulty']}，反馈图 {summary['feedback_n']} 例。"
        f"该集合提示存在当前人机协议下的难例边界，AI 不是万能第二读者；样本小，仅作描述。"
    )
    en = (
        f"ExpertStack and AI are both wrong on {summary['n']} cases "
        f"({summary['malignant_n']} malignant, {summary['benign_n']} benign); "
        f"difficulty {summary['by_difficulty']}, feedback-marked {summary['feedback_n']}. "
        f"This descriptive set marks an irreducible hard boundary under the present human–AI protocol; "
        f"AI is not a universal second reader (small n)."
    )
    write_narrative("irreducible", zh, en)
    details = {**summary, "figures": [str(p) for p in paths]}
    update_manifest("W7", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
