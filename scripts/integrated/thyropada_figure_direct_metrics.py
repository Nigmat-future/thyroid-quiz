"""Direct-comparison metrics for ThyroPADA and conventional expert summaries."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from random import Random
from typing import Final

from scripts.integrated.thyropada_figure_statistics import (
    auc,
    bootstrap_interval,
    safe_ratio,
    validate_binary_truths,
    validate_lengths,
)
from scripts.integrated.thyropada_figure_types import CohortRecord, DirectMetric, OperatingPoint

MODEL_LABELS: Final[tuple[str, ...]] = ("ThyroPADA", "SoftMean", "赵华", "霍媛媛", "袁莉", "范萍")


def direct_comparison(
    records: Sequence[CohortRecord], *, bootstrap_iterations: int, seed: int
) -> Mapping[str, DirectMetric]:
    """Summarise matched AI and reader scores with stratified bootstrap AUC intervals."""
    truths = tuple(record.truth for record in records)
    validate_binary_truths(truths)
    score_sets = {
        "ThyroPADA": tuple(record.ai_score for record in records),
        "SoftMean": tuple(record.soft_mean for record in records),
        "赵华": tuple(record.zhao_hua for record in records),
        "霍媛媛": tuple(record.huo_yuan_yuan for record in records),
        "袁莉": tuple(record.yuan_li for record in records),
        "范萍": tuple(record.fan_ping for record in records),
    }
    randomizer = Random(seed)
    return {
        label: _direct_metric(
            truths,
            scores,
            bootstrap_iterations,
            randomizer,
            exclude_threshold_scores=label != "ThyroPADA",
        )
        for label, scores in score_sets.items()
    }


def operating_point(
    truths: Sequence[int],
    scores: Sequence[float],
    *,
    threshold: float,
    exclude_threshold_scores: bool = False,
) -> OperatingPoint:
    """Calculate threshold metrics without choosing a threshold from outcome labels."""
    validate_lengths(truths, scores)
    pairs = tuple(
        (truth, score)
        for truth, score in zip(truths, scores, strict=True)
        if not exclude_threshold_scores or score != threshold
    )
    filtered_truths = tuple(pair[0] for pair in pairs)
    predictions = tuple(int(pair[1] >= threshold) for pair in pairs)
    tp = sum(
        truth == 1 and prediction == 1
        for truth, prediction in zip(filtered_truths, predictions, strict=True)
    )
    tn = sum(
        truth == 0 and prediction == 0
        for truth, prediction in zip(filtered_truths, predictions, strict=True)
    )
    fp = sum(
        truth == 0 and prediction == 1
        for truth, prediction in zip(filtered_truths, predictions, strict=True)
    )
    fn = sum(
        truth == 1 and prediction == 0
        for truth, prediction in zip(filtered_truths, predictions, strict=True)
    )
    return OperatingPoint(
        accuracy=safe_ratio(tp + tn, len(filtered_truths)),
        sensitivity=safe_ratio(tp, tp + fn),
        specificity=safe_ratio(tn, tn + fp),
        ppv=safe_ratio(tp, tp + fp),
        npv=safe_ratio(tn, tn + fn),
    )


def _direct_metric(
    truths: Sequence[int],
    scores: Sequence[float],
    iterations: int,
    randomizer: Random,
    *,
    exclude_threshold_scores: bool,
) -> DirectMetric:
    auc_ci_low, auc_ci_high = bootstrap_interval(truths, scores, iterations, randomizer)
    return DirectMetric(
        n=len(truths),
        auc=auc(truths, scores),
        auc_ci_low=auc_ci_low,
        auc_ci_high=auc_ci_high,
        operating_point=operating_point(
            truths,
            scores,
            threshold=0.5,
            exclude_threshold_scores=exclude_threshold_scores,
        ),
    )
