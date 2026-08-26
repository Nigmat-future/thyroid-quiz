"""Tests for the paired ThyroPADA-versus-reader comparison metrics."""

from __future__ import annotations

import pytest

from scripts.thyropada_figure_metrics import (
    CohortRecord,
    direct_comparison,
    operating_point,
    paired_auc_difference,
)


def test_direct_comparison_when_scores_rank_all_cases_correctly() -> None:
    """Given paired scores, report AUC and paired comparison for each named reader."""
    records = (
        CohortRecord(1, 0, 0.10, 0.05, 0.00, 0.00, 0.00, 0.00),
        CohortRecord(2, 0, 0.30, 0.20, 0.30, 0.30, 0.30, 0.30),
        CohortRecord(3, 1, 0.70, 0.80, 0.70, 0.70, 0.70, 0.70),
        CohortRecord(4, 1, 0.90, 0.95, 1.00, 1.00, 1.00, 1.00),
    )

    result = direct_comparison(records, bootstrap_iterations=50, seed=7)

    assert result["ThyroPADA"].auc == pytest.approx(1.0)
    assert result["SoftMean"].auc == pytest.approx(1.0)
    assert result["赵华"].n == 4
    assert result["ThyroPADA"].auc_ci_low <= result["ThyroPADA"].auc
    assert result["ThyroPADA"].auc <= result["ThyroPADA"].auc_ci_high


def test_direct_comparison_when_bootstrapping_reports_an_ordered_interval() -> None:
    """Given varied scores, keep each model's bootstrap interval internally consistent."""
    records = tuple(
        CohortRecord(
            index,
            int(index >= 10),
            (index % 7) / 6,
            (index % 5) / 4,
            (index % 4) / 3,
            (index % 3) / 2,
            (index % 6) / 5,
            (index % 8) / 7,
        )
        for index in range(20)
    )

    result = direct_comparison(records, bootstrap_iterations=5, seed=154)

    assert result["ThyroPADA"].auc_ci_low <= result["ThyroPADA"].auc_ci_high


def test_paired_auc_difference_when_ai_ranks_cases_better_than_reader() -> None:
    """Given paired predictions, preserve the direction of the AUC difference."""
    truths = (0, 0, 1, 1)
    ai_scores = (0.1, 0.2, 0.8, 0.9)
    reader_scores = (0.9, 0.8, 0.2, 0.1)

    result = paired_auc_difference(
        truths, ai_scores, reader_scores, bootstrap_iterations=50, seed=11
    )

    assert result.delta_auc == pytest.approx(1.0)
    assert result.ci_low <= result.delta_auc <= result.ci_high


def test_operating_point_excludes_reader_abstentions_at_exactly_half() -> None:
    """A five-level reader's 0.5 score is not silently converted into a negative decision."""
    result = operating_point(
        (0, 1, 1, 0),
        (0.3, 0.5, 0.7, 0.0),
        threshold=0.5,
        exclude_threshold_scores=True,
    )

    assert result.accuracy == pytest.approx(1.0)
    assert result.sensitivity == pytest.approx(1.0)
    assert result.specificity == pytest.approx(1.0)
