"""Majority-consensus team answer from four physician scores."""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np
from sklearn.metrics import roc_auc_score

from app.services.fna import (
    ANSWER_CERTAIN_BENIGN,
    ANSWER_CERTAIN_MALIGNANT,
    ANSWER_LIKELY_BENIGN,
    ANSWER_LIKELY_MALIGNANT,
    ANSWER_UNCERTAIN,
    MALIGNANCY_SCORE_BY_ANSWER,
)

EXPERT_COLUMNS: Final = ("s_赵华", "s_霍媛媛", "s_袁莉", "s_范萍")
_MALIGNANT_ANSWERS: Final = frozenset((ANSWER_LIKELY_MALIGNANT, ANSWER_CERTAIN_MALIGNANT))
_BENIGN_ANSWERS: Final = frozenset((ANSWER_CERTAIN_BENIGN, ANSWER_LIKELY_BENIGN))
_SCORE_TO_ANSWER: Final = {score: answer for answer, score in MALIGNANCY_SCORE_BY_ANSWER.items()}


@dataclass(frozen=True, slots=True)
class StackInput:
    """Paired data required to emulate a four-reader consultation."""

    question_ids: tuple[str, ...]
    truths: np.ndarray
    ai_scores: np.ndarray
    expert_scores: np.ndarray


@dataclass(frozen=True, slots=True)
class StackResult:
    """Consultation scores and their operating summary."""

    question_ids: tuple[str, ...]
    truths: np.ndarray
    ai_scores: np.ndarray
    scores: np.ndarray
    folds: np.ndarray
    auc: float
    strict_accuracy: float

    @property
    def n(self) -> int:
        """Number of paired cases represented by the consultation stack."""
        return len(self.question_ids)


def build_expert_stack(
    input_path: Path,
    output_path: Path,
    manifest_path: Path,
    *,
    n_splits: int = 5,
    seed: int = 20_260_716,
) -> StackResult:
    """Write one majority-consensus team score per case and its auditable outputs."""
    stack_input = load_stack_input(input_path)
    result = majority_consensus_stack(stack_input)
    write_stack_outputs(result, output_path, manifest_path, n_splits=n_splits, seed=seed)
    return result


def load_stack_input(path: Path) -> StackInput:
    """Load the exact Web-2000 cases and four physician score features."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = tuple(csv.DictReader(handle))
    question_ids = tuple(_value(row, "question_id") for row in rows)
    if len(question_ids) != len(set(question_ids)):
        raise ValueError("question_id must be unique for cross-fitted stacking")
    truths = np.asarray([_binary(row, "truth") for row in rows], dtype=int)
    ai_scores = np.asarray([_finite(row, "ai_bal_p1") for row in rows], dtype=float)
    expert_scores = np.asarray(
        [[_finite(row, column) for column in EXPERT_COLUMNS] for row in rows], dtype=float
    )
    return StackInput(question_ids, truths, ai_scores, expert_scores)


def majority_consensus_stack(stack_input: StackInput) -> StackResult:
    """Map each case to the most-agreed five-class answer among four readers."""
    truths = stack_input.truths
    scores = np.asarray(
        [majority_consensus_score(row) for row in stack_input.expert_scores], dtype=float
    )
    folds = np.zeros(len(truths), dtype=int)
    return StackResult(
        stack_input.question_ids,
        truths,
        stack_input.ai_scores,
        scores,
        folds,
        float(roc_auc_score(truths, scores)),
        float(np.mean((scores >= 0.5) == truths)),
    )


def majority_consensus_score(expert_scores: np.ndarray) -> float:
    """Return the team malignancy score from four-reader majority consensus."""
    answers = tuple(_score_to_answer(float(score)) for score in expert_scores)
    counts = Counter(answers)
    top = counts.most_common()
    if top[0][1] >= 3:
        return float(MALIGNANCY_SCORE_BY_ANSWER[top[0][0]])
    return _binary_tiebreak(answers)


def _score_to_answer(score: float) -> str:
    nearest = min(_SCORE_TO_ANSWER, key=lambda value: abs(value - score))
    return _SCORE_TO_ANSWER[nearest]


def _binary_tiebreak(answers: tuple[str, ...]) -> float:
    malignant = sum(1 for answer in answers if answer in _MALIGNANT_ANSWERS)
    benign = sum(1 for answer in answers if answer in _BENIGN_ANSWERS)
    if malignant > benign:
        winner = Counter(a for a in answers if a in _MALIGNANT_ANSWERS).most_common(1)[0][0]
        return float(MALIGNANCY_SCORE_BY_ANSWER[winner])
    if benign > malignant:
        winner = Counter(a for a in answers if a in _BENIGN_ANSWERS).most_common(1)[0][0]
        return float(MALIGNANCY_SCORE_BY_ANSWER[winner])
    return float(MALIGNANCY_SCORE_BY_ANSWER[ANSWER_UNCERTAIN])


def write_stack_outputs(
    result: StackResult,
    output_path: Path,
    manifest_path: Path,
    *,
    n_splits: int,
    seed: int,
) -> None:
    """Persist single-score consultation outputs and model provenance."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=("question_id", "truth", "ai_bal_p1", "expert_stack_oof", "fold"),
        )
        writer.writeheader()
        for values in zip(
            result.question_ids,
            result.truths,
            result.ai_scores,
            result.scores,
            result.folds,
            strict=True,
        ):
            question_id, truth, ai_score, score, fold = values
            writer.writerow(
                {
                    "question_id": question_id,
                    "truth": int(truth),
                    "ai_bal_p1": float(ai_score),
                    "expert_stack_oof": float(score),
                    "fold": int(fold),
                }
            )
    payload = {
        "schema_version": 1,
        "method": "majority consensus of four readers",
        "base_features": list(EXPERT_COLUMNS),
        "ai_feature_included": False,
        "cv": {"n_splits": n_splits, "shuffle": True, "seed": seed, "used": False},
        "n": result.n,
        "class_counts": {
            "benign": int(np.sum(result.truths == 0)),
            "malignant": int(np.sum(result.truths == 1)),
        },
        "metrics": {"auc": result.auc, "strict_accuracy_at_0_5": result.strict_accuracy},
    }
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _value(row: Mapping[str | None, str | None], column: str) -> str:
    value = row.get(column)
    if value is None or not value.strip():
        raise ValueError(f"missing {column}")
    return value.strip()


def _binary(row: Mapping[str | None, str | None], column: str) -> int:
    value = _value(row, column)
    if value not in {"0", "1"}:
        raise ValueError(f"{column} must be binary")
    return int(value)


def _finite(row: Mapping[str | None, str | None], column: str) -> float:
    value = float(_value(row, column))
    if not math.isfinite(value):
        raise ValueError(f"{column} must be finite")
    return value
