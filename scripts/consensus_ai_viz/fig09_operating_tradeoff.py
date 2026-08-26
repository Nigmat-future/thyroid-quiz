"""Fig09: Continuous operating-point trade-off for ThyroPADA vs consensus."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.consensus_ai_viz.common import (
    AI,
    ASSISTED,
    TABLES,
    TEAM,
    apply_plot_style,
    binary_metrics,
    doctor_pred,
    ensure_dirs,
    load_cohort,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)


def run() -> dict[str, Any]:
    """Sweep AI thresholds; mark consensus operating point and specificity-matched AI."""
    ensure_dirs()
    cohort = load_cohort()
    team_metrics = binary_metrics(
        cohort.truths,
        doctor_pred(cohort.team),
        abstained=np.isclose(cohort.team, 0.5),
    )
    team_spec = team_metrics["specificity"] or 0.0
    team_sens = team_metrics["sensitivity"] or 0.0

    thresholds = np.unique(np.concatenate(([0.0, 1.0], np.round(cohort.ai, 4))))
    thresholds.sort()
    rows: list[dict[str, Any]] = []
    best_match = None
    best_gap = 1e9
    for thr in thresholds:
        metrics = binary_metrics(cohort.truths, cohort.ai >= thr)
        row = {
            "threshold": float(thr),
            "sensitivity": metrics["sensitivity"],
            "specificity": metrics["specificity"],
            "ppv": metrics["ppv"],
            "npv": metrics["npv"],
            "accuracy": metrics["accuracy"],
            "delta_sens_vs_consensus": (metrics["sensitivity"] or 0) - team_sens,
            "delta_spec_vs_consensus": (metrics["specificity"] or 0) - team_spec,
        }
        rows.append(row)
        if metrics["specificity"] is not None:
            gap = abs(metrics["specificity"] - team_spec)
            if gap < best_gap:
                best_gap = gap
                best_match = row
    write_csv(TABLES / "fig09_operating_tradeoff.csv", rows)

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.6))
    sens = [r["sensitivity"] for r in rows]
    spec = [r["specificity"] for r in rows]
    axes[0].plot(spec, sens, color=AI, linewidth=1.6, label="ThyroPADA threshold path")
    axes[0].scatter([team_spec], [team_sens], color=TEAM, s=42, zorder=3, label="Consensus@>0.5")
    if best_match is not None:
        axes[0].scatter(
            [best_match["specificity"]],
            [best_match["sensitivity"]],
            color=ASSISTED,
            s=42,
            zorder=3,
            marker="D",
            label=f"AI@spec-matched ({best_match['threshold']:.2f})",
        )
    axes[0].plot([0, 1], [0, 1], "--", color="#CCCCCC", linewidth=0.7)
    axes[0].set_xlabel("Specificity")
    axes[0].set_ylabel("Sensitivity")
    axes[0].set_xlim(0, 1)
    axes[0].set_ylim(0, 1)
    axes[0].set_title("a  Operating path", loc="left")
    axes[0].legend(fontsize=6.2, loc="lower left")

    axes[1].plot(
        [r["threshold"] for r in rows],
        [r["delta_sens_vs_consensus"] for r in rows],
        color=AI,
        label="ΔSensitivity",
        linewidth=1.5,
    )
    axes[1].plot(
        [r["threshold"] for r in rows],
        [r["delta_spec_vs_consensus"] for r in rows],
        color=TEAM,
        label="ΔSpecificity",
        linewidth=1.5,
    )
    axes[1].axhline(0, color="#999999", linewidth=0.7)
    axes[1].axvline(0.5, color="#CCCCCC", linestyle="--", linewidth=0.8)
    if best_match is not None:
        axes[1].axvline(best_match["threshold"], color=ASSISTED, linestyle=":", linewidth=1.0)
    axes[1].set_xlabel("ThyroPADA threshold")
    axes[1].set_ylabel("Δ vs consensus")
    axes[1].set_title("b  Trade-off versus consensus", loc="left")
    axes[1].legend(fontsize=6.2)

    fig.suptitle(
        "Operating-point identity: match specificity before claiming sensitivity gains",
        fontsize=9.5,
        fontweight="bold",
        y=1.02,
    )
    paths = save_figure(fig, "fig09_operating_tradeoff")
    plt.close(fig)

    write_narrative(
        "fig09_operating_tradeoff",
        "固定 0.5 工作点不可互换；在特异度对齐后，再比较敏感度增益更公允。",
        "Fixed 0.5 operating points are not interchangeable; sensitivity comparisons are fairer "
        "after matching specificity budgets.",
    )
    details = {
        "team_sensitivity": team_sens,
        "team_specificity": team_spec,
        "spec_matched_threshold": None if best_match is None else best_match["threshold"],
        "figures": [str(p) for p in paths],
    }
    update_manifest("fig09_operating_tradeoff", "ok", details)
    return details
