"""Fig10: Deployment capacity simulation for consensus routing."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.consensus_ai_viz.common import (
    AI,
    ASSISTED,
    MUTED,
    ROUTE_COVERAGE,
    TABLES,
    TEAM,
    apply_low_confidence_route,
    apply_plot_style,
    ensure_dirs,
    load_cohort,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)

DAILY_VOLUMES = (50, 100, 200, 400, 800)
COVERAGES = (0.05, 0.10, 0.25, 0.50, 1.00)


def run() -> dict[str, Any]:
    """Translate routing fractions into daily AI review load and expected net rescues."""
    ensure_dirs()
    cohort = load_cohort()
    n = len(cohort.truths)
    policy_rows = []
    for coverage in COVERAGES:
        if coverage < 1:
            route = apply_low_confidence_route(
                cohort.truths, cohort.team, cohort.ai, cohort.question_ids, coverage
            )
            net_rate = route["net_gain"] / n
            assist_rate = route["coverage"]
            label = f"route_{int(coverage * 100)}%"
        else:
            from scripts.consensus_ai_viz.common import ai_ok, doctor_ok

            rescue = int(np.sum(~doctor_ok(cohort.truths, cohort.team) & ai_ok(cohort.truths, cohort.ai)))
            harm = int(np.sum(doctor_ok(cohort.truths, cohort.team) & ~ai_ok(cohort.truths, cohort.ai)))
            net_rate = (rescue - harm) / n
            assist_rate = 1.0
            label = "AI_all"
        policy_rows.append(
            {
                "policy": label,
                "coverage": coverage,
                "assist_rate": assist_rate,
                "net_correct_rate": net_rate,
            }
        )

    rows: list[dict[str, Any]] = []
    for volume in DAILY_VOLUMES:
        for policy in policy_rows:
            rows.append(
                {
                    "daily_volume": volume,
                    "policy": policy["policy"],
                    "coverage": policy["coverage"],
                    "ai_reviews_per_day": volume * policy["assist_rate"],
                    "expected_net_correct_per_day": volume * policy["net_correct_rate"],
                }
            )
    write_csv(TABLES / "fig10_deployment_capacity.csv", rows)

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.6))
    colors = {
        "route_5%": "#8FAADC",
        "route_10%": ASSISTED,
        "route_25%": "#DD8452",
        "route_50%": "#8172B3",
        "AI_all": AI,
    }
    for policy in policy_rows:
        name = policy["policy"]
        xs = [r["daily_volume"] for r in rows if r["policy"] == name]
        ys = [r["ai_reviews_per_day"] for r in rows if r["policy"] == name]
        axes[0].plot(xs, ys, marker="o", label=name, color=colors.get(name, MUTED), linewidth=1.5)
    axes[0].set_xlabel("Daily case volume")
    axes[0].set_ylabel("AI reviews / day")
    axes[0].set_title("a  Review workload", loc="left")
    axes[0].legend(fontsize=6.0)

    for policy in policy_rows:
        name = policy["policy"]
        xs = [r["daily_volume"] for r in rows if r["policy"] == name]
        ys = [r["expected_net_correct_per_day"] for r in rows if r["policy"] == name]
        axes[1].plot(xs, ys, marker="o", label=name, color=colors.get(name, MUTED), linewidth=1.5)
    axes[1].axhline(0, color="#999999", linewidth=0.7)
    axes[1].set_xlabel("Daily case volume")
    axes[1].set_ylabel("Expected net correct / day")
    axes[1].set_title("b  Expected net benefit", loc="left")
    axes[1].legend(fontsize=6.0)

    # highlight default 10%
    route10 = next(p for p in policy_rows if abs(p["coverage"] - ROUTE_COVERAGE) < 1e-9)
    fig.suptitle(
        "Deployment capacity: narrow consensus routing vs full AI substitution",
        fontsize=9.5,
        fontweight="bold",
        y=1.02,
    )
    fig.text(
        0.01,
        -0.02,
        f"Rates estimated on Web-2000 consensus cohort. Default route 10% assist_rate="
        f"{route10['assist_rate']:.2f}, net_correct_rate={route10['net_correct_rate']:.4f}.",
        fontsize=5.8,
        color="#666666",
    )
    paths = save_figure(fig, "fig10_deployment_capacity")
    plt.close(fig)

    write_narrative(
        "fig10_deployment_capacity",
        "把路由比例翻译成日均 AI 复核量与期望净救回数：专家共识场景更适合窄路由，而非全量替换。",
        "Routing fractions translate into daily AI review load and expected net rescues: "
        "consensus settings favour narrow routing over full substitution.",
    )
    details = {"figures": [str(p) for p in paths], "policies": [p["policy"] for p in policy_rows]}
    update_manifest("fig10_deployment_capacity", "ok", details)
    return details
