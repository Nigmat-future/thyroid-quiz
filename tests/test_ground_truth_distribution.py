"""Tests for the pooled 2,000-case ground-truth summary."""

from __future__ import annotations

from pathlib import Path

from scripts.plot_ground_truth_distribution import GroundTruthCounts, count_ground_truth


def test_count_ground_truth_pools_benign_and_malignant_cases(tmp_path: Path) -> None:
    """The pooled summary counts the original binary truth labels."""
    source = tmp_path / "scores.csv"
    source.write_text(
        "question_id,truth,score\n1,0,0.2\n2,1,0.8\n3,0,0.4\n",
        encoding="utf-8",
    )

    counts = count_ground_truth(source)

    assert counts == GroundTruthCounts(benign=2, malignant=1)
