"""Fig05: Feedback-exclusion sensitivity forest for consensus vs AI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.consensus_ai_viz.common import (
    AI,
    ROOT,
    ROUTE_COVERAGE,
    TABLES,
    TEAM,
    ai_ok,
    apply_low_confidence_route,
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

FEEDBACK_IDS = ROOT / ".tmp" / "feedback_question_ids.json"


def _pack(name: str, mask: np.ndarray, cohort) -> dict[str, Any]:
    truths = cohort.truths[mask]
    team = cohort.team[mask]
    ai = cohort.ai[mask]
    qids = tuple(qid for qid, keep in zip(cohort.question_ids, mask, strict=True) if keep)
    team_m = binary_metrics(truths, doctor_pred(team), abstained=np.isclose(team, 0.5))
    ai_m = binary_metrics(truths, ai >= 0.5)
    route = apply_low_confidence_route(truths, team, ai, qids, ROUTE_COVERAGE)
    return {
        "subset": name,
        "n": int(np.sum(mask)),
        "malignant_n": int(np.sum(truths == 1)),
        "team_auc": auc_score(truths, team),
        "ai_auc": auc_score(truths, ai),
        "delta_auc": (auc_score(truths, ai) or 0) - (auc_score(truths, team) or 0),
        "team_acc": team_m["accuracy"],
        "ai_acc": ai_m["accuracy"],
        "route_net_gain": route["net_gain"],
        "route_acc": route["accuracy"],
        "team_correct": int(np.sum(doctor_ok(truths, team))),
        "ai_correct": int(np.sum(ai_ok(truths, ai))),
    }


def run() -> dict[str, Any]:
    """Compare full cohort vs excluding image-feedback question IDs."""
    ensure_dirs()
    cohort = load_cohort()
    feedback_set: set[str] = set()
    if FEEDBACK_IDS.exists():
        payload = json.loads(Path(FEEDBACK_IDS).read_text(encoding="utf-8"))
        if isinstance(payload, list):
            feedback_set = {str(x) for x in payload}
        elif isinstance(payload, dict):
            for key in ("question_ids", "ids", "feedback_question_ids"):
                if key in payload and isinstance(payload[key], list):
                    feedback_set = {str(x) for x in payload[key]}
                    break

    feedback_mask = np.asarray([qid in feedback_set for qid in cohort.question_ids], dtype=bool)
    rows = [
        _pack("all", np.ones(len(cohort.truths), dtype=bool), cohort),
        _pack("exclude_feedback", ~feedback_mask, cohort),
    ]
    if feedback_mask.any():
        rows.append(_pack("feedback_only", feedback_mask, cohort))
    write_csv(TABLES / "fig05_feedback_sensitivity.csv", rows)

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.5))
    y = np.arange(len(rows))[::-1]
    labels = [row["subset"] for row in rows][::-1]
    delta = [row["delta_auc"] for row in rows][::-1]
    net = [row["route_net_gain"] for row in rows][::-1]

    axes[0].hlines(y, 0, delta, color=AI, linewidth=2)
    axes[0].plot(delta, y, "o", color=AI, markersize=7)
    axes[0].axvline(0, color="#999999", linewidth=0.8)
    axes[0].set_yticks(y)
    axes[0].set_yticklabels(labels)
    axes[0].set_xlabel("ΔAUC (ThyroPADA − Consensus)")
    axes[0].set_title("a  Discrimination sensitivity", loc="left")

    axes[1].barh(y, net, color=TEAM, height=0.55)
    axes[1].axvline(0, color="#999999", linewidth=0.8)
    axes[1].set_yticks(y)
    axes[1].set_yticklabels(labels)
    axes[1].set_xlabel(f"Route {int(ROUTE_COVERAGE * 100)}% net gain")
    axes[1].set_title("b  Assistance net-gain sensitivity", loc="left")

    fig.suptitle(
        "Feedback-exclusion sensitivity for consensus versus ThyroPADA",
        fontsize=9.5,
        fontweight="bold",
        y=1.02,
    )
    fig.text(
        0.01,
        -0.02,
        f"Feedback IDs loaded: {len(feedback_set)}. Consensus = four-reader majority.",
        fontsize=5.8,
        color="#666666",
    )
    paths = save_figure(fig, "fig05_feedback_sensitivity")
    plt.close(fig)

    write_narrative(
        "fig05_feedback_sensitivity",
        "排除图像反馈病例后，共识与 AI 的 ΔAUC 与 10% 路由净收益应保持同向，"
        "以证明主结论不依赖反馈子集。",
        "Excluding image-feedback cases should preserve the direction of ΔAUC and 10% routing "
        "net gain, showing the main claim is not feedback-driven.",
    )
    details = {
        "feedback_ids": len(feedback_set),
        "feedback_in_cohort": int(feedback_mask.sum()),
        "figures": [str(p) for p in paths],
    }
    update_manifest("fig05_feedback_sensitivity", "ok", details)
    return details
