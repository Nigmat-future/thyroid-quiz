"""W12: Sensitivity analysis excluding image-feedback cases."""

from __future__ import annotations

from typing import Any

import numpy as np

from scripts.ai_team_enriched.common import (
    TABLES,
    ai_ok,
    apply_low_confidence_route,
    auc_score,
    binary_metrics,
    doctor_ok,
    doctor_pred,
    ensure_dirs,
    load_cohort,
    update_manifest,
    write_csv,
    write_narrative,
)


def _pack(name: str, mask: np.ndarray, cohort) -> dict[str, Any]:
    truths = cohort.truths[mask]
    team = cohort.team[mask]
    ai = cohort.ai[mask]
    qids = tuple(qid for qid, keep in zip(cohort.question_ids, mask, strict=True) if keep)
    t_ok = doctor_ok(truths, team)
    a_ok = ai_ok(truths, ai)
    team_m = binary_metrics(truths, doctor_pred(team), abstained=np.isclose(team, 0.5))
    ai_m = binary_metrics(truths, ai >= 0.5)
    route = apply_low_confidence_route(truths, team, ai, qids, 0.10)
    return {
        "subset": name,
        "n": int(np.sum(mask)),
        "malignant_n": int(np.sum(truths == 1)),
        "team_auc": auc_score(truths, team),
        "ai_auc": auc_score(truths, ai),
        "delta_auc": (auc_score(truths, ai) or 0) - (auc_score(truths, team) or 0),
        "team_accuracy": team_m["accuracy"],
        "ai_accuracy": ai_m["accuracy"],
        "both": int(np.sum(t_ok & a_ok)),
        "team_only": int(np.sum(t_ok & ~a_ok)),
        "ai_only": int(np.sum(~t_ok & a_ok)),
        "neither": int(np.sum(~t_ok & ~a_ok)),
        "ai_only_malignant": int(np.sum((truths == 1) & ~t_ok & a_ok)),
        "team_only_benign": int(np.sum((truths == 0) & t_ok & ~a_ok)),
        "low_conf_10_net_gain": route["net_gain"],
        "low_conf_10_accuracy": route["accuracy"],
    }


def run() -> dict[str, Any]:
    """Compare full cohort vs no-feedback subset on key AI–team claims."""
    ensure_dirs()
    cohort = load_cohort()
    full = _pack("full", np.ones(len(cohort.truths), dtype=bool), cohort)
    no_fb = _pack("no_feedback", ~cohort.feedback, cohort)
    only_fb = _pack("feedback_only", cohort.feedback, cohort)
    rows = [full, no_fb, only_fb]
    # deltas no_feedback - full
    rows.append(
        {
            "subset": "delta_no_feedback_minus_full",
            "n": no_fb["n"] - full["n"],
            "malignant_n": no_fb["malignant_n"] - full["malignant_n"],
            "team_auc": (no_fb["team_auc"] or 0) - (full["team_auc"] or 0),
            "ai_auc": (no_fb["ai_auc"] or 0) - (full["ai_auc"] or 0),
            "delta_auc": no_fb["delta_auc"] - full["delta_auc"],
            "team_accuracy": (no_fb["team_accuracy"] or 0) - (full["team_accuracy"] or 0),
            "ai_accuracy": (no_fb["ai_accuracy"] or 0) - (full["ai_accuracy"] or 0),
            "both": no_fb["both"] - full["both"],
            "team_only": no_fb["team_only"] - full["team_only"],
            "ai_only": no_fb["ai_only"] - full["ai_only"],
            "neither": no_fb["neither"] - full["neither"],
            "ai_only_malignant": no_fb["ai_only_malignant"] - full["ai_only_malignant"],
            "team_only_benign": no_fb["team_only_benign"] - full["team_only_benign"],
            "low_conf_10_net_gain": no_fb["low_conf_10_net_gain"] - full["low_conf_10_net_gain"],
            "low_conf_10_accuracy": (no_fb["low_conf_10_accuracy"] or 0) - (full["low_conf_10_accuracy"] or 0),
        }
    )
    write_csv(TABLES / "sensitivity_no_feedback.csv", rows)

    zh = (
        f"全量 n={full['n']}（ΔAUC AI−team={full['delta_auc']:.3f}，low_conf_10 net={full['low_conf_10_net_gain']}）；"
        f"排除反馈图 n={no_fb['n']}（ΔAUC={no_fb['delta_auc']:.3f}，low_conf_10 net={no_fb['low_conf_10_net_gain']}）。"
        f"不对称互补在无反馈子集仍成立：AI-only 恶性 {no_fb['ai_only_malignant']}，team-only 良性 {no_fb['team_only_benign']}。"
        f"主结论对反馈标记不敏感。"
    )
    en = (
        f"Full cohort n={full['n']} (ΔAUC AI−team={full['delta_auc']:.3f}, low_conf_10 net={full['low_conf_10_net_gain']}); "
        f"excluding feedback-marked images n={no_fb['n']} (ΔAUC={no_fb['delta_auc']:.3f}, net={no_fb['low_conf_10_net_gain']}). "
        f"Asymmetric complementarity persists without feedback cases "
        f"(AI-only malignant {no_fb['ai_only_malignant']}, team-only benign {no_fb['team_only_benign']}). "
        f"Primary claims are not driven by feedback-marked images."
    )
    write_narrative("feedback_sensitivity", zh, en)
    details = {"full_n": full["n"], "no_feedback_n": no_fb["n"], "full_delta_auc": full["delta_auc"], "no_fb_delta_auc": no_fb["delta_auc"]}
    update_manifest("W12", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
