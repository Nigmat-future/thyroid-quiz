"""Tests for human–AI complementarity analysis."""

from __future__ import annotations

from scripts import explore_human_ai_complementarity as analysis


def test_aggregate_human_rows_when_multiple_doctors() -> None:
    """Given multiple doctor rows, aggregate score and correctness by case."""
    rows = [
        {"question_id": "1", "truth_binary": "1", "doctor_malignancy_score": "1.0"},
        {"question_id": "1", "truth_binary": "1", "doctor_malignancy_score": "0.7"},
        {"question_id": "2", "truth_binary": "0", "doctor_malignancy_score": "0.0"},
    ]

    result = analysis.aggregate_human_rows(rows)

    assert result[1].mean_score == 0.85
    assert result[1].truth == 1
    assert result[2].mean_score == 0.0


def test_correctness_overlap_when_human_and_ai_disagree() -> None:
    """Given paired binary decisions, classify all four correctness quadrants."""
    pairs = [
        (1, 1, 1),
        (1, 1, 0),
        (0, 1, 0),
        (1, 0, 0),
    ]

    result = analysis.correctness_overlap(pairs)

    assert result == {
        "both_correct": 1,
        "human_only_correct": 1,
        "ai_only_correct": 1,
        "both_wrong": 1,
        "n": 4,
    }


def test_detect_ai_prediction_columns_when_features_only() -> None:
    """Given feature-only AI headers, report no comparable prediction column."""
    headers = ["question_id", "truth", "score_id", "a1", "b1", "e1"]

    result = analysis.detect_ai_prediction_columns(headers)

    assert result == []
