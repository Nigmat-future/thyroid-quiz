#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy", "scikit-learn"]
# ///

# ─── How to run ───
# 1. Install uv (if not installed):
#      curl -LsSf https://astral.sh/uv/install.sh | sh
# 2. Run directly (no venv, no pip install needed):
#      uv run scripts/plot_expert_stacking_vs_thyropada.py
# 3. Or make executable and run:
#      chmod +x scripts/plot_expert_stacking_vs_thyropada.py && ./scripts/plot_expert_stacking_vs_thyropada.py
# ──────────────────
"""Create a focused four-expert-average versus ThyroPADA comparison figure."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import roc_auc_score, roc_curve

ROOT: Final = Path(__file__).resolve().parents[1]
SCORES_PATH: Final = ROOT / ".tmp" / "stack_four_ai_scores.csv"
OUT_STEM: Final = ROOT / "output" / "stack_four_nature" / "fig_expert_stacking_vs_thyropada"
N_BOOTSTRAP: Final = 10_000
RANDOM_SEED: Final = 20_260_715
INDIVIDUAL_COLUMNS: Final = ("s_赵华", "s_霍媛媛", "s_袁莉", "s_范萍")


@dataclass(frozen=True, slots=True)
class Scores:
    """Paired scores for the same evaluation cases."""

    truth: np.ndarray
    thyropada: np.ndarray
    individual_experts: tuple[np.ndarray, ...]


@dataclass(frozen=True, slots=True)
class Comparison:
    """AUC estimates and stratified paired-bootstrap intervals."""

    thyropada_auc: float
    expert_mean_auc: float
    thyropada_ci: tuple[float, float]
    expert_mean_ci: tuple[float, float]
    delta_auc: float
    delta_ci: tuple[float, float]


def configure_style() -> None:
    """Set an editable, compact journal-figure style."""
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.size": 7,
            "axes.labelsize": 7,
            "axes.titlesize": 8,
            "legend.fontsize": 6.4,
            "xtick.labelsize": 6,
            "ytick.labelsize": 6,
            "axes.linewidth": 0.65,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
        }
    )


def load_scores() -> Scores:
    """Load the paired validation scores used by the original figure set."""
    with SCORES_PATH.open(encoding="utf-8", newline="") as handle:
        rows = tuple(csv.DictReader(handle))
    return Scores(
        truth=np.asarray([int(row["truth"]) for row in rows]),
        thyropada=np.asarray([float(row["ai_bal_p1"]) for row in rows]),
        individual_experts=tuple(
            np.asarray([float(row[column]) for row in rows]) for column in INDIVIDUAL_COLUMNS
        ),
    )


def paired_bootstrap_auc(scores: Scores) -> np.ndarray:
    """Return stratified paired AUC bootstrap samples for AI and expert mean."""
    rng = np.random.default_rng(RANDOM_SEED)
    positive_indices = np.flatnonzero(scores.truth == 1)
    negative_indices = np.flatnonzero(scores.truth == 0)
    samples = np.empty((N_BOOTSTRAP, 2))
    for row_index in range(N_BOOTSTRAP):
        sampled_indices = np.concatenate(
            (
                rng.choice(positive_indices, size=positive_indices.size, replace=True),
                rng.choice(negative_indices, size=negative_indices.size, replace=True),
            )
        )
        sampled_truth = scores.truth[sampled_indices]
        samples[row_index, 0] = roc_auc_score(sampled_truth, scores.thyropada[sampled_indices])
        samples[row_index, 1] = float(
            np.mean(
                tuple(
                    roc_auc_score(sampled_truth, expert[sampled_indices])
                    for expert in scores.individual_experts
                )
            )
        )
    return samples


def summarize_comparison(scores: Scores, samples: np.ndarray) -> Comparison:
    """Summarize paired AUCs and percentile confidence intervals."""
    thyropada_auc = float(roc_auc_score(scores.truth, scores.thyropada))
    expert_mean_auc = float(
        np.mean(tuple(roc_auc_score(scores.truth, expert) for expert in scores.individual_experts))
    )
    delta_samples = samples[:, 0] - samples[:, 1]
    thyropada_ci = tuple(float(value) for value in np.quantile(samples[:, 0], (0.025, 0.975)))
    expert_mean_ci = tuple(float(value) for value in np.quantile(samples[:, 1], (0.025, 0.975)))
    delta_ci = tuple(float(value) for value in np.quantile(delta_samples, (0.025, 0.975)))
    return Comparison(
        thyropada_auc=thyropada_auc,
        expert_mean_auc=expert_mean_auc,
        thyropada_ci=thyropada_ci,
        expert_mean_ci=expert_mean_ci,
        delta_auc=thyropada_auc - expert_mean_auc,
        delta_ci=delta_ci,
    )


def draw_roc(ax: plt.Axes, scores: Scores, comparison: Comparison) -> None:
    """Draw individual expert ROC curves against the AI curve."""
    for expert in scores.individual_experts:
        fpr, tpr, _ = roc_curve(scores.truth, expert)
        ax.plot(fpr, tpr, color="#4878B7", linewidth=0.75, alpha=0.55, zorder=1)
    fpr, tpr, _ = roc_curve(scores.truth, scores.thyropada)
    ax.plot(
        fpr,
        tpr,
        color="#C44E52",
        linewidth=2.3,
        label=f"ThyroPADA ({comparison.thyropada_auc:.3f})",
        zorder=3,
    )
    ax.plot([0, 1], [0, 1], color="#A8A8A8", linewidth=0.65, linestyle=(0, (3, 3)), zorder=0)
    ax.plot([], [], color="#4878B7", linewidth=1.5, label=f"Four experts (mean AUC {comparison.expert_mean_auc:.3f})")
    ax.set(xlim=(0, 1), ylim=(0, 1), xlabel="False-positive rate", ylabel="True-positive rate")
    ax.set_aspect("equal", adjustable="box")
    ax.legend(loc="lower right")
    ax.set_title("a  Discrimination", loc="left", fontweight="bold")


def draw_effect(ax: plt.Axes, comparison: Comparison, scores: Scores) -> None:
    """Draw the direct AI-versus-average-expert effect estimate."""
    labels = ("Mean of 4\nexperts", "ThyroPADA")
    values = (comparison.expert_mean_auc, comparison.thyropada_auc)
    intervals = (comparison.expert_mean_ci, comparison.thyropada_ci)
    colors = ("#4878B7", "#C44E52")
    for y_position, value, interval, color in zip((0, 1), values, intervals, colors, strict=True):
        lower_error = value - interval[0]
        upper_error = interval[1] - value
        ax.errorbar(
            value,
            y_position,
            xerr=np.asarray([[lower_error], [upper_error]]),
            fmt="o",
            color=color,
            markersize=6.5,
            linewidth=1.3,
            capsize=3,
            zorder=3,
        )
        ax.text(value + 0.0014, y_position + 0.12, f"{value:.3f}", color=color, fontsize=7, fontweight="bold")
    individual_aucs = tuple(roc_auc_score(scores.truth, expert) for expert in scores.individual_experts)
    ax.scatter(individual_aucs, np.zeros(len(individual_aucs)), s=18, color="#AAB2BC", zorder=2)
    ax.set(yticks=(0, 1), yticklabels=labels, xlim=(0.85, 0.95), xlabel="AUC")
    ax.set_xticks((0.86, 0.88, 0.90, 0.92, 0.94))
    ax.grid(axis="x", color="#E4E7EB", linewidth=0.6, zorder=0)
    delta_text = (
        f"AI − expert mean: {comparison.delta_auc:+.3f}\n"
        f"95% paired bootstrap CI: {comparison.delta_ci[0]:+.3f} to {comparison.delta_ci[1]:+.3f}\n"
        "Four grey points: individual expert AUCs"
    )
    ax.text(0.02, -0.48, delta_text, transform=ax.transAxes, fontsize=6.4, va="top", color="#3E4650")
    ax.set_title("b  Direct comparison", loc="left", fontweight="bold")
    ax.text(0.02, 1.10, "Arithmetic mean of individual AUCs", transform=ax.transAxes, fontsize=6, color="#59636E")


def save_figure(fig: plt.Figure) -> None:
    """Export the complete publication bundle."""
    OUT_STEM.parent.mkdir(parents=True, exist_ok=True)
    for suffix in (".png", ".pdf", ".svg"):
        fig.savefig(OUT_STEM.with_suffix(suffix), dpi=600, bbox_inches="tight", facecolor="white")


def main() -> None:
    """Generate the focused average-expert versus AI comparison figure."""
    configure_style()
    scores = load_scores()
    comparison = summarize_comparison(scores, paired_bootstrap_auc(scores))
    fig, (roc_ax, effect_ax) = plt.subplots(1, 2, figsize=(7.2, 3.2), gridspec_kw={"width_ratios": (1.16, 0.84)})
    draw_roc(roc_ax, scores, comparison)
    draw_effect(effect_ax, comparison, scores)
    fig.suptitle("ThyroPADA versus the average of four expert readers", x=0.03, ha="left", y=0.995, fontsize=9, fontweight="bold")
    fig.text(0.03, 0.01, "n = 2,000 paired cases; expert result = arithmetic mean of four individual AUCs; 10,000 stratified paired bootstrap resamples.", fontsize=5.5, color="#59636E")
    fig.subplots_adjust(left=0.09, right=0.985, top=0.84, bottom=0.24, wspace=0.38)
    save_figure(fig)
    plt.close(fig)
    print(f"saved: {OUT_STEM}.png/.pdf/.svg")


if __name__ == "__main__":
    main()
