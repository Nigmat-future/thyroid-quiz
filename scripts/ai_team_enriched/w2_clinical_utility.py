"""W2: Simple clinical utility (NNT-style and cost-weighted net utility)."""

from __future__ import annotations

from typing import Any

import numpy as np

from scripts.ai_team_enriched.common import (
    EXPERT_STRATEGY,
    TABLES,
    apply_low_confidence_route,
    binary_metrics,
    doctor_ok,
    doctor_pred,
    ai_pred,
    ensure_dirs,
    load_cohort,
    read_csv_dicts,
    update_manifest,
    write_csv,
    write_narrative,
    confusion_delta,
    auc_score,
)


COST_RATIOS = (2, 5, 10)  # rho = cost_FN / cost_FP, pre-specified


def _nnt(assisted_n: float, net_gain: float) -> float | None:
    if assisted_n <= 0 or net_gain <= 0:
        return None
    return assisted_n / net_gain


def run() -> dict[str, Any]:
    """Compute NNT-style and cost-weighted utility for pre-specified team strategies."""
    ensure_dirs()
    cohort = load_cohort()
    base_pred = doctor_pred(cohort.team)
    base_metrics = binary_metrics(cohort.truths, base_pred, abstained=np.isclose(cohort.team, 0.5))
    rows: list[dict[str, Any]] = []

    # From existing strategy CSV (authoritative counts) + recompute cost weights on cohort
    strategies = [
        row
        for row in read_csv_dicts(EXPERT_STRATEGY)
        if row["reader"] == "ExpertStack" and row["stratum"] == "all"
    ]

    # Recompute low-confidence routes for truth-split rescue/harm
    for coverage, name in ((0.10, "low_confidence_10"), (0.25, "low_confidence_25"), (0.50, "low_confidence_50")):
        m = apply_low_confidence_route(
            cohort.truths, cohort.team, cohort.ai, cohort.question_ids, coverage
        )
        new_pred = doctor_pred(cohort.team).copy()
        selected_n = m["assisted_n"]
        # rebuild pred for delta
        from scripts.ai_team_enriched.common import low_confidence_mask

        selected = low_confidence_mask(cohort.team, cohort.question_ids, coverage)
        new_pred = base_pred.copy()
        new_pred[selected] = ai_pred(cohort.ai[selected])
        delta = confusion_delta(cohort.truths, base_pred, new_pred)
        row = {
            "strategy": name,
            "reader": "ExpertStack",
            "assisted_n": m["assisted_n"],
            "coverage": m["coverage"],
            "accuracy": m["accuracy"],
            "sensitivity": m["sensitivity"],
            "specificity": m["specificity"],
            "auc": m["auc"],
            "rescue": m["rescue"],
            "harm": m["harm"],
            "net_gain": m["net_gain"],
            "net_correct_per_100_assisted": 100 * m["net_gain"] / m["assisted_n"] if m["assisted_n"] else None,
            "nnt_assist": _nnt(m["assisted_n"], m["net_gain"]),
            "malignant_rescue": m["malignant_rescue"],
            "benign_harm": m["benign_harm"],
            "benign_rescue": m["benign_rescue"],
            "malignant_harm": m["malignant_harm"],
            "delta_tp": delta["delta_tp"],
            "delta_fp": delta["delta_fp"],
        }
        for rho in COST_RATIOS:
            row[f"U_rho_{rho}"] = rho * delta["delta_tp"] - delta["delta_fp"]
        rows.append(row)

    # baselines and AI reference from strategy file + recompute AI deltas
    ai_pred_full = ai_pred(cohort.ai)
    ai_delta = confusion_delta(cohort.truths, base_pred, ai_pred_full)
    ai_metrics = binary_metrics(cohort.truths, ai_pred_full)
    ai_row = {
        "strategy": "ai_reference",
        "reader": "ExpertStack",
        "assisted_n": len(cohort.truths),
        "coverage": 1.0,
        "accuracy": ai_metrics["accuracy"],
        "sensitivity": ai_metrics["sensitivity"],
        "specificity": ai_metrics["specificity"],
        "auc": auc_score(cohort.truths, cohort.ai),
        "rescue": int(np.sum(~doctor_ok(cohort.truths, cohort.team) & (ai_pred_full == cohort.truths))),
        "harm": int(np.sum(doctor_ok(cohort.truths, cohort.team) & (ai_pred_full != cohort.truths))),
        "net_gain": None,
        "net_correct_per_100_assisted": None,
        "nnt_assist": None,
        "malignant_rescue": int(
            np.sum((cohort.truths == 1) & ~doctor_ok(cohort.truths, cohort.team) & ai_pred_full)
        ),
        "benign_harm": int(
            np.sum((cohort.truths == 0) & doctor_ok(cohort.truths, cohort.team) & ai_pred_full)
        ),
        "benign_rescue": int(
            np.sum(
                (cohort.truths == 0)
                & ~doctor_ok(cohort.truths, cohort.team)
                & ~ai_pred_full
            )
        ),
        "malignant_harm": int(
            np.sum(
                (cohort.truths == 1)
                & doctor_ok(cohort.truths, cohort.team)
                & ~ai_pred_full
            )
        ),
        "delta_tp": ai_delta["delta_tp"],
        "delta_fp": ai_delta["delta_fp"],
    }
    ai_row["net_gain"] = ai_row["rescue"] - ai_row["harm"]
    ai_row["net_correct_per_100_assisted"] = 100 * ai_row["net_gain"] / ai_row["assisted_n"]
    ai_row["nnt_assist"] = _nnt(ai_row["assisted_n"], ai_row["net_gain"]) if ai_row["net_gain"] and ai_row["net_gain"] > 0 else None
    for rho in COST_RATIOS:
        ai_row[f"U_rho_{rho}"] = rho * ai_delta["delta_tp"] - ai_delta["delta_fp"]
    rows.append(ai_row)

    base_row = {
        "strategy": "team_baseline",
        "reader": "ExpertStack",
        "assisted_n": 0,
        "coverage": 0.0,
        "accuracy": base_metrics["accuracy"],
        "sensitivity": base_metrics["sensitivity"],
        "specificity": base_metrics["specificity"],
        "auc": auc_score(cohort.truths, cohort.team),
        "rescue": 0,
        "harm": 0,
        "net_gain": 0,
        "net_correct_per_100_assisted": None,
        "nnt_assist": None,
        "malignant_rescue": 0,
        "benign_harm": 0,
        "benign_rescue": 0,
        "malignant_harm": 0,
        "delta_tp": 0,
        "delta_fp": 0,
    }
    for rho in COST_RATIOS:
        base_row[f"U_rho_{rho}"] = 0
    rows.insert(0, base_row)

    # attach CSV strategy accuracy for cross-check
    by_name = {row["strategy"]: row for row in strategies}
    for row in rows:
        if row["strategy"] in by_name:
            row["csv_accuracy"] = float(by_name[row["strategy"]]["accuracy"])
            row["csv_net_gain"] = by_name[row["strategy"]].get("net_gain", "")

    write_csv(TABLES / "clinical_utility_simple.csv", rows)

    best = next(r for r in rows if r["strategy"] == "low_confidence_10")
    zh = (
        f"预指定最低置信 10% hand-off：辅助 {best['assisted_n']} 例，净正确 +{best['net_gain']} "
        f"（约每 100 辅助例 +{best['net_correct_per_100_assisted']:.1f}），"
        f"NNT≈{best['nnt_assist']:.1f} 例 hand-off 换 1 例净正确；"
        f"其中恶性 rescue={best['malignant_rescue']}，良性 harm={best['benign_harm']}。"
        f"在成本比 ρ=cost_FN/cost_FP∈{{2,5,10}} 下，加权效用 U=ρ·ΔTP−ΔFP 分别为 "
        f"{best['U_rho_2']}, {best['U_rho_5']}, {best['U_rho_10']}。"
        f"全量 AI 替换虽抬高敏感度，但净正确为负，说明效用终点不能只用 AUC。"
    )
    en = (
        f"Pre-specified lowest-confidence 10% hand-off assists {best['assisted_n']} cases with net gain +{best['net_gain']} "
        f"(≈{best['net_correct_per_100_assisted']:.1f} net correct per 100 assisted; NNT≈{best['nnt_assist']:.1f}). "
        f"Malignant rescues={best['malignant_rescue']}, benign harms={best['benign_harm']}. "
        f"For pre-specified cost ratios ρ=cost_FN/cost_FP∈{{2,5,10}}, U=ρ·ΔTP−ΔFP equals "
        f"{best['U_rho_2']}, {best['U_rho_5']}, {best['U_rho_10']}. "
        f"Full AI replacement increases sensitivity but yields negative net correct counts, so utility endpoints must not collapse to AUC alone."
    )
    write_narrative("utility_nnt", zh, en)
    details = {
        "low_confidence_10": {
            "net_gain": best["net_gain"],
            "nnt_assist": best["nnt_assist"],
            "U_rho_5": best["U_rho_5"],
        }
    }
    update_manifest("W2", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
