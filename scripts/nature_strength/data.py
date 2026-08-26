"""Load one majority-consensus Expert Team cohort for Nature-strength figures."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Final

import numpy as np

from scripts.integrated.ai_doctor_assistance_models import Metrics
from scripts.integrated.ai_doctor_assistance_policy import apply_policy, rescue_harm, score_metrics
from scripts.integrated.expert_stack_assistance import _load_inputs
from scripts.nature_strength.conditional_auc import conditional_auc_by_team_answer
from scripts.nature_strength.models import (
    DIFFICULTY_LABELS,
    METHOD_LABELS,
    METRIC_LABELS,
    AssistanceSummary,
    ComplementarityCounts,
    DiagnosticMetrics,
    DifficultyComparison,
    ExpertTeamFigureData,
    MetricUnavailableError,
    RocComparison,
)

TEAM_METHOD: Final = METHOD_LABELS[0]
AI_METHOD: Final = METHOD_LABELS[1]
_DIFFICULTY_KEYS: Final = ("easy", "mid", "hard")


def build_expert_team_figure_data(
    team_scores_path: Path,
    raw_scores_path: Path,
) -> ExpertTeamFigureData:
    """Build the full figure contract from one majority-consensus team snapshot."""
    question_ids, truths, team_scores, ai_scores, difficulty = _load_inputs(
        team_scores_path,
        raw_scores_path,
    )
    team = apply_policy("doctor_baseline", team_scores, ai_scores, question_ids)
    ai = apply_policy("ai_reference", team_scores, ai_scores, question_ids)
    assisted = apply_policy("low_confidence_10", team_scores, ai_scores, question_ids)
    team_metrics = _diagnostic_metrics(
        score_metrics(truths, team.scores, team.predictions, team.abstained)
    )
    ai_metrics = _diagnostic_metrics(score_metrics(truths, ai.scores, ai.predictions, ai.abstained))
    assisted_metrics = _diagnostic_metrics(
        score_metrics(truths, assisted.scores, assisted.predictions, assisted.abstained)
    )
    hard_mask = difficulty == "hard"
    hard_team = _diagnostic_metrics(
        score_metrics(
            truths[hard_mask],
            team.scores[hard_mask],
            team.predictions[hard_mask],
            team.abstained[hard_mask],
        )
    )
    hard_ai = _diagnostic_metrics(
        score_metrics(
            truths[hard_mask],
            ai.scores[hard_mask],
            ai.predictions[hard_mask],
            ai.abstained[hard_mask],
        )
    )
    team_correct = ~team.abstained & (team.predictions == truths)
    ai_correct = ai.predictions == truths
    malignant = truths == 1
    team_misses = malignant & ~team_correct
    abstained = team.abstained
    rescue, harm = rescue_harm(truths, team_scores, assisted.predictions, assisted.abstained)
    return ExpertTeamFigureData(
        method_labels=METHOD_LABELS,
        metric_labels=METRIC_LABELS,
        metrics={TEAM_METHOD: team_metrics, AI_METHOD: ai_metrics},
        team_missed_malignancies=int(np.sum(team_misses)),
        ai_recovered_team_misses=int(np.sum(team_misses & ai_correct)),
        difficulty=_difficulty_comparisons(difficulty, team_correct, ai_correct),
        conditional_auc=conditional_auc_by_team_answer(truths, team_scores, ai_scores),
        abstained_n=int(np.sum(abstained)),
        ai_correct_when_team_abstains=int(np.sum(abstained & ai_correct)),
        abstained_malignant_n=int(np.sum(abstained & malignant)),
        ai_correct_when_team_abstains_malignant=int(np.sum(abstained & malignant & ai_correct)),
        quadrants=ComplementarityCounts(
            both_correct=int(np.sum(team_correct & ai_correct)),
            ai_only_correct=int(np.sum(~team_correct & ai_correct)),
            team_only_correct=int(np.sum(team_correct & ~ai_correct)),
            both_wrong=int(np.sum(~team_correct & ~ai_correct)),
        ),
        roc=_roc_comparison(truths, team.scores, ai.scores, team_metrics.auc, ai_metrics.auc),
        assistance=AssistanceSummary(
            assisted_n=int(np.sum(assisted.selected)),
            rescue=rescue,
            harm=harm,
            baseline=team_metrics,
            assisted=assisted_metrics,
            hard_team=hard_team,
            hard_ai=hard_ai,
        ),
    )


def _difficulty_comparisons(
    difficulty: np.ndarray,
    team_correct: np.ndarray,
    ai_correct: np.ndarray,
) -> tuple[DifficultyComparison, DifficultyComparison, DifficultyComparison]:
    """Calculate strict Expert Team and ThyroPADA accuracy by difficulty tercile."""
    comparisons: list[DifficultyComparison] = []
    for key, label in zip(_DIFFICULTY_KEYS, DIFFICULTY_LABELS, strict=True):
        mask = difficulty == key
        n = int(np.sum(mask))
        comparisons.append(
            DifficultyComparison(
                label=label,
                team_accuracy_pct=100 * float(np.sum(mask & team_correct)) / n,
                ai_accuracy_pct=100 * float(np.sum(mask & ai_correct)) / n,
            )
        )
    easy, medium, hard = comparisons
    return easy, medium, hard


def _diagnostic_metrics(metrics: Metrics) -> DiagnosticMetrics:
    """Convert threshold-aware source metrics into a non-optional figure contract."""
    return DiagnosticMetrics(
        n=metrics.n,
        diagnostic_n=metrics.diagnostic_n,
        accuracy=_require_metric(metrics.accuracy, "accuracy"),
        auc=_require_metric(metrics.auc, "auc"),
        sensitivity=_require_metric(metrics.sensitivity, "sensitivity"),
        specificity=_require_metric(metrics.specificity, "specificity"),
        ppv=_require_metric(metrics.ppv, "ppv"),
        npv=_require_metric(metrics.npv, "npv"),
    )


def _roc_comparison(
    truths: np.ndarray,
    team_scores: np.ndarray,
    ai_scores: np.ndarray,
    team_auc: float,
    ai_auc: float,
) -> RocComparison:
    """Store paired ROC curves and the DeLong test of ΔAUC."""
    team_fpr, team_tpr = _roc_curve(truths, team_scores)
    ai_fpr, ai_tpr = _roc_curve(truths, ai_scores)
    return RocComparison(
        team_fpr=team_fpr,
        team_tpr=team_tpr,
        ai_fpr=ai_fpr,
        ai_tpr=ai_tpr,
        team_auc=team_auc,
        ai_auc=ai_auc,
        delta_auc=ai_auc - team_auc,
        delong_p=_delong_p(truths, team_scores, ai_scores),
    )


def _roc_curve(
    truths: np.ndarray, scores: np.ndarray
) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Return FPR/TPR coordinates, including (0, 0) and (1, 1)."""
    n_pos = int(np.sum(truths == 1))
    n_neg = int(len(truths) - n_pos)
    if n_pos == 0 or n_neg == 0:
        return (0.0, 1.0), (0.0, 1.0)
    order = np.argsort(-scores, kind="mergesort")
    ranked = truths[order]
    tps = np.cumsum(ranked)
    fps = np.cumsum(1 - ranked)
    distinct = np.append(scores[order][1:] != scores[order][:-1], True)
    fpr = np.concatenate(([0.0], fps[distinct] / n_neg))
    tpr = np.concatenate(([0.0], tps[distinct] / n_pos))
    if fpr[-1] < 1.0:
        fpr = np.concatenate((fpr, [1.0]))
        tpr = np.concatenate((tpr, [1.0]))
    return tuple(float(value) for value in fpr), tuple(float(value) for value in tpr)


