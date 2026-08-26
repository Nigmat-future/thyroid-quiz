"""Fig04: NRI / IDI for AI and selective assistance versus consensus."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.consensus_ai_viz.common import (
    AI,
    ASSISTED,
    BOOTSTRAP_N,
    BOOTSTRAP_SEED,
    ROUTE_COVERAGE,
    TABLES,
    TEAM,
    ai_pred,
    apply_low_confidence_route,
    apply_plot_style,
    doctor_pred,
    ensure_dirs,
    load_cohort,
    save_figure,
    update_manifest,
    write_csv,
    write_json,
    write_narrative,
)


def categorical_nri(
    truths: np.ndarray,
    old_pred: np.ndarray,
    new_pred: np.ndarray,
) -> dict[str, float]:
    """Two-category NRI using binary risk classes."""
    truths = np.asarray(truths, dtype=int)
    old_pred = np.asarray(old_pred, dtype=bool)
    new_pred = np.asarray(new_pred, dtype=bool)
    events = truths == 1
    nonevents = ~events
    up_e = float(np.mean((~old_pred & new_pred)[events])) if np.any(events) else float("nan")
    down_e = float(np.mean((old_pred & ~new_pred)[events])) if np.any(events) else float("nan")
    up_ne = float(np.mean((~old_pred & new_pred)[nonevents])) if np.any(nonevents) else float("nan")
    down_ne = float(np.mean((old_pred & ~new_pred)[nonevents])) if np.any(nonevents) else float("nan")
    return {
        "nri_events": up_e - down_e,
        "nri_nonevents": down_ne - up_ne,
        "nri": (up_e - down_e) + (down_ne - up_ne),
        "up_events": up_e,
        "down_events": down_e,
        "up_nonevents": up_ne,
        "down_nonevents": down_ne,
    }


def idi(truths: np.ndarray, old_scores: np.ndarray, new_scores: np.ndarray) -> float:
    """Integrated discrimination improvement."""
    truths = np.asarray(truths, dtype=int)
    old_scores = np.asarray(old_scores, dtype=float)
    new_scores = np.asarray(new_scores, dtype=float)
    events = truths == 1
    nonevents = ~events
    return float(
        (np.mean(new_scores[events]) - np.mean(old_scores[events]))
        - (np.mean(new_scores[nonevents]) - np.mean(old_scores[nonevents]))
    )


def _boot_ci(stat_fn, n: int, seed: int = BOOTSTRAP_SEED) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    stats = []
    for _ in range(min(BOOTSTRAP_N, 500)):  # keep runtime reasonable for viz package
        idx = rng.integers(0, n, n)
        stats.append(stat_fn(idx))
    arr = np.asarray(stats, dtype=float)
    return float(np.quantile(arr, 0.025)), float(np.quantile(arr, 0.975))


def run() -> dict[str, Any]:
    """Render NRI components and IDI for AI-all and route-10% versus consensus."""
    ensure_dirs()
    cohort = load_cohort()
    old_pred = doctor_pred(cohort.team)
    old_scores = cohort.team
    route = apply_low_confidence_route(
        cohort.truths, cohort.team, cohort.ai, cohort.question_ids, ROUTE_COVERAGE
    )

    configs = (
        ("AI_all", ai_pred(cohort.ai), cohort.ai, AI),
        ("route_10%", route["new_pred"], route["new_scores"], ASSISTED),
    )
    rows: list[dict[str, Any]] = []
    for name, new_pred, new_scores, color in configs:
        nri = categorical_nri(cohort.truths, old_pred, new_pred)
        value_idi = idi(cohort.truths, old_scores, new_scores)

        def nri_stat(idx, pred=new_pred):
            return categorical_nri(cohort.truths[idx], old_pred[idx], pred[idx])["nri"]

        def idi_stat(idx, scores=new_scores):
            return idi(cohort.truths[idx], old_scores[idx], scores[idx])

        nri_lo, nri_hi = _boot_ci(nri_stat, len(cohort.truths))
        idi_lo, idi_hi = _boot_ci(idi_stat, len(cohort.truths))
        rows.append(
            {
                "comparator": name,
                "color": color,
                **nri,
                "idi": value_idi,
                "nri_ci_lo": nri_lo,
                "nri_ci_hi": nri_hi,
                "idi_ci_lo": idi_lo,
                "idi_ci_hi": idi_hi,
            }
        )
    write_csv(TABLES / "fig04_nri_idi.csv", rows)
    write_json(TABLES / "fig04_nri_idi.json", {"baseline": "consensus", "rows": rows})

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.5))
    x = np.arange(len(rows))
    width = 0.25
    axes[0].bar(x - width, [r["nri_events"] for r in rows], width, color=AI, label="NRI events")
    axes[0].bar(x, [r["nri_nonevents"] for r in rows], width, color=TEAM, label="NRI nonevents")
    axes[0].bar(x + width, [r["nri"] for r in rows], width, color=ASSISTED, label="NRI total")
    axes[0].axhline(0, color="#999999", linewidth=0.7)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels([r["comparator"] for r in rows])
    axes[0].set_ylabel("NRI")
    axes[0].set_title("a  Reclassification (vs consensus)", loc="left")
    axes[0].legend(fontsize=6.2)

    axes[1].bar(x, [r["idi"] for r in rows], color=[r["color"] for r in rows], width=0.55)
    axes[1].errorbar(
        x,
        [r["idi"] for r in rows],
        yerr=[
            [r["idi"] - r["idi_ci_lo"] for r in rows],
            [r["idi_ci_hi"] - r["idi"] for r in rows],
        ],
        fmt="none",
        ecolor="#333333",
        capsize=3,
        linewidth=1,
    )
    axes[1].axhline(0, color="#999999", linewidth=0.7)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels([r["comparator"] for r in rows])
    axes[1].set_ylabel("IDI")
    axes[1].set_title("b  Integrated discrimination", loc="left")

    fig.suptitle(
        "NRI / IDI of ThyroPADA strategies versus majority consensus",
        fontsize=9.5,
        fontweight="bold",
        y=1.02,
    )
    paths = save_figure(fig, "fig04_nri_idi")
    plt.close(fig)

    write_narrative(
        "fig04_nri_idi",
        "相对共识，全量 AI 与 10% 路由的 NRI/IDI 量化再分类收益；"
        "事件侧与非事件侧分量需分开报告，避免只看总分。",
        "Relative to consensus, NRI/IDI quantify reclassification gains for AI-all and 10% routing; "
        "event and nonevent components should be reported separately.",
    )
    details = {"figures": [str(p) for p in paths], "n_comparators": len(rows)}
    update_manifest("fig04_nri_idi", "ok", details)
    return details
