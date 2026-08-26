"""Typed data loading and metrics for the paired performance-comparison figure."""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np

EXPERTS: Final = ("赵华", "霍媛媛", "袁莉", "范萍")


@dataclass(frozen=True, slots=True)
class ScoreRecord:
    """One paired AI and expert-team prediction."""

    truth: int
    ai_score: float
    team_score: float


@dataclass(frozen=True, slots=True)
class CaseRecord:
    """One reader-level result on a paired Web-2000 case."""

    reader: str
    truth: int
    doctor_score: float
    ai_score: float
    difficulty: str
    doctor_correct: bool
    ai_correct: bool


@dataclass(frozen=True, slots=True)
class AucStats:
    """Precomputed paired expert-team comparison statistics."""

    team_auc: float
    team_ci: tuple[float, float]
    ai_auc: float
    ai_ci: tuple[float, float]
    delta_auc: float
    delong_p: float
    malignant_count: int


def load_scores(path: Path) -> tuple[ScoreRecord, ...]:
    """Load one AI and one consensus score for every paired case."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return tuple(
            ScoreRecord(
                int(row["truth"]),
                float(row["ai_bal_p1"]),
                float(row["expert_stack_oof"]),
            )
            for row in csv.DictReader(handle)
        )


def load_cases(path: Path) -> tuple[CaseRecord, ...]:
    """Load paired AI and reader results, retaining the four named experts only."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return tuple(
            CaseRecord(
                reader=row["reader"],
                truth=int(row["truth"]),
                doctor_score=float(row["doctor_score"]),
                ai_score=float(row["ai_score"]),
                difficulty=row["difficulty"],
                doctor_correct=row["doctor_correct"] == "1",
                ai_correct=row["ai_correct"] == "1",
            )
            for row in csv.DictReader(handle)
            if row["reader"] in EXPERTS
        )


def load_stats(path: Path) -> AucStats:
    """Load the precomputed paired-bootstrap and DeLong AUC statistics."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    team_ci = payload["expert_stack"]["auc_ci95_bootstrap"]
    ai_ci = payload["thyropada"]["auc_ci95_bootstrap"]
    return AucStats(
        team_auc=float(payload["expert_stack"]["auc"]),
        team_ci=(float(team_ci[0]), float(team_ci[1])),
        ai_auc=float(payload["thyropada"]["auc"]),
        ai_ci=(float(ai_ci[0]), float(ai_ci[1])),
        delta_auc=float(payload["difference"]["auc_thyropada_minus_expert_stack"]),
        delong_p=float(payload["delong"]["p_value"]),
        malignant_count=int(payload["malignant"]),
    )


def roc_points(
    truths: Sequence[int], scores: Sequence[float]
) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Return ROC coordinates while treating tied scores as one threshold."""
    positives = sum(truths)
    negatives = len(truths) - positives
    ordered = sorted(zip(scores, truths, strict=True), key=lambda item: item[0], reverse=True)
    true_positive = false_positive = index = 0
    fpr, tpr = [0.0], [0.0]
    while index < len(ordered):
        score = ordered[index][0]
        while index < len(ordered) and ordered[index][0] == score:
            if ordered[index][1] == 1:
                true_positive += 1
            else:
                false_positive += 1
            index += 1
        fpr.append(false_positive / negatives)
        tpr.append(true_positive / positives)
    return tuple(fpr), tuple(tpr)


def auc(truths: Sequence[int], scores: Sequence[float]) -> float:
    """Calculate AUC with half credit for score ties."""
    positives = [score for truth, score in zip(truths, scores, strict=True) if truth == 1]
    negatives = [score for truth, score in zip(truths, scores, strict=True) if truth == 0]
    wins = sum(
        1.0 if positive > negative else 0.5 if positive == negative else 0.0
        for positive in positives
        for negative in negatives
    )
    return wins / (len(positives) * len(negatives))


def correct_rate(records: Sequence[CaseRecord], difficulty: str, *, doctor: bool) -> float:
    """Calculate strict accuracy for one difficulty tier and decision-maker."""
    values = [
        record.doctor_correct if doctor else record.ai_correct
        for record in records
        if record.difficulty == difficulty
    ]
    return float(np.mean(values))


def operating_point(records: Sequence[CaseRecord], *, doctor: bool) -> tuple[float, float]:
    """Return specificity and sensitivity, excluding doctor abstentions."""
    selected = tuple(record for record in records if not doctor or record.doctor_score != 0.5)
    predictions = tuple(
        (record.doctor_score if doctor else record.ai_score) >= 0.5 for record in selected
    )
    return sensitivity_specificity(tuple(record.truth for record in selected), predictions)


def operating_scores(records: Sequence[ScoreRecord], *, team: bool) -> tuple[float, float]:
    """Return specificity and sensitivity for paired AI or team scores."""
    values = tuple(record.team_score if team else record.ai_score for record in records)
    return sensitivity_specificity(
        tuple(record.truth for record in records),
        tuple(value >= 0.5 for value in values),
    )


def sensitivity_specificity(
    truths: Sequence[int], predictions: Sequence[bool]
) -> tuple[float, float]:
    """Return specificity followed by sensitivity for Boolean predictions."""
    positives = [
        prediction for truth, prediction in zip(truths, predictions, strict=True) if truth == 1
    ]
    negatives = [
        prediction for truth, prediction in zip(truths, predictions, strict=True) if truth == 0
    ]
    return 1 - float(np.mean(negatives)), float(np.mean(positives))
