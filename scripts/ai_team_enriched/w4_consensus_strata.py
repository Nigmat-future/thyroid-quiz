"""W4: Consensus-strength strata and where AI second opinions help."""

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
    apply_low_confidence_route,
    apply_plot_style,
    auc_score,
    binary_metrics,
    doctor_ok,
    doctor_pred,
    ensure_dirs,
    load_cohort,
    refine_consensus,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)


def run() -> dict[str, Any]:
    """Stratify Web-2000 by four-reader consensus strength."""
    ensure_dirs()
    cohort = load_cohort()
    labels = [refine_consensus(row) for row in cohort.experts]
    t_ok = doctor_ok(cohort.truths, cohort.team)
    a_ok = ai_ok(cohort.truths, cohort.ai)

    case_rows = []
    for i, qid in enumerate(cohort.question_ids):
        q = (
            "both"
            if t_ok[i] and a_ok[i]
            else "team_only"
            if t_ok[i]
            else "ai_only"
            if a_ok[i]
            else "neither"
        )
        case_rows.append(
            {
                "question_id": qid,
                "truth": int(cohort.truths[i]),
                "consensus": labels[i],
                "difficulty": cohort.difficulty[i],
                "quadrant": q,
                "team_score": float(cohort.team[i]),
                "ai_score": float(cohort.ai[i]),
            }
        )
    write_csv(TABLES / "consensus_case_labels.csv", case_rows)

    summary: list[dict[str, Any]] = []
    for stratum in ("all", "solid_consensus", "partial_agreement", "any_uncertain", "conflict"):
        idx = (
            np.arange(len(labels))
            if stratum == "all"
            else np.asarray([i for i, lab in enumerate(labels) if lab == stratum], dtype=int)
        )
        if len(idx) == 0:
            continue
        truths = cohort.truths[idx]
        team = cohort.team[idx]
        ai = cohort.ai[idx]
        qids = tuple(cohort.question_ids[i] for i in idx)
        team_m = binary_metrics(truths, doctor_pred(team), abstained=np.isclose(team, 0.5))
        ai_m = binary_metrics(truths, ai >= 0.5)
        counts = Counter(case_rows[i]["quadrant"] for i in idx)
        route = apply_low_confidence_route(truths, team, ai, qids, 0.10)
        summary.append(
            {
                "stratum": stratum,
                "n": int(len(idx)),
                "malignant_n": int(np.sum(truths == 1)),
                "team_accuracy": team_m["accuracy"],
                "team_sensitivity": team_m["sensitivity"],
                "team_specificity": team_m["specificity"],
                "team_auc": auc_score(truths, team),
                "ai_accuracy": ai_m["accuracy"],
                "ai_sensitivity": ai_m["sensitivity"],
                "ai_specificity": ai_m["specificity"],
                "ai_auc": auc_score(truths, ai),
                "both": counts.get("both", 0),
                "team_only": counts.get("team_only", 0),
                "ai_only": counts.get("ai_only", 0),
                "neither": counts.get("neither", 0),
                "low_conf_10_net_gain": route["net_gain"],
                "low_conf_10_accuracy": route["accuracy"],
                "low_conf_10_malignant_rescue": route["malignant_rescue"],
                "low_conf_10_benign_harm": route["benign_harm"],
            }
        )
    write_csv(TABLES / "consensus_strata_metrics.csv", summary)

    apply_plot_style(plt)
    plot_rows = [r for r in summary if r["stratum"] != "all"]
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.3), constrained_layout=True)
    names = [r["stratum"] for r in plot_rows]
    x = np.arange(len(names))
    axes[0].bar(x - 0.18, [100 * (r["team_accuracy"] or 0) for r in plot_rows], 0.36, color="#4C72B0", label="Team")
    axes[0].bar(x + 0.18, [100 * (r["ai_accuracy"] or 0) for r in plot_rows], 0.36, color="#C44E52", label="AI")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(names, rotation=15)
    axes[0].set_ylabel("Strict accuracy (%)")
    axes[0].set_title("Accuracy by consensus stratum")
    axes[0].legend(fontsize=7)

    axes[1].bar(x - 0.18, [r["ai_only"] for r in plot_rows], 0.36, color="#C44E52", label="AI-only correct")
    axes[1].bar(x + 0.18, [r["team_only"] for r in plot_rows], 0.36, color="#4C72B0", label="Team-only correct")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(names, rotation=15)
    axes[1].set_ylabel("Discordant correct counts")
    axes[1].set_title("AI value concentrates when consensus breaks")
    axes[1].legend(fontsize=7)
    fig.suptitle("W4 Consensus strength defines where second opinions belong", fontsize=9)
    paths = save_figure(fig, "fig_consensus_ai_value")
    plt.close(fig)

    solid = next(r for r in summary if r["stratum"] == "solid_consensus")
    unc = next(r for r in summary if r["stratum"] == "any_uncertain")
    conflict = next((r for r in summary if r["stratum"] == "conflict"), None)
    partial = next(r for r in summary if r["stratum"] == "partial_agreement")
    zh = (
        f"预指定共识分层：坚实一致 solid_consensus n={solid['n']} 时团队准确率 "
        f"{100*(solid['team_accuracy'] or 0):.1f}% 远高于 AI {100*(solid['ai_accuracy'] or 0):.1f}%；"
        f"存在不确定 any_uncertain n={unc['n']} 时 AI-only {unc['ai_only']}、team-only {unc['team_only']}，"
        f"low_conf_10 净增益 {unc['low_conf_10_net_gain']}；"
        f"同侧部分不一致 partial n={partial['n']} 时 low_conf_10 净增益 {partial['low_conf_10_net_gain']}；"
        f"真冲突 conflict n={conflict['n'] if conflict else 0} 极少。"
        f"结论：专家坚实一致时 AI 几乎不应插手；不确定与同侧不完全一致区才是第二意见主战场。"
    )
    en = (
        f"Pre-specified consensus strata: on solid_consensus (n={solid['n']}) team accuracy "
        f"{100*(solid['team_accuracy'] or 0):.1f}% far exceeds AI {100*(solid['ai_accuracy'] or 0):.1f}%; "
        f"on any_uncertain (n={unc['n']}) AI-only={unc['ai_only']}, team-only={unc['team_only']}, "
        f"low_conf_10 net gain={unc['low_conf_10_net_gain']}; "
        f"on partial_agreement (n={partial['n']}) low_conf_10 net={partial['low_conf_10_net_gain']}; "
        f"true directional conflict is rare (n={conflict['n'] if conflict else 0}). "
        f"AI should rarely override solid consensus; second opinions belong where uncertainty or incomplete agreement remains."
    )
    write_narrative("consensus", zh, en)
    details = {
        "counts": {r["stratum"]: r["n"] for r in summary},
        "figures": [str(p) for p in paths],
    }
    update_manifest("W4", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
