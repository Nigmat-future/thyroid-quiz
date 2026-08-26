"""Conditional discrimination inside each Expert Team answer.

Figure 5 argues for selective collaboration: the Expert Team abstains on cases it cannot
call (b), the two methods perform comparably at their own operating points (c), their paired
ROCs are close (e), ThyroPADA is stronger on hard cases (f), and routing the least confident
team decisions to ThyroPADA raises strict accuracy (g). The missing link is why routing can
help at all when the overall AUCs are so close.

This panel supplies it. The five-point team answer is a partition, not a ranking: inside any
one of its own answers the team score is constant, so its conditional AUC is 0.5 by
construction and it has no ordering left to give. ThyroPADA keeps discriminating inside
every cell of that partition, and it discriminates best in the 'uncertain' cell that panel g
routes. Stating the argument this way keeps Figure 5 in discrimination language throughout,
so no panel can be read as a threshold-dependent head-to-head score.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Final

import numpy as np
from matplotlib.axes import Axes

from scripts.nature_strength.common import AI, ASSISTED, INK, MUTED, TEAM, add_panel_label
from scripts.nature_strength.models import (
    ROUTED_ANSWER_LEVEL,
    TEAM_ANSWER_LABELS,
    TEAM_ANSWER_LABELS_COMPACT,
    TEAM_ANSWER_LEVELS,
    ConditionalAuc,
)

BOOTSTRAP_ITERATIONS: Final = 2_000
BOOTSTRAP_SEED: Final = 20_260_716
TEAM_REFERENCE_AUC: Final = 0.5


def conditional_auc_by_team_answer(
    truths: np.ndarray, team_scores: np.ndarray, ai_scores: np.ndarray
) -> tuple[ConditionalAuc, ...]:
    """Measure ThyroPADA's AUC inside each level of the five-point team answer."""
    generator = np.random.default_rng(BOOTSTRAP_SEED)
    strata: list[ConditionalAuc] = []
    for level, label, compact_label in zip(
        TEAM_ANSWER_LEVELS, TEAM_ANSWER_LABELS, TEAM_ANSWER_LABELS_COMPACT, strict=True
    ):
        mask = np.isclose(team_scores, level)
        labels, scores = truths[mask], ai_scores[mask]
        low, high = _bootstrap_ci(labels, scores, generator)
        strata.append(
            ConditionalAuc(
                label=label,
                compact_label=compact_label,
                level=level,
                n=int(mask.sum()),
                malignant=int(labels.sum()),
                auc=_auc(labels, scores),
                ci_low=low,
                ci_high=high,
            )
        )
    return tuple(strata)


