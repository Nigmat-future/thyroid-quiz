"""W3: Operating-point parity — threshold-matched AI vs ExpertStack."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.ai_team_enriched.common import (
    TABLES,
    ai_pred,
    apply_plot_style,
    auc_score,
    binary_metrics,
    doctor_pred,
    ensure_dirs,
    load_cohort,
    save_figure,
    update_manifest,
    write_csv,
    write_json,
    write_narrative,
)


def _metrics_at_threshold(truths: np.ndarray, scores: np.ndarray, thr: float) -> dict[str, Any]:
    pred = scores >= thr
    m = binary_metrics(truths, pred)
    m["threshold"] = thr
    m["positive_rate"] = float(np.mean(pred))
    m["auc"] = auc_score(truths, scores)
    return m


def _best_threshold_for_target(
    truths: np.ndarray,
    scores: np.ndarray,
    *,
    target_spec: float | None = None,
    target_sens: float | None = None,
    target_pos_rate: float | None = None,
) -> dict[str, Any]:
    """Scan unique score thresholds; pick closest match then break ties by Youden."""
    thresholds = np.unique(np.concatenate(([0.0], scores, [1.0])))
    # evaluate at midpoints-style: use each score as thr (>=)
    candidates: list[dict[str, Any]] = []
    for thr in thresholds:
        m = _metrics_at_threshold(truths, scores, float(thr))
        sens = m["sensitivity"] or 0.0
        spec = m["specificity"] or 0.0
        pos = m["positive_rate"]
        if target_spec is not None:
            dist = abs(spec - target_spec)
        elif target_sens is not None:
            dist = abs(sens - target_sens)
        else:
            dist = abs(pos - float(target_pos_rate))
        candidates.append({**m, "dist": dist, "youden": sens + spec - 1})
    candidates.sort(key=lambda r: (r["dist"], -r["youden"]))
    return candidates[0]


def run() -> dict[str, Any]:
    """Compare fixed-0.5 AI with specificity-/sensitivity-matched operating points."""
    ensure_dirs()
    cohort = load_cohort()
    team_pred = doctor_pred(cohort.team)
    team_m = binary_metrics(
        cohort.truths, team_pred, abstained=np.isclose(cohort.team, 0.5)
    )
    team_m["threshold"] = 0.5
    team_m["label"] = "ExpertStack@0.5"
    team_m["positive_rate"] = float(np.mean(team_pred))
    team_m["auc"] = auc_score(cohort.truths, cohort.team)

    ai_fixed = _metrics_at_threshold(cohort.truths, cohort.ai, 0.5)
    ai_fixed["label"] = "AI@0.5"

    match_spec = _best_threshold_for_target(
        cohort.truths, cohort.ai, target_spec=float(team_m["specificity"] or 0)
    )
    match_spec["label"] = "AI@spec≈team"

    match_sens = _best_threshold_for_target(
        cohort.truths, cohort.ai, target_sens=float(team_m["sensitivity"] or 0)
    )
    match_sens["label"] = "AI@sens≈team"

    # Youden
    thresholds = np.unique(cohort.ai)
    youden_best = max(
        (_metrics_at_threshold(cohort.truths, cohort.ai, float(thr)) for thr in thresholds),
        key=lambda m: (m["sensitivity"] or 0) + (m["specificity"] or 0),
    )
    youden_best["label"] = "AI@Youden"

    match_prev = _best_threshold_for_target(
        cohort.truths, cohort.ai, target_pos_rate=float(team_m["positive_rate"])
    )
    match_prev["label"] = "AI@prevalence≈team"

    rows = [team_m, ai_fixed, match_spec, match_sens, youden_best, match_prev]
    # normalize keys
    field_rows = []
    for row in rows:
        field_rows.append(
            {
                "label": row["label"],
                "threshold": row.get("threshold"),
                "n": row["n"],
                "accuracy": row["accuracy"],
                "sensitivity": row["sensitivity"],
                "specificity": row["specificity"],
                "ppv": row["ppv"],
                "npv": row["npv"],
                "positive_rate": row.get("positive_rate"),
                "auc": row.get("auc"),
                "dist": row.get("dist"),
            }
        )
    write_csv(TABLES / "operating_point_parity.csv", field_rows)
    write_json(
        TABLES / "operating_point_parity.json",
        {
            "team_specificity": team_m["specificity"],
            "team_sensitivity": team_m["sensitivity"],
            "ai_at_matched_spec": {
                "threshold": match_spec["threshold"],
                "sensitivity": match_spec["sensitivity"],
                "specificity": match_spec["specificity"],
                "accuracy": match_spec["accuracy"],
            },
            "ai_at_matched_sens": {
                "threshold": match_sens["threshold"],
                "sensitivity": match_sens["sensitivity"],
                "specificity": match_sens["specificity"],
                "accuracy": match_sens["accuracy"],
            },
        },
    )

    apply_plot_style(plt)
    fig, ax = plt.subplots(figsize=(5.5, 4.2), constrained_layout=True)
    colors = {
        "ExpertStack@0.5": "#4C72B0",
        "AI@0.5": "#C44E52",
        "AI@spec≈team": "#E69F00",
        "AI@sens≈team": "#009E73",
        "AI@Youden": "#56B4E9",
        "AI@prevalence≈team": "#CC79A7",
    }
    for row in field_rows:
        ax.scatter(
            100 * (row["specificity"] or 0),
            100 * (row["sensitivity"] or 0),
            s=70,
            color=colors.get(row["label"], "gray"),
            label=row["label"],
            zorder=3,
        )
        ax.annotate(
            row["label"],
            (100 * (row["specificity"] or 0), 100 * (row["sensitivity"] or 0)),
            textcoords="offset points",
            xytext=(4, 4),
            fontsize=6.5,
        )
    ax.set_xlabel("Specificity (%)")
    ax.set_ylabel("Sensitivity (%)")
    ax.set_title("Operating-point parity: fixed 0.5 is not interchangeable")
    ax.set_xlim(40, 102)
    ax.set_ylim(40, 102)
    paths = save_figure(fig, "fig_operating_point_parity")
    plt.close(fig)

    zh = (
        f"ExpertStack 固定 0.5 工作点：sens={100*(team_m['sensitivity'] or 0):.1f}%，"
        f"spec={100*(team_m['specificity'] or 0):.1f}%。"
        f"AI@0.5：sens={100*(ai_fixed['sensitivity'] or 0):.1f}%，spec={100*(ai_fixed['specificity'] or 0):.1f}%。"
        f"将 AI 阈值调到接近团队特异度（thr≈{match_spec['threshold']:.3f}）后，"
        f"AI sens={100*(match_spec['sensitivity'] or 0):.1f}%，spec={100*(match_spec['specificity'] or 0):.1f}%。"
        f"固定 0.5 下的「AI 更敏感」不能直接解读为可互换优势；需在匹配特异度预算后再比较。"
    )
    en = (
        f"ExpertStack at 0.5: sens={100*(team_m['sensitivity'] or 0):.1f}%, "
        f"spec={100*(team_m['specificity'] or 0):.1f}%. "
        f"AI@0.5: sens={100*(ai_fixed['sensitivity'] or 0):.1f}%, "
        f"spec={100*(ai_fixed['specificity'] or 0):.1f}%. "
        f"After matching AI specificity to the team (thr≈{match_spec['threshold']:.3f}), "
        f"AI sens={100*(match_spec['sensitivity'] or 0):.1f}%, "
        f"spec={100*(match_spec['specificity'] or 0):.1f}%. "
        f"Higher AI sensitivity at a fixed 0.5 cut-off is not an interchangeable clinical advantage "
        f"until specificity budgets are aligned."
    )
    write_narrative("operating_parity", zh, en)
    details = {
        "team_sens": team_m["sensitivity"],
        "team_spec": team_m["specificity"],
        "ai_fixed_sens": ai_fixed["sensitivity"],
        "ai_matched_spec_sens": match_spec["sensitivity"],
        "ai_matched_spec_thr": match_spec["threshold"],
        "figures": [str(p) for p in paths],
    }
    update_manifest("W3", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
