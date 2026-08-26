"""AUC, bootstrap, and validation helpers for paired figure statistics."""

from __future__ import annotations

from collections.abc import Sequence
from random import Random

from scripts.integrated.thyropada_figure_types import CohortDataError, PairedAucDifference


def auc(truths: Sequence[int], scores: Sequence[float]) -> float:
    """Calculate rank-based binary AUC with half credit for tied scores."""
    validate_lengths(truths, scores)
    validate_binary_truths(truths)
    positives = sum(truths)
    negatives = len(truths) - positives
    if positives == 0 or negatives == 0:
        raise CohortDataError("truth", "both classes required")
    ranked = sorted(zip(scores, truths, strict=True), key=lambda item: item[0])
    rank_sum = 0.0
    start = 0
    while start < len(ranked):
        end = start + 1
        while end < len(ranked) and ranked[end][0] == ranked[start][0]:
            end += 1
        average_rank = (start + 1 + end) / 2
        rank_sum += average_rank * sum(item[1] for item in ranked[start:end])
        start = end
    return (rank_sum - positives * (positives + 1) / 2) / (positives * negatives)


def bootstrap_interval(
    truths: Sequence[int], scores: Sequence[float], iterations: int, randomizer: Random
) -> tuple[float, float]:
    """Return a stratified percentile bootstrap interval for AUC."""
    if iterations < 1:
        raise CohortDataError("bootstrap_iterations", str(iterations))
    positives = tuple(score for truth, score in zip(truths, scores, strict=True) if truth == 1)
    negatives = tuple(score for truth, score in zip(truths, scores, strict=True) if truth == 0)
    samples = sorted(
        auc(
            (1,) * len(positives) + (0,) * len(negatives),
            tuple(randomizer.choice(positives) for _ in positives)
            + tuple(randomizer.choice(negatives) for _ in negatives),
        )
        for _ in range(iterations)
    )
    return samples[int(0.025 * (iterations - 1))], samples[int(0.975 * (iterations - 1))]


def paired_auc_difference(
    truths: Sequence[int],
    reference_scores: Sequence[float],
    comparator_scores: Sequence[float],
    *,
    bootstrap_iterations: int,
    seed: int,
) -> PairedAucDifference:
    """Estimate a paired AUC difference by resampling cases within outcome classes."""
    validate_lengths(truths, reference_scores)
    validate_lengths(truths, comparator_scores)
    validate_binary_truths(truths)
    if bootstrap_iterations < 1:
        raise CohortDataError("bootstrap_iterations", str(bootstrap_iterations))
    positive_pairs = tuple(
        (reference, comparator)
        for truth, reference, comparator in zip(
            truths, reference_scores, comparator_scores, strict=True
        )
        if truth == 1
    )
    negative_pairs = tuple(
        (reference, comparator)
        for truth, reference, comparator in zip(
            truths, reference_scores, comparator_scores, strict=True
        )
        if truth == 0
    )
    randomizer = Random(seed)
    samples = sorted(
        _sample_auc_delta(positive_pairs, negative_pairs, randomizer)
        for _ in range(bootstrap_iterations)
    )
    return PairedAucDifference(
        delta_auc=auc(truths, reference_scores) - auc(truths, comparator_scores),
        ci_low=samples[int(0.025 * (bootstrap_iterations - 1))],
        ci_high=samples[int(0.975 * (bootstrap_iterations - 1))],
    )


def safe_ratio(numerator: int, denominator: int) -> float:
    """Return zero for an undefined ratio to keep fixed panel axes usable."""
    return numerator / denominator if denominator else 0.0


def validate_binary_truths(truths: Sequence[int]) -> None:
    """Ensure nonempty binary labels before computing a diagnostic statistic."""
    if not truths or any(truth not in (0, 1) for truth in truths):
        raise CohortDataError("truth", "expected non-empty binary labels")


def validate_lengths(truths: Sequence[int], scores: Sequence[float]) -> None:
    """Ensure a score exists for every nonempty truth label."""
    if len(truths) != len(scores) or not truths:
        raise CohortDataError("scores", "same non-zero length required")


def _sample_auc_delta(
    positive_pairs: Sequence[tuple[float, float]],
    negative_pairs: Sequence[tuple[float, float]],
    randomizer: Random,
) -> float:
    sampled_pairs = tuple(randomizer.choice(positive_pairs) for _ in positive_pairs) + tuple(
        randomizer.choice(negative_pairs) for _ in negative_pairs
    )
    sampled_truths = (1,) * len(positive_pairs) + (0,) * len(negative_pairs)
    reference_scores = tuple(pair[0] for pair in sampled_pairs)
    comparator_scores = tuple(pair[1] for pair in sampled_pairs)
    return auc(sampled_truths, reference_scores) - auc(sampled_truths, comparator_scores)