def _auc(labels: np.ndarray, scores: np.ndarray) -> float:
    """Return the rank-based Mann-Whitney AUC with ties credited one half."""
    n_pos = int(np.count_nonzero(labels == 1))
    n_neg = int(labels.size - n_pos)
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    order = np.argsort(scores, kind="mergesort")
    _, inverse, counts = np.unique(scores[order], return_inverse=True, return_counts=True)
    ends = np.cumsum(counts)
    mean_ranks = (ends - counts + ends + 1) / 2.0
    ranks = np.empty(scores.size, dtype=float)
    ranks[order] = mean_ranks[inverse]
    positive_rank_sum = float(ranks[labels == 1].sum())
    return (positive_rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def _bootstrap_ci(
    labels: np.ndarray, scores: np.ndarray, generator: np.random.Generator
) -> tuple[float, float]:
    """Return a class-stratified bootstrap percentile interval for one stratum."""
    positive = np.flatnonzero(labels == 1)
    negative = np.flatnonzero(labels == 0)
    if positive.size == 0 or negative.size == 0:
        return float("nan"), float("nan")
    draws = np.empty(BOOTSTRAP_ITERATIONS, dtype=float)
    for iteration in range(BOOTSTRAP_ITERATIONS):
        index = np.concatenate(
            (
                generator.choice(positive, positive.size),
                generator.choice(negative, negative.size),
            )
        )
        draws[iteration] = _auc(labels[index], scores[index])
    low, high = np.percentile(draws, (2.5, 97.5))
    return float(low), float(high)


def conditional_auc_panel(
    axis: Axes,
    strata: tuple[ConditionalAuc, ...],
    *,
    letter: str = "d",
    scale: float = 1.0,
    compact: bool = False,
) -> None:
    """Draw ThyroPADA's conditional AUC against the team's uninformative 0.5 baseline."""
    add_panel_label(axis, letter, scale=scale)
    positions = np.arange(len(strata))
    values = np.asarray([stratum.auc for stratum in strata], dtype=float)
    lower = values - np.asarray([stratum.ci_low for stratum in strata], dtype=float)
    upper = np.asarray([stratum.ci_high for stratum in strata], dtype=float) - values
    routed = np.isclose([stratum.level for stratum in strata], ROUTED_ANSWER_LEVEL)
    axis.axhline(TEAM_REFERENCE_AUC, color=TEAM, linewidth=1.1, linestyle=(0, (4, 2.5)), zorder=2)
    axis.bar(
        positions,
        values - TEAM_REFERENCE_AUC,
        bottom=TEAM_REFERENCE_AUC,
        width=0.64,
        color=AI,
        edgecolor=[ASSISTED if flag else "none" for flag in routed],
        linewidth=[1.2 if flag else 0.0 for flag in routed],
        zorder=3,
    )
    axis.errorbar(
        positions,
        values,
        yerr=(lower, upper),
        fmt="none",
        ecolor=INK,
        elinewidth=0.7,
        capsize=1.7,
        capthick=0.7,
        zorder=4,
    )
    value_size = (5.2 if compact else 5.7) * scale
    for position, stratum in zip(positions, strata, strict=True):
        axis.text(
            position,
            stratum.ci_high + 0.014,
            f"{stratum.auc:.3f}",
            ha="center",
            va="bottom",
            fontsize=value_size,
            color=INK,
        )
    axis.text(
        -0.60,
        TEAM_REFERENCE_AUC - 0.008,
        "Expert Team = 0.500"
        if compact
        else "Expert Team = 0.500 within its own answer — no ranking left to give",
        ha="left",
        va="top",
        fontsize=(5.0 if compact else 5.4) * scale,
        color=TEAM,
    )
    routed_index = int(np.flatnonzero(routed)[0])
    axis.annotate(
        "routed in g" if compact else "routed to ThyroPADA\nin panel g",
        (float(routed_index), strata[routed_index].ci_high + 0.05),
        ha="center",
        va="bottom",
        fontsize=(5.0 if compact else 5.4) * scale,
        color=ASSISTED,
        fontweight="bold",
        linespacing=1.3,
    )
    axis.set_xticks(positions)
    axis.set_xticklabels(
        [
            "{}\n{}".format(
                stratum.compact_label if compact else stratum.label,
                f"n = {stratum.n}" if compact else f"n = {stratum.n}\n{stratum.malignant} malig.",
            )
            for stratum in strata
        ],
        fontsize=(5.4 if compact else 6.6) * scale,
        linespacing=1.35,
    )
    axis.tick_params(axis="x", length=0, pad=2.5)
    axis.set_xlim(-0.64, len(strata) - 0.36)
    axis.set_ylim(0.455, 1.09)
    axis.set_yticks((0.5, 0.6, 0.7, 0.8, 0.9, 1.0))
    axis.set_ylabel("ThyroPADA AUC within stratum")
    axis.set_xlabel("Expert Team answer")
    axis.set_title(
        "Conditional discrimination" if compact else "Discrimination within the team answer",
        loc="left",
        color=MUTED,
    )


def write_source_data(strata: tuple[ConditionalAuc, ...], path: Path) -> Path:
    """Write the panel's source data for the manuscript's reporting requirements."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            (
                "team_answer",
                "team_score",
                "n",
                "malignant",
                "team_conditional_auc",
                "thyropada_conditional_auc",
                "ci_low",
                "ci_high",
            )
        )
        for stratum in strata:
            writer.writerow(
                (
                    stratum.label.replace("\n", " "),
                    stratum.level,
                    stratum.n,
                    stratum.malignant,
                    TEAM_REFERENCE_AUC,
                    round(stratum.auc, 4),
                    round(stratum.ci_low, 4),
                    round(stratum.ci_high, 4),
                )
            )
    return path
