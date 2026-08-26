"""Pre-specified routing policies and threshold-aware diagnostic metrics."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict

import numpy as np

from scripts.integrated.ai_doctor_assistance_models import (
    AI_THRESHOLD,
    DOCTOR_POSITIVE_CUTOFF,
    Metrics,
    PolicyOutcome,
)


def doctor_predictions(scores: np.ndarray) -> np.ndarray:
    """Classify five-level doctor scores with 0.5 retained as non-positive uncertainty."""
    return scores > DOCTOR_POSITIVE_CUTOFF


def ai_predictions(scores: np.ndarray) -> np.ndarray:
    """Classify AI probabilities and fused continuous scores at the pre-defined 0.5 threshold."""
    return scores >= AI_THRESHOLD


def apply_policy(
    strategy: str, doctor_scores: np.ndarray, ai_scores: np.ndarray, question_ids: np.ndarray
) -> PolicyOutcome:
    """Execute a policy without consulting truth labels."""
    doctor_pred = doctor_predictions(doctor_scores)
    ai_pred = ai_predictions(ai_scores)
    doctor_abstained = np.isclose(doctor_scores, DOCTOR_POSITIVE_CUTOFF)
    selected = np.zeros(len(doctor_scores), dtype=bool)
    match strategy:
        case "doctor_baseline":
            return PolicyOutcome(doctor_scores.copy(), selected, doctor_pred, doctor_abstained)
        case "ai_reference":
            return PolicyOutcome(
                ai_scores.copy(),
                np.ones(len(doctor_scores), dtype=bool),
                ai_pred,
                np.zeros(len(doctor_scores), dtype=bool),
            )
        case "replace_uncertain_050":
            selected = doctor_abstained
        case "low_confidence_10" | "low_confidence_25" | "low_confidence_50":
            percentage = int(strategy.rsplit("_", 1)[1])
            count = math.ceil(len(doctor_scores) * percentage / 100)
            selected[np.lexsort((question_ids, np.abs(doctor_scores - AI_THRESHOLD)))[:count]] = (
                True
            )
        case "disagreement_escalation":
            return PolicyOutcome(
                doctor_scores.copy(),
                ~doctor_abstained & (doctor_pred != ai_pred),
                doctor_pred,
                doctor_abstained,
            )
        case "fusion_alpha_025" | "fusion_alpha_050" | "fusion_alpha_075":
            alpha = int(strategy.rsplit("_", 1)[1]) / 100
            scores = alpha * ai_scores + (1 - alpha) * doctor_scores
            return PolicyOutcome(
                scores,
                np.ones(len(doctor_scores), dtype=bool),
                ai_predictions(scores),
                np.isclose(scores, AI_THRESHOLD),
            )
        case _:
            raise KeyError(strategy)
    scores = doctor_scores.copy()
    scores[selected] = ai_scores[selected]
    predictions = doctor_pred.copy()
    predictions[selected] = ai_pred[selected]
    abstained = doctor_abstained.copy()
    abstained[selected] = False
    return PolicyOutcome(scores, selected, predictions, abstained)


def quadrant_counts(
    truths: np.ndarray, doctor_scores: np.ndarray, ai_scores: np.ndarray
) -> Mapping[str, int]:
    """Count the four paired correctness quadrants with each modality's stated threshold."""
    doctor_ok = ~np.isclose(doctor_scores, DOCTOR_POSITIVE_CUTOFF) & (
        doctor_predictions(doctor_scores) == truths
    )
    ai_ok = ai_predictions(ai_scores) == truths
    return {
        "both_correct": int(np.sum(doctor_ok & ai_ok)),
        "human_only_correct": int(np.sum(doctor_ok & ~ai_ok)),
        "ai_only_correct": int(np.sum(~doctor_ok & ai_ok)),
        "both_wrong": int(np.sum(~doctor_ok & ~ai_ok)),
        "n": int(len(truths)),
    }


def rescue_harm(
    truths: np.ndarray,
    doctor_scores: np.ndarray,
    assisted_predictions: np.ndarray,
    assisted_abstained: np.ndarray,
) -> tuple[int, int]:
    """Count cases corrected and newly harmed relative to strict doctor baseline decisions."""
    doctor_ok = ~np.isclose(doctor_scores, DOCTOR_POSITIVE_CUTOFF) & (
        doctor_predictions(doctor_scores) == truths
    )
    assisted_ok = ~assisted_abstained & (assisted_predictions == truths)
    return int(np.sum(~doctor_ok & assisted_ok)), int(np.sum(doctor_ok & ~assisted_ok))


def score_metrics(
    truths: np.ndarray, scores: np.ndarray, predictions: np.ndarray, abstained: np.ndarray
) -> Metrics:
    """Compute AUC from continuous scores and binary metrics from explicitly supplied decisions."""
    positive = scores[truths == 1]
    negative = scores[truths == 0]
    auc = _auc(positive, negative)
    diagnostic = ~abstained
    tp = int(np.sum(diagnostic & (truths == 1) & predictions))
    tn = int(np.sum(diagnostic & (truths == 0) & ~predictions))
    fp = int(np.sum(diagnostic & (truths == 0) & predictions))
    fn = int(np.sum(diagnostic & (truths == 1) & ~predictions))
    total = int(len(truths))
    diagnostic_n = int(np.sum(diagnostic))
    return Metrics(
        n=total,
        diagnostic_n=diagnostic_n,
        diagnostic_coverage=_rate(diagnostic_n, total),
        auc=auc,
        accuracy=_rate(int(np.sum(diagnostic & (predictions == truths))), total),
        sensitivity=_rate(tp, tp + fn),
        specificity=_rate(tn, tn + fp),
        ppv=_rate(tp, tp + fp),
        npv=_rate(tn, tn + fn),
    )


def metrics_row(metrics: Metrics) -> Mapping[str, float | int | None]:
    """Serialize immutable metrics without exposing mutable implementation state."""
    return asdict(metrics)


def _auc(positive: np.ndarray, negative: np.ndarray) -> float | None:
    if not len(positive) or not len(negative):
        return None
    return float(
        np.mean(positive[:, None] > negative) + 0.5 * np.mean(positive[:, None] == negative)
    )


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None
