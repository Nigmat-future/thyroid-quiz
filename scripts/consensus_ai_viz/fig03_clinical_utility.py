"""Fig03: Clinical utility curves (NNT and cost-weighted net utility)."""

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
    ai_pred,
    apply_low_confidence_route,
    apply_plot_style,
    binary_metrics,
    confusion_delta,
    doctor_pred,
    ensure_dirs,
    load_cohort,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)

COST_RATIOS = (2, 5, 10)


def _nnt(assisted_n: float, net_gain: float) -> float | None:
    if assisted_n <= 0 or net_gain <= 0:
        return None
    return assisted_n / net_gain


def run() -> dict[str, Any]:
    """Plot NNT and cost-weighted utilities for consensus routing policies."""
    ensure_dirs()
    cohort = load_cohort()
    base_pred = doctor_pred(cohort.team)
    rows: list[dict[str, Any]] = []

    for coverage, name, color in (
        (0.10, "route_10%", ASSISTED),
        (0.25, "route_25%", "#DD8452"),
        (0.50, "route_50%", "#8172B3"),
        (1.00, "AI_all", AI),
    ):
        if coverage < 1:
            route = apply_low_confidence_route(
                cohort.truths, cohort.team, cohort.ai, cohort.question_ids, coverage
            )
            new_pred = route["new_pred"]
            assisted_n = route["assisted_n"]
            rescue = route["rescue"]
            harm = route["harm"]
            net_gain = route["net_gain"]
            metrics = binary_metrics(cohort.truths, new_pred, abstained=np.isclose(cohort.team, 0.5) & ~route["selected"])
        else:
            new_pred = ai_pred(cohort.ai)
            assisted_n = len(cohort.truths)
            from scripts.consensus_ai_viz.common import ai_ok, doctor_ok

            rescue = int(np.sum(~doctor_ok(cohort.truths, cohort.team) & ai_ok(cohort.truths, cohort.ai)))
            harm = int(np.sum(doctor_ok(cohort.truths, cohort.team) & ~ai_ok(cohort.truths, cohort.ai)))
            net_gain = rescue - harm
            metrics = binary_metrics(cohort.truths, new_pred)
        delta = confusion_delta(cohort.truths, base_pred, new_pred)
        row = {
            "strategy": name,
            "color": color,
            "coverage": coverage,
            "assisted_n": assisted_n,
            "rescue": rescue,
            "harm": harm,
            "net_gain": net_gain,
            "nnt_assist": _nnt(assisted_n, net_gain),
            "accuracy": metrics["accuracy"],
            "sensitivity": metrics["sensitivity"],
            "specificity": metrics["specificity"],
            "delta_tp": delta["delta_tp"],
            "delta_fp": delta["delta_fp"],
        }
        for rho in COST_RATIOS:
            row[f"U_rho_{rho}"] = rho * delta["delta_tp"] - delta["delta_fp"]
        rows.append(row)

    baseline = binary_metrics(cohort.truths, base_pred, abstained=np.isclose(cohort.team, 0.5))
    rows.insert(
        0,
        {
            "strategy": "consensus_baseline",
            "color": TEAM,
            "coverage": 0.0,
            "assisted_n": 0,
            "rescue": 0,
            "harm": 0,
            "net_gain": 0,
            "nnt_assist": None,
            "accuracy": baseline["accuracy"],
            "sensitivity": baseline["sensitivity"],
            "specificity": baseline["specificity"],
            "delta_tp": 0,
            "delta_fp": 0,
            **{f"U_rho_{rho}": 0 for rho in COST_RATIOS},
        },
    )
    write_csv(TABLES / "fig03_clinical_utility.csv", rows)

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.6))
    labels = [row["strategy"] for row in rows]
    x = np.arange(len(rows))

    nnts = [row["nnt_assist"] if row["nnt_assist"] is not None else np.nan for row in rows]
    colors = [row["color"] for row in rows]
    axes[0].bar(x, nnts, color=colors, width=0.7)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(labels, rotation=20, ha="right")
    axes[0].set_ylabel("NNT (assisted cases per net correct)")
    axes[0].set_title("a  Assistance NNT", loc="left")
    for xpos, value in zip(x, nnts, strict=True):
        if np.isfinite(value):
            axes[0].text(xpos, value + 0.4, f"{value:.1f}", ha="center", fontsize=6.5)

    for rho, marker in zip(COST_RATIOS, ("o", "s", "^"), strict=True):
        axes[1].plot(
            x,
            [row[f"U_rho_{rho}"] for row in rows],
            marker=marker,
            label=f"ρ={rho} (FN:FP)",
            linewidth=1.4,
        )
    axes[1].axhline(0, color="#999999", linewidth=0.7)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(labels, rotation=20, ha="right")
    axes[1].set_ylabel("Net utility = ρ·ΔTP − ΔFP")
    axes[1].set_title("b  Cost-weighted utility", loc="left")
    axes[1].legend(fontsize=6.5, loc="best")

    fig.suptitle(
        "Clinical utility of consensus→ThyroPADA routing (Web-2000)",
        fontsize=9.5,
        fontweight="bold",
        y=1.02,
    )
    paths = save_figure(fig, "fig03_clinical_utility")
    plt.close(fig)

    write_narrative(
        "fig03_clinical_utility",
        "以共识为基线，窄路由（约 10%）通常给出更优的 NNT 与成本加权净效用；"
        "全量替换 AI 并不必然提高净效用。",
        "Against a consensus baseline, narrow routing (~10%) typically yields better NNT and "
        "cost-weighted utility than replacing all cases with AI.",
    )
    details = {"rows": len(rows), "figures": [str(p) for p in paths]}
    update_manifest("fig03_clinical_utility", "ok", details)
    return details
