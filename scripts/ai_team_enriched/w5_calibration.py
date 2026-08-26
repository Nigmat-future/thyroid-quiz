"""W5: Calibration and probability quality for AI, team, and human five-level scores."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.ai_team_enriched.common import (
    EXPERT_COLS,
    TABLES,
    apply_plot_style,
    ensure_dirs,
    load_cohort,
    nearest_score_bin,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    den = 1 + z**2 / n
    centre = p + z**2 / (2 * n)
    margin = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2))
    return ((centre - margin) / den, (centre + margin) / den)


def _brier(truths: np.ndarray, scores: np.ndarray) -> float:
    return float(np.mean((scores - truths) ** 2))


def _ece(truths: np.ndarray, scores: np.ndarray, n_bins: int = 10) -> tuple[float, list[dict[str, Any]]]:
    """Equal-frequency (quantile) bins when possible, else equal-width."""
    truths = np.asarray(truths, dtype=float)
    scores = np.asarray(scores, dtype=float)
    qs = np.linspace(0, 1, n_bins + 1)
    edges = np.unique(np.quantile(scores, qs))
    if len(edges) < 3:
        edges = np.linspace(0, 1, n_bins + 1)
    bins = []
    ece = 0.0
    for i in range(len(edges) - 1):
        lo, hi = edges[i], edges[i + 1]
        if i == len(edges) - 2:
            mask = (scores >= lo) & (scores <= hi)
        else:
            mask = (scores >= lo) & (scores < hi)
        n = int(np.sum(mask))
        if n == 0:
            continue
        conf = float(np.mean(scores[mask]))
        acc = float(np.mean(truths[mask]))
        ece += (n / len(scores)) * abs(acc - conf)
        low, high = _wilson(int(np.sum(truths[mask])), n)
        bins.append(
            {
                "bin": i,
                "n": n,
                "mean_score": conf,
                "actual_rate": acc,
                "ci_low": low,
                "ci_high": high,
            }
        )
    return float(ece), bins


def run() -> dict[str, Any]:
    """Reliability tables for AI continuous scores, team scores, and human five-level bins."""
    ensure_dirs()
    cohort = load_cohort()
    rows: list[dict[str, Any]] = []

    for name, scores in (
        ("ThyroPADA", cohort.ai),
        ("ExpertStack", cohort.team),
        ("SoftMean_experts", cohort.experts.mean(axis=1)),
    ):
        ece, bins = _ece(cohort.truths, scores, 10)
        brier = _brier(cohort.truths, np.clip(scores, 0, 1))
        for b in bins:
            rows.append({"source": name, "kind": "quantile_bin", "ece": ece, "brier": brier, **b})

    # Human five-level empirical rates (pooled four experts)
    human_scores = cohort.experts.reshape(-1)
    human_truths = np.repeat(cohort.truths, 4)
    for level in (0.0, 0.3, 0.5, 0.7, 1.0):
        mask = np.isclose(np.vectorize(nearest_score_bin)(human_scores), level)
        n = int(np.sum(mask))
        k = int(np.sum(human_truths[mask])) if n else 0
        rate = k / n if n else None
        low, high = _wilson(k, n) if n else (None, None)
        rows.append(
            {
                "source": "Human_five_level_pooled",
                "kind": "ordinal_bin",
                "ece": None,
                "brier": None,
                "bin": level,
                "n": n,
                "mean_score": level,
                "actual_rate": rate,
                "ci_low": low,
                "ci_high": high,
            }
        )

    write_csv(TABLES / "calibration_ai_team_human.csv", rows)

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.4), constrained_layout=True)
    for name, color in (("ThyroPADA", "#C44E52"), ("ExpertStack", "#4C72B0")):
        part = [r for r in rows if r["source"] == name and r["kind"] == "quantile_bin"]
        x = [r["mean_score"] for r in part]
        y = [100 * r["actual_rate"] for r in part]
        axes[0].plot(x, y, "o-", color=color, label=name, markersize=4)
    axes[0].plot([0, 1], [0, 100], "--", color="#999999", lw=0.8)
    axes[0].set_xlabel("Mean predicted score")
    axes[0].set_ylabel("Observed malignancy rate (%)")
    axes[0].set_title("Reliability (quantile bins)")
    axes[0].legend(fontsize=7)

    human = [r for r in rows if r["source"] == "Human_five_level_pooled"]
    axes[1].bar(
        range(len(human)),
        [100 * (r["actual_rate"] or 0) for r in human],
        color="#8172B2",
        tick_label=[str(r["bin"]) for r in human],
    )
    axes[1].set_xlabel("Five-level human score")
    axes[1].set_ylabel("Observed malignancy rate (%)")
    axes[1].set_title("Human ordinal bins (not probabilities)")
    fig.suptitle("W5 Calibration: continuous AI/team vs ordinal human scores", fontsize=9)
    paths = save_figure(fig, "fig_calibration_reliability")
    plt.close(fig)

    ai_ece = next(r["ece"] for r in rows if r["source"] == "ThyroPADA" and r["kind"] == "quantile_bin")
    team_ece = next(r["ece"] for r in rows if r["source"] == "ExpertStack" and r["kind"] == "quantile_bin")
    ai_brier = next(r["brier"] for r in rows if r["source"] == "ThyroPADA" and r["kind"] == "quantile_bin")
    team_brier = next(r["brier"] for r in rows if r["source"] == "ExpertStack" and r["kind"] == "quantile_bin")
    zh = (
        f"将 AI 连续分与 ExpertStack 分做分位数可靠性评估：ThyroPADA ECE={ai_ece:.3f}、Brier={ai_brier:.3f}；"
        f"ExpertStack ECE={team_ece:.3f}、Brier={team_brier:.3f}。"
        f"人类五档分是有序风险档而非概率，只能报告各档经验恶性率，不宜与 AI 概率做单一“谁更校准”赢家比较。"
        f"概率质量影响风险沟通与分层管理，是 AUC 之外的第二质量轴。"
    )
    en = (
        f"Quantile reliability: ThyroPADA ECE={ai_ece:.3f}, Brier={ai_brier:.3f}; "
        f"ExpertStack ECE={team_ece:.3f}, Brier={team_brier:.3f}. "
        f"Human five-level scores are ordinal risk bins, not probabilities; we report empirical malignancy rates per bin "
        f"and do not declare a single calibration winner against AI probabilities. "
        f"Probability quality is a second axis of quality beyond AUC for risk communication."
    )
    write_narrative("calibration", zh, en)
    details = {"ai_ece": ai_ece, "team_ece": team_ece, "figures": [str(p) for p in paths]}
    update_manifest("W5", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
