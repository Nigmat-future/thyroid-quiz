"""W6: Team-size ablation and AI as an additional vote."""

from __future__ import annotations

from itertools import combinations
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.ai_team_enriched.common import (
    EXPERT_NAMES,
    TABLES,
    ai_pred,
    apply_plot_style,
    auc_score,
    binary_metrics,
    doctor_pred,
    ensure_dirs,
    load_cohort,
    majority_score,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)


def _subset_majority(expert_block: np.ndarray) -> np.ndarray:
    """Majority consensus score for each case given a (n, k) expert block."""
    return np.asarray([majority_score(row) for row in expert_block], dtype=float)


def _ai_vote_score(ai: float) -> float:
    """Map AI probability to a five-level-like vote for majority counting."""
    if ai >= 0.7:
        return 1.0 if ai >= 0.85 else 0.7
    if ai <= 0.3:
        return 0.0 if ai <= 0.15 else 0.3
    return 0.5


def _majority_with_ai(
    expert_row: np.ndarray,
    ai: float,
    *,
    tie_break: str,
) -> float:
    """Human subset majority plus AI as an extra vote."""
    votes = list(expert_row) + [_ai_vote_score(ai)]
    score = majority_score(np.asarray(votes, dtype=float))
    # tie_break human_priority: if full set lands uncertain and humans alone were decisive, keep human
    if tie_break == "human_priority":
        human_only = majority_score(expert_row)
        if np.isclose(score, 0.5) and not np.isclose(human_only, 0.5):
            return human_only
        return score
    if tie_break == "ai_priority":
        human_only = majority_score(expert_row)
        if np.isclose(human_only, 0.5):
            return 1.0 if ai >= 0.5 else 0.0
        # if humans decisive but AI disagrees and combined uncertain, follow AI continuous
        if np.isclose(score, 0.5):
            return float(ai)
        return score
    return score


