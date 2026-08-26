"""Fig02: Routing Sankey / alluvial for low-confidence consensus assistance."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon

from scripts.consensus_ai_viz.common import (
    AI,
    ASSISTED,
    MUTED,
    ROUTE_COVERAGE,
    TABLES,
    TEAM,
    apply_low_confidence_route,
    apply_plot_style,
    doctor_ok,
    ensure_dirs,
    load_cohort,
    save_figure,
    update_manifest,
    write_csv,
    write_json,
    write_narrative,
)


def _box(ax, x: float, y: float, w: float, h: float, color: str, label: str, n: int) -> None:
    ax.add_patch(
        FancyBboxPatch(
            (x, y),
            w,
            max(h, 0.06),
            boxstyle="round,pad=0.008,rounding_size=0.015",
            linewidth=0.8,
            edgecolor="#333333",
            facecolor=color,
            alpha=0.9,
        )
    )
    ax.text(
        x + w / 2,
        y + max(h, 0.06) / 2 + 0.012,
        label,
        ha="center",
        va="center",
        fontsize=6.8,
        color="white",
        fontweight="bold",
    )
    ax.text(
        x + w / 2,
        y + max(h, 0.06) / 2 - 0.018,
        f"n={n}",
        ha="center",
        va="center",
        fontsize=6.2,
        color="white",
    )


def _flow(
    ax,
    x0: float,
    y0: float,
    h0: float,
    x1: float,
    y1: float,
    h1: float,
    color: str,
    alpha: float = 0.28,
) -> None:
    if h0 <= 0 or h1 <= 0:
        return
    ax.add_patch(
        Polygon(
            [(x0, y0), (x0, y0 + h0), (x1, y1 + h1), (x1, y1)],
            closed=True,
            facecolor=color,
            edgecolor="none",
            alpha=alpha,
        )
    )


def run() -> dict[str, Any]:
    """Render consensus → route → outcome alluvial counts."""
    ensure_dirs()
    cohort = load_cohort()
    route = apply_low_confidence_route(
        cohort.truths, cohort.team, cohort.ai, cohort.question_ids, ROUTE_COVERAGE
    )
    selected = route["selected"]
    base_ok = doctor_ok(cohort.truths, cohort.team)
    new_ok = route["new_ok"]

    kept = ~selected
    rescue = selected & ~base_ok & new_ok
    harm = selected & base_ok & ~new_ok
    unchanged_ok = selected & base_ok & new_ok
    unchanged_wrong = selected & ~base_ok & ~new_ok

    counts = {
        "total": int(len(cohort.truths)),
        "kept_consensus": int(kept.sum()),
        "routed_to_ai": int(selected.sum()),
        "kept_correct": int((kept & base_ok).sum()),
        "kept_incorrect": int((kept & ~base_ok).sum()),
        "rescue": int(rescue.sum()),
        "harm": int(harm.sum()),
        "routed_unchanged_correct": int(unchanged_ok.sum()),
        "routed_unchanged_incorrect": int(unchanged_wrong.sum()),
        "net_gain": int(route["net_gain"]),
        "coverage": float(route["coverage"]),
    }
    write_json(TABLES / "fig02_route_sankey_counts.json", counts)
    write_csv(
        TABLES / "fig02_route_sankey_counts.csv",
        [{"metric": key, "value": value} for key, value in counts.items()],
    )

    apply_plot_style(plt)
    fig, ax = plt.subplots(figsize=(9.0, 4.8))
    ax.set_xlim(0, 1.05)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.set_title(
        f"Selective routing of lowest-confidence {int(ROUTE_COVERAGE * 100)}% consensus calls to ThyroPADA",
        fontsize=9.5,
        fontweight="bold",
        pad=10,
    )

    # Fixed vertical layout (not proportional) for readability
    left_h = 0.70
    left_y = 0.15
    _box(ax, 0.03, left_y, 0.18, left_h, TEAM, "All cases", counts["total"])

    kept_h = 0.38
    routed_h = 0.28
    kept_y = 0.48
    routed_y = 0.12
    _flow(ax, 0.21, left_y, left_h * 0.55, 0.30, kept_y, kept_h, TEAM, 0.20)
    _flow(ax, 0.21, left_y, left_h * 0.40, 0.30, routed_y, routed_h, AI, 0.20)
    _box(ax, 0.30, kept_y, 0.20, kept_h, TEAM, "Keep consensus", counts["kept_consensus"])
    _box(ax, 0.30, routed_y, 0.20, routed_h, AI, "Route to AI", counts["routed_to_ai"])

    parts = [
        ("Rescue", counts["rescue"], ASSISTED),
        ("Unchanged correct", counts["routed_unchanged_correct"], "#8FAADC"),
        ("Unchanged incorrect", counts["routed_unchanged_incorrect"], MUTED),
        ("Harm", counts["harm"], "#C44E52"),
    ]
    # stack outcome boxes with equal visual slots
    slot = 0.16
    gap = 0.02
    y = 0.12
    for label, n, color in parts:
        _flow(ax, 0.50, routed_y, routed_h, 0.60, y, slot, color, 0.25 if n else 0.08)
        face = color if n else "#D0D0D0"
        _box(ax, 0.60, y, 0.22, slot, face, label, n)
        y += slot + gap

    ax.text(
        0.03,
        0.03,
        f"Net gain = rescue − harm = {counts['net_gain']}. "
        "Consensus = four-reader majority; 0.5 abstention never counted correct.",
        fontsize=6,
        color=MUTED,
    )
    paths = save_figure(fig, "fig02_route_sankey")
    plt.close(fig)

    write_narrative(
        "fig02_route_sankey",
        f"在共识最低置信约 {int(ROUTE_COVERAGE * 100)}% 病例上改用 ThyroPADA，"
        f"可形成 rescue/harm 分流；本队列净收益为 {counts['net_gain']}。",
        f"Routing the lowest-confidence {int(ROUTE_COVERAGE * 100)}% of consensus calls to ThyroPADA "
        f"yields a rescue/harm split with net gain {counts['net_gain']} on Web-2000.",
    )
    details = {**counts, "figures": [str(p) for p in paths]}
    update_manifest("fig02_route_sankey", "ok", details)
    return details
