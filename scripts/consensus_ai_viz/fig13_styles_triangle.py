"""Fig13: Individual-reader style triangle with consensus and ThyroPADA anchors."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.consensus_ai_viz.common import (
    AI,
    AI_LABEL,
    EXPERT_NAMES,
    TABLES,
    TEAM,
    TEAM_LABEL,
    apply_plot_style,
    auc_score,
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
    """Sens–spec scatter for four readers, consensus, and ThyroPADA."""
    ensure_dirs()
    cohort = load_cohort()
    rows: list[dict[str, Any]] = []
    for i, name in enumerate(EXPERT_NAMES):
        scores = cohort.experts[:, i]
        metrics = binary_metrics(
            cohort.truths,
            doctor_pred(scores),
            abstained=np.isclose(scores, 0.5),
        )
        rows.append(
            {
                "method": name,
                "kind": "reader",
                "auc": auc_score(cohort.truths, scores),
                "accuracy": metrics["accuracy"],
                "sensitivity": metrics["sensitivity"],
                "specificity": metrics["specificity"],
                "uncertain_rate": float(np.mean(np.isclose(scores, 0.5))),
            }
        )
    team_m = binary_metrics(
        cohort.truths,
        doctor_pred(cohort.team),
        abstained=np.isclose(cohort.team, 0.5),
    )
    rows.append(
        {
            "method": TEAM_LABEL,
            "kind": "consensus",
            "auc": auc_score(cohort.truths, cohort.team),
            "accuracy": team_m["accuracy"],
            "sensitivity": team_m["sensitivity"],
            "specificity": team_m["specificity"],
            "uncertain_rate": float(np.mean(np.isclose(cohort.team, 0.5))),
        }
    )
    ai_m = binary_metrics(cohort.truths, cohort.ai >= 0.5)
    rows.append(
        {
            "method": AI_LABEL,
            "kind": "ai",
            "auc": auc_score(cohort.truths, cohort.ai),
            "accuracy": ai_m["accuracy"],
            "sensitivity": ai_m["sensitivity"],
            "specificity": ai_m["specificity"],
            "uncertain_rate": 0.0,
        }
    )
    write_csv(TABLES / "fig13_styles_triangle.csv", rows)

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.7))

    for row in rows:
        if row["kind"] == "reader":
            axes[0].scatter(
                row["specificity"],
                row["sensitivity"],
                s=46,
                color="#8FAADC",
                zorder=3,
            )
            axes[0].annotate(row["method"], (row["specificity"], row["sensitivity"]), fontsize=6, xytext=(4, 4), textcoords="offset points")
        elif row["kind"] == "consensus":
            axes[0].scatter(row["specificity"], row["sensitivity"], s=70, color=TEAM, marker="s", zorder=4, label=TEAM_LABEL)
        else:
            axes[0].scatter(row["specificity"], row["sensitivity"], s=70, color=AI, marker="D", zorder=4, label=AI_LABEL)
    axes[0].set_xlabel("Specificity")
    axes[0].set_ylabel("Sensitivity")
    axes[0].set_xlim(0.5, 1.0)
    axes[0].set_ylim(0.5, 1.0)
    axes[0].set_title("a  Operating styles", loc="left")
    axes[0].legend(fontsize=6.5, loc="lower left")

    methods = [r["method"] for r in rows]
    aucs = [r["auc"] for r in rows]
    colors = ["#8FAADC" if r["kind"] == "reader" else TEAM if r["kind"] == "consensus" else AI for r in rows]
    x = np.arange(len(rows))
    axes[1].bar(x, aucs, color=colors, width=0.7)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(methods, rotation=25, ha="right")
    axes[1].set_ylabel("AUC")
    axes[1].set_title("b  Discrimination", loc="left")
    axes[1].set_ylim(0.7, 1.0)
    for xpos, value in zip(x, aucs, strict=True):
        if value is not None:
            axes[1].text(xpos, value + 0.005, f"{value:.3f}", ha="center", fontsize=5.8)

    fig.suptitle(
        "Four readers, majority consensus, and ThyroPADA on the same Web-2000 cases",
        fontsize=9.5,
        fontweight="bold",
        y=1.02,
    )
    paths = save_figure(fig, "fig13_styles_triangle")
    plt.close(fig)

    write_narrative(
        "fig13_styles_triangle",
        "四位读者工作点分散，多数共识更偏特异度；ThyroPADA 工作点更偏敏感度，"
        "形成三角对照而非简单均值替代。",
        "Individual readers spread across operating styles; majority consensus leans specificity, "
        "while ThyroPADA leans sensitivity—a triangle, not a simple mean substitute.",
    )
    details = {"figures": [str(p) for p in paths], "n_methods": len(rows)}
    update_manifest("fig13_styles_triangle", "ok", details)
    return details