def run() -> dict[str, Any]:
    """Enumerate C(4,k) human teams with and without AI as fifth vote."""
    ensure_dirs()
    cohort = load_cohort()
    rows: list[dict[str, Any]] = []
    for k in (1, 2, 3, 4):
        subsets = list(combinations(range(4), k))
        human_accs = []
        human_ai_hp_accs = []
        human_ai_ap_accs = []
        for subset in subsets:
            block = cohort.experts[:, list(subset)]
            if k == 1:
                human_scores = block[:, 0]
            else:
                human_scores = _subset_majority(block)
            human_pred = doctor_pred(human_scores)
            human_m = binary_metrics(
                cohort.truths, human_pred, abstained=np.isclose(human_scores, 0.5)
            )
            human_accs.append(human_m["accuracy"] or 0)

            hp_scores = np.asarray(
                [
                    _majority_with_ai(block[i], float(cohort.ai[i]), tie_break="human_priority")
                    for i in range(len(cohort.truths))
                ],
                dtype=float,
            )
            ap_scores = np.asarray(
                [
                    _majority_with_ai(block[i], float(cohort.ai[i]), tie_break="ai_priority")
                    for i in range(len(cohort.truths))
                ],
                dtype=float,
            )
            hp_m = binary_metrics(cohort.truths, doctor_pred(hp_scores), abstained=np.isclose(hp_scores, 0.5))
            ap_m = binary_metrics(cohort.truths, doctor_pred(ap_scores), abstained=np.isclose(ap_scores, 0.5))
            human_ai_hp_accs.append(hp_m["accuracy"] or 0)
            human_ai_ap_accs.append(ap_m["accuracy"] or 0)

            members = "+".join(EXPERT_NAMES[i] for i in subset)
            rows.append(
                {
                    "k": k,
                    "subset": members,
                    "mode": "human_only",
                    "accuracy": human_m["accuracy"],
                    "sensitivity": human_m["sensitivity"],
                    "specificity": human_m["specificity"],
                    "auc": auc_score(cohort.truths, human_scores),
                }
            )
            rows.append(
                {
                    "k": k,
                    "subset": members,
                    "mode": "human_plus_ai_human_priority",
                    "accuracy": hp_m["accuracy"],
                    "sensitivity": hp_m["sensitivity"],
                    "specificity": hp_m["specificity"],
                    "auc": auc_score(cohort.truths, hp_scores),
                }
            )
            rows.append(
                {
                    "k": k,
                    "subset": members,
                    "mode": "human_plus_ai_ai_priority",
                    "accuracy": ap_m["accuracy"],
                    "sensitivity": ap_m["sensitivity"],
                    "specificity": ap_m["specificity"],
                    "auc": auc_score(cohort.truths, ap_scores),
                }
            )

        rows.append(
            {
                "k": k,
                "subset": "MEAN_OVER_SUBSETS",
                "mode": "human_only",
                "accuracy": float(np.mean(human_accs)),
                "sensitivity": None,
                "specificity": None,
                "auc": None,
                "accuracy_min": float(np.min(human_accs)),
                "accuracy_max": float(np.max(human_accs)),
            }
        )
        rows.append(
            {
                "k": k,
                "subset": "MEAN_OVER_SUBSETS",
                "mode": "human_plus_ai_human_priority",
                "accuracy": float(np.mean(human_ai_hp_accs)),
                "sensitivity": None,
                "specificity": None,
                "auc": None,
                "accuracy_min": float(np.min(human_ai_hp_accs)),
                "accuracy_max": float(np.max(human_ai_hp_accs)),
            }
        )

    # AI alone reference
    ai_m = binary_metrics(cohort.truths, ai_pred(cohort.ai))
    rows.append(
        {
            "k": 0,
            "subset": "AI_alone",
            "mode": "ai_only",
            "accuracy": ai_m["accuracy"],
            "sensitivity": ai_m["sensitivity"],
            "specificity": ai_m["specificity"],
            "auc": auc_score(cohort.truths, cohort.ai),
        }
    )
    write_csv(TABLES / "team_size_ablation.csv", rows)

    apply_plot_style(plt)
    fig, ax = plt.subplots(figsize=(5.8, 3.6), constrained_layout=True)
    ks = [1, 2, 3, 4]
    human_mean = [
        next(r["accuracy"] for r in rows if r["k"] == k and r["subset"] == "MEAN_OVER_SUBSETS" and r["mode"] == "human_only")
        for k in ks
    ]
    plus_mean = [
        next(
            r["accuracy"]
            for r in rows
            if r["k"] == k
            and r["subset"] == "MEAN_OVER_SUBSETS"
            and r["mode"] == "human_plus_ai_human_priority"
        )
        for k in ks
    ]
    ax.plot(ks, [100 * v for v in human_mean], "o-", color="#4C72B0", label="Human majority (mean over subsets)")
    ax.plot(ks, [100 * v for v in plus_mean], "s-", color="#E69F00", label="Human + AI vote (human-priority ties)")
    ax.axhline(100 * (ai_m["accuracy"] or 0), color="#C44E52", ls="--", label="AI alone @0.5")
    ax.set_xticks(ks)
    ax.set_xlabel("Number of expert readers (k)")
    ax.set_ylabel("Strict accuracy (%)")
    ax.set_title("Team-size ablation: AI as marginal extra vote")
    ax.legend(fontsize=7)
    paths = save_figure(fig, "fig_team_size_vs_ai")
    plt.close(fig)

    zh = (
        f"在四人专家全集上枚举 k=1..4 子集多数：人类 alone 平均准确率随 k 上升 "
        f"({', '.join(f'k={k}:{100*v:.1f}%' for k,v in zip(ks, human_mean, strict=True))})；"
        f"加入 AI 作为额外一票（人类优先破平）后平均准确率为 "
        f"{', '.join(f'k={k}:{100*v:.1f}%' for k,v in zip(ks, plus_mean, strict=True))}。"
        f"AI alone 准确率 {100*(ai_m['accuracy'] or 0):.1f}%。"
        f"解读：AI 更像补第 2–3 读者的边际，而非整体取代四人会诊。"
    )
    en = (
        f"Enumerating k=1..4 expert subsets: mean human-only accuracy rises with k "
        f"({', '.join(f'k={k}:{100*v:.1f}%' for k,v in zip(ks, human_mean, strict=True))}); "
        f"adding AI as an extra vote (human-priority ties) yields "
        f"{', '.join(f'k={k}:{100*v:.1f}%' for k,v in zip(ks, plus_mean, strict=True))}. "
        f"AI alone accuracy is {100*(ai_m['accuracy'] or 0):.1f}%. "
        f"AI behaves more like a marginal second/third reader than a full replacement for four-reader consultation."
    )
    write_narrative("team_size", zh, en)
    details = {
        "human_mean_by_k": dict(zip(ks, human_mean, strict=True)),
        "human_plus_ai_mean_by_k": dict(zip(ks, plus_mean, strict=True)),
        "figures": [str(p) for p in paths],
    }
    update_manifest("W6", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
