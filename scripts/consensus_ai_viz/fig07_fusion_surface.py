"""Fig07: Continuous fusion-weight sweep for consensus and ThyroPADA."""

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
    ai_ok,
    apply_plot_style,
    auc_score,
    binary_metrics,
    doctor_ok,
    doctor_pred,
    ensure_dirs,
    load_cohort,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)


def run() -> dict[str, Any]:
    """Sweep fused score = α·consensus + (1-α)·AI."""
    ensure_dirs()
    cohort = load_cohort()
    alphas = np.linspace(0.0, 1.0, 21)
    team_ok = doctor_ok(cohort.truths, cohort.team)
    a_ok = ai_ok(cohort.truths, cohort.ai)
    rows: list[dict[str, Any]] = []
    for alpha in alphas:
        fused = alpha * cohort.team + (1.0 - alpha) * cohort.ai
        pred = fused >= 0.5
        metrics = binary_metrics(cohort.truths, pred)
        # relative to pure consensus correctness for net-like view
        fused_ok = pred == cohort.truths
        rescue = int(np.sum(~team_ok & fused_ok))
        harm = int(np.sum(team_ok & ~fused_ok))
        rows.append(
            {
                "alpha_consensus": float(alpha),
                "auc": auc_score(cohort.truths, fused),
                "accuracy": metrics["accuracy"],
                "sensitivity": metrics["sensitivity"],
                "specificity": metrics["specificity"],
                "rescue_vs_consensus": rescue,
                "harm_vs_consensus": harm,
                "net_vs_consensus": rescue - harm,
            }
        )
    write_csv(TABLES / "fig07_fusion_surface.csv", rows)

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.6))
    xs = [r["alpha_consensus"] for r in rows]
    axes[0].plot(xs, [r["auc"] for r in rows], color=AI, label="AUC", linewidth=1.8)
    axes[0].plot(xs, [r["accuracy"] for r in rows], color=TEAM, label="Accuracy@0.5", linewidth=1.8)
    axes[0].axvline(0.0, color=AI, linestyle="--", linewidth=0.8, alpha=0.7)
    axes[0].axvline(1.0, color=TEAM, linestyle="--", linewidth=0.8, alpha=0.7)
    axes[0].set_xlabel("α (weight on consensus)")
    axes[0].set_ylabel("Metric")
    axes[0].set_title("a  Discrimination / accuracy vs α", loc="left")
    axes[0].legend(fontsize=6.5)

    axes[1].plot(xs, [r["net_vs_consensus"] for r in rows], color=ASSISTED, linewidth=1.8)
    axes[1].axhline(0, color="#999999", linewidth=0.7)
    axes[1].fill_between(
        xs,
        [r["net_vs_consensus"] for r in rows],
        0,
        where=[(r["net_vs_consensus"] or 0) >= 0 for r in rows],
        color=ASSISTED,
        alpha=0.2,
    )
    axes[1].set_xlabel("α (weight on consensus)")
    axes[1].set_ylabel("Net correct vs pure consensus")
    axes[1].set_title("b  Net correctness versus consensus", loc="left")

    # mark pure ends
    team_auc = auc_score(cohort.truths, cohort.team)
    ai_auc = auc_score(cohort.truths, cohort.ai)
    fig.suptitle(
        f"Score fusion sweep: Consensus AUC={team_auc:.3f}, ThyroPADA AUC={ai_auc:.3f}",
        fontsize=9.5,
        fontweight="bold",
        y=1.02,
    )
    fig.text(
        0.01,
        -0.02,
        "Fused score = α·Consensus + (1−α)·ThyroPADA. Consensus = four-reader majority. "
        f"AI-only correct={int(np.sum(~team_ok & a_ok))}, consensus-only={int(np.sum(team_ok & ~a_ok))}.",
        fontsize=5.8,
        color="#666666",
    )
    paths = save_figure(fig, "fig07_fusion_surface")
    plt.close(fig)

    best = max(rows, key=lambda r: (r["accuracy"] is not None, r["accuracy"] or -1))
    write_narrative(
        "fig07_fusion_surface",
        f"连续融合权重扫描显示，高 AUC 的中间 α 未必提高严格准确率；"
        f"本队列准确率峰值约在 α={best['alpha_consensus']:.2f}。",
        f"A continuous fusion sweep shows that intermediate α values can raise AUC without "
        f"improving strict accuracy; accuracy peaks near α={best['alpha_consensus']:.2f}.",
    )
    details = {"best_alpha_accuracy": best["alpha_consensus"], "figures": [str(p) for p in paths]}
    update_manifest("fig07_fusion_surface", "ok", details)
    return details
