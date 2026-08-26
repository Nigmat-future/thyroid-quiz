"""W9: Decision curve analysis for team, AI, and selective assistance."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.ai_team_enriched.common import (
    TABLES,
    apply_plot_style,
    doctor_pred,
    ensure_dirs,
    load_cohort,
    low_confidence_mask,
    ai_pred,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)


def net_benefit(truths: np.ndarray, predictions: np.ndarray, pt: float) -> float:
    """Standard decision-curve net benefit at threshold probability pt."""
    n = len(truths)
    if n == 0 or pt <= 0 or pt >= 1:
        return float("nan")
    tp = np.sum((truths == 1) & predictions)
    fp = np.sum((truths == 0) & predictions)
    return float(tp / n - fp / n * (pt / (1 - pt)))


def run() -> dict[str, Any]:
    """Compute NB curves for ExpertStack, AI, treat-all/none, and low_conf_10 hybrid."""
    ensure_dirs()
    cohort = load_cohort()
    pts = np.round(np.arange(0.05, 0.51, 0.01), 2)
    team_pred = doctor_pred(cohort.team)
    ai_p = ai_pred(cohort.ai)
    selected = low_confidence_mask(cohort.team, cohort.question_ids, 0.10)
    hybrid = team_pred.copy()
    hybrid[selected] = ai_p[selected]

    # score-threshold models: treat if score >= pt (probability-as-threshold)
    rows: list[dict[str, Any]] = []
    for pt in pts:
        treat_all = np.ones(len(cohort.truths), dtype=bool)
        treat_none = np.zeros(len(cohort.truths), dtype=bool)
        row = {
            "pt": float(pt),
            "nb_treat_all": net_benefit(cohort.truths, treat_all, float(pt)),
            "nb_treat_none": 0.0,
            "nb_team_fixed": net_benefit(cohort.truths, team_pred, float(pt)),
            "nb_ai_fixed": net_benefit(cohort.truths, ai_p, float(pt)),
            "nb_low_conf_10": net_benefit(cohort.truths, hybrid, float(pt)),
            "nb_team_score_thr": net_benefit(cohort.truths, cohort.team >= pt, float(pt)),
            "nb_ai_score_thr": net_benefit(cohort.truths, cohort.ai >= pt, float(pt)),
        }
        rows.append(row)
    write_csv(TABLES / "dca_net_benefit.csv", rows)

    apply_plot_style(plt)
    fig, ax = plt.subplots(figsize=(6.2, 4.0), constrained_layout=True)
    ax.plot(pts, [r["nb_treat_all"] for r in rows], color="#999999", ls="--", label="Treat all")
    ax.plot(pts, [r["nb_treat_none"] for r in rows], color="#BBBBBB", ls=":", label="Treat none")
    ax.plot(pts, [r["nb_team_fixed"] for r in rows], color="#4C72B0", label="ExpertStack@0.5")
    ax.plot(pts, [r["nb_ai_fixed"] for r in rows], color="#C44E52", label="AI@0.5")
    ax.plot(pts, [r["nb_low_conf_10"] for r in rows], color="#E69F00", label="Low-conf 10% hybrid")
    ax.plot(pts, [r["nb_ai_score_thr"] for r in rows], color="#C44E52", ls="--", alpha=0.7, label="AI score≥pt")
    ax.set_xlabel("Threshold probability (pt)")
    ax.set_ylabel("Net benefit")
    ax.set_title("Decision curve analysis (pre-specified models)")
    ax.legend(fontsize=6.5, loc="best")
    ax.axhline(0, color="#ddd", lw=0.6)
    paths = save_figure(fig, "fig_dca")
    plt.close(fig)

    # summarize at clinically relevant pts
    focus = [0.10, 0.20, 0.30]
    focus_txt = ", ".join(
        f"pt={pt}: team={next(r['nb_team_fixed'] for r in rows if r['pt']==pt):.4f}, "
        f"AI={next(r['nb_ai_fixed'] for r in rows if r['pt']==pt):.4f}, "
        f"hybrid={next(r['nb_low_conf_10'] for r in rows if r['pt']==pt):.4f}"
        for pt in focus
    )
    zh = (
        f"决策曲线在 pt∈[0.05,0.50] 比较 treat-all/none、ExpertStack@0.5、AI@0.5 与 low_conf_10 混合策略。"
        f"关键点：{focus_txt}。"
        f"NB 依赖阈值概率假设，应与严格准确率/错误类型学交叉解读，不宜单独作为唯一终点。"
    )
    en = (
        f"Decision curves over pt∈[0.05,0.50] compare treat-all/none, ExpertStack@0.5, AI@0.5, and low_conf_10 hybrid. "
        f"Key points: {focus_txt}. "
        f"Net benefit depends on threshold-probability assumptions and should be read with strict accuracy and error typology, not as a sole endpoint."
    )
    write_narrative("dca", zh, en)
    details = {"pts": focus, "figures": [str(p) for p in paths]}
    update_manifest("W9", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
