"""Fig12: Center-stratified small-multiples ROC for consensus vs ThyroPADA."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.consensus_ai_viz.common import (
    AI,
    TABLES,
    TEAM,
    apply_plot_style,
    auc_score,
    ensure_dirs,
    load_cohort,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)

MIN_N = 40
MIN_POS = 5
MIN_NEG = 5


def _roc_points(truths: np.ndarray, scores: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Simple ROC via threshold sweep on unique scores."""
    thresholds = np.unique(np.concatenate(([np.inf], scores, [-np.inf])))
    tpr = []
    fpr = []
    pos = truths == 1
    neg = ~pos
    n_pos = int(np.sum(pos))
    n_neg = int(np.sum(neg))
    for thr in thresholds:
        pred = scores >= thr
        tpr.append(np.sum(pred & pos) / n_pos if n_pos else 0.0)
        fpr.append(np.sum(pred & neg) / n_neg if n_neg else 0.0)
    return np.asarray(fpr), np.asarray(tpr)


def run() -> dict[str, Any]:
    """Small-multiples ROC by source center when cell sizes allow."""
    ensure_dirs()
    cohort = load_cohort()
    centers = np.asarray(cohort.centers, dtype=object)
    unique = sorted({c for c in centers if c})
    rows: list[dict[str, Any]] = []
    eligible: list[str] = []
    for center in unique:
        mask = centers == center
        truths = cohort.truths[mask]
        n = int(np.sum(mask))
        n_pos = int(np.sum(truths == 1))
        n_neg = int(np.sum(truths == 0))
        team_auc = auc_score(truths, cohort.team[mask]) if n_pos and n_neg else None
        ai_auc = auc_score(truths, cohort.ai[mask]) if n_pos and n_neg else None
        row = {
            "center": center,
            "n": n,
            "malignant_n": n_pos,
            "benign_n": n_neg,
            "team_auc": team_auc,
            "ai_auc": ai_auc,
            "delta_auc": None if team_auc is None or ai_auc is None else ai_auc - team_auc,
            "eligible": int(n >= MIN_N and n_pos >= MIN_POS and n_neg >= MIN_NEG),
        }
        rows.append(row)
        if row["eligible"]:
            eligible.append(center)
    # always include overall
    overall_team = auc_score(cohort.truths, cohort.team)
    overall_ai = auc_score(cohort.truths, cohort.ai)
    rows.insert(
        0,
        {
            "center": "ALL",
            "n": len(cohort.truths),
            "malignant_n": int(np.sum(cohort.truths == 1)),
            "benign_n": int(np.sum(cohort.truths == 0)),
            "team_auc": overall_team,
            "ai_auc": overall_ai,
            "delta_auc": None if overall_team is None or overall_ai is None else overall_ai - overall_team,
            "eligible": 1,
        },
    )
    write_csv(TABLES / "fig12_center_auc.csv", rows)

    panels = ["ALL", *eligible[:5]]
    apply_plot_style(plt)
    n_panels = len(panels)
    ncols = min(3, n_panels)
    nrows = int(np.ceil(n_panels / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(3.0 * ncols, 2.8 * nrows), squeeze=False)
    for i, name in enumerate(panels):
        r, c = divmod(i, ncols)
        ax = axes[r][c]
        if name == "ALL":
            mask = np.ones(len(cohort.truths), dtype=bool)
        else:
            mask = centers == name
        fpr_t, tpr_t = _roc_points(cohort.truths[mask], cohort.team[mask])
        fpr_a, tpr_a = _roc_points(cohort.truths[mask], cohort.ai[mask])
        ax.plot(fpr_t, tpr_t, color=TEAM, linewidth=1.4, label="Consensus")
        ax.plot(fpr_a, tpr_a, color=AI, linewidth=1.4, label="ThyroPADA")
        ax.plot([0, 1], [0, 1], "--", color="#CCCCCC", linewidth=0.7)
        meta = next(row for row in rows if row["center"] == name)
        ax.set_title(
            f"{name}\nn={meta['n']}  AUC C={meta['team_auc']:.3f} AI={meta['ai_auc']:.3f}",
            fontsize=6.8,
        )
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        if r == nrows - 1:
            ax.set_xlabel("FPR")
        if c == 0:
            ax.set_ylabel("TPR")
        if i == 0:
            ax.legend(fontsize=5.8, loc="lower right")
    for j in range(len(panels), nrows * ncols):
        r, c = divmod(j, ncols)
        axes[r][c].axis("off")

    fig.suptitle(
        "Center-stratified ROC (eligible centers only; Web-2000 paired consensus)",
        fontsize=9.5,
        fontweight="bold",
        y=1.01,
    )
    fig.text(
        0.01,
        -0.02,
        f"Eligibility: n≥{MIN_N}, ≥{MIN_POS} malignant and ≥{MIN_NEG} benign. "
        "Not pooled with production non-paired cohorts.",
        fontsize=5.8,
        color="#666666",
    )
    paths = save_figure(fig, "fig12_center_roc")
    plt.close(fig)

    write_narrative(
        "fig12_center_roc",
        "在中心样本量足够时，用小 multiples ROC 检查共识 vs AI 优势是否跨中心同向；"
        "不足格中心只进表、不进图。",
        "When center cell sizes allow, small-multiple ROCs check whether consensus-vs-AI "
        "direction is consistent; underpowered centers stay tabular only.",
    )
    details = {
        "eligible_centers": eligible,
        "n_centers_total": len(unique),
        "figures": [str(p) for p in paths],
    }
    update_manifest("fig12_center_roc", "ok", details)
    return details
