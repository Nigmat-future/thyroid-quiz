"""Contracts for the four-physician majority-consensus consultation stack."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from scripts.integrated.expert_stack import build_expert_stack, majority_consensus_score


def _write_scores(path: Path, rows: list[dict[str, str]] | None = None) -> None:
    fields = [
        "question_id",
        "truth",
        "ai_bal_p1",
        "s_赵华",
        "s_霍媛媛",
        "s_袁莉",
        "s_范萍",
    ]
    if rows is None:
        rows = []
        for index in range(12):
            truth = int(index >= 6)
            score = 0.7 if truth else 0.3
            rows.append(
                {
                    "question_id": str(index + 1),
                    "truth": str(truth),
                    "ai_bal_p1": str(0.8 if truth else 0.2),
                    "s_赵华": str(score),
                    "s_霍媛媛": str(score + 0.05 if truth else score - 0.05),
                    "s_袁莉": str(score),
                    "s_范萍": str(score),
                }
            )
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def test_build_expert_stack_emits_majority_consensus_scores(tmp_path: Path) -> None:
    """The stack produces one score per case without using ThyroPADA as a meta-feature."""
    scores = tmp_path / "scores.csv"
    output = tmp_path / "expert_stack_scores.csv"
    manifest = tmp_path / "expert_stack_manifest.json"
    _write_scores(scores)

    result = build_expert_stack(scores, output, manifest, n_splits=3, seed=7)

    assert result.n == 12
    assert np.all(result.folds == 0)
    assert np.all((result.scores >= 0) & (result.scores <= 1))
    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 12
    assert set(rows[0]) == {"question_id", "truth", "ai_bal_p1", "expert_stack_oof", "fold"}
    metadata = json.loads(manifest.read_text(encoding="utf-8"))
    assert metadata["method"] == "majority consensus of four readers"
    assert metadata["ai_feature_included"] is False
    assert metadata["cv"]["used"] is False


def test_majority_consensus_uses_three_agree_answer_score() -> None:
    """Three readers at 0.7 and one at 0.3 yield the 0.7 team score."""
    scores = np.asarray([0.7, 0.7, 0.7, 0.3], dtype=float)
    assert majority_consensus_score(scores) == pytest.approx(0.7)


def test_majority_consensus_two_two_binary_tie_returns_uncertain() -> None:
    """A 2-2 five-class split with tied binary votes returns 0.5."""
    scores = np.asarray([0.0, 0.0, 1.0, 1.0], dtype=float)
    assert majority_consensus_score(scores) == pytest.approx(0.5)


def test_build_expert_stack_writes_three_agree_case(tmp_path: Path) -> None:
    """A 3:1 reader split is written as the majority answer score."""
    scores = tmp_path / "scores.csv"
    output = tmp_path / "expert_stack_scores.csv"
    manifest = tmp_path / "expert_stack_manifest.json"
    _write_scores(
        scores,
        [
            {
                "question_id": "1",
                "truth": "1",
                "ai_bal_p1": "0.8",
                "s_赵华": "0.7",
                "s_霍媛媛": "0.7",
                "s_袁莉": "0.7",
                "s_范萍": "0.3",
            }
        ],
    )

    result = build_expert_stack(scores, output, manifest)

    assert result.scores.tolist() == [pytest.approx(0.7)]
    with output.open(encoding="utf-8", newline="") as handle:
        row = next(csv.DictReader(handle))
    assert float(row["expert_stack_oof"]) == pytest.approx(0.7)