def _delong_p(truths: np.ndarray, scores_a: np.ndarray, scores_b: np.ndarray) -> float:
    """Two-sided DeLong P for H0: AUC(A) = AUC(B) on paired scores."""
    aucs, cov = _delong_aucs_and_covariance(truths, np.vstack([scores_a, scores_b]))
    diff = float(aucs[1] - aucs[0])
    var = float(cov[0, 0] + cov[1, 1] - 2.0 * cov[0, 1])
    if var <= 0 or not math.isfinite(var):
        return float("nan")
    return float(math.erfc(abs(diff) / math.sqrt(2.0 * var)))


def _delong_aucs_and_covariance(
    truths: np.ndarray, predictions: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """DeLong AUCs and covariance for k paired predictors with shape (k, n)."""
    order = np.argsort(truths)
    truths = truths[order]
    predictions = predictions[:, order]
    pos = truths == 1
    n_neg = int(np.sum(~pos))
    n_pos = int(np.sum(pos))
    if n_pos == 0 or n_neg == 0:
        raise ValueError("need both classes for DeLong")
    tx = predictions[:, :n_neg]
    ty = predictions[:, n_neg:]
    k = predictions.shape[0]
    v10 = np.empty((k, n_pos), dtype=float)
    v01 = np.empty((k, n_neg), dtype=float)
    aucs = np.empty(k, dtype=float)
    for rank in range(k):
        sx = np.empty(n_pos, dtype=float)
        sy = np.empty(n_neg, dtype=float)
        for i in range(n_pos):
            yi = ty[rank, i]
            greater = np.sum(tx[rank] < yi)
            equal = np.sum(tx[rank] == yi)
            sx[i] = (greater + 0.5 * equal) / n_neg
        for j in range(n_neg):
            xj = tx[rank, j]
            greater = np.sum(ty[rank] > xj)
            equal = np.sum(ty[rank] == xj)
            sy[j] = (greater + 0.5 * equal) / n_pos
        v10[rank] = sx
        v01[rank] = sy
        aucs[rank] = float(np.mean(sx))
    cov = np.cov(v10, bias=True) / n_pos + np.cov(v01, bias=True) / n_neg
    if k == 1:
        cov = np.asarray([[float(cov)]])
    return aucs, cov


def _require_metric(value: float | None, name: str) -> float:
    """Require one metric that is defined for a binary paired cohort."""
    if value is None:
        raise MetricUnavailableError(name)
    return value
