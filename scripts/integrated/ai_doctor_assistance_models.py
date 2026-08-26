"""Domain values and immutable contracts for AI–physician assistance analysis."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, TypeAlias

import numpy as np

JsonValue: TypeAlias = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
AI_THRESHOLD: Final = 0.5
DOCTOR_POSITIVE_CUTOFF: Final = 0.5
READERS: Final = (
    ("赵华", "s_赵华"),
    ("霍媛媛", "s_霍媛媛"),
    ("袁莉", "s_袁莉"),
    ("范萍", "s_范萍"),
    ("SoftMean", "SoftMean"),
)
STRATEGIES: Final = (
    "doctor_baseline",
    "ai_reference",
    "replace_uncertain_050",
    "low_confidence_10",
    "low_confidence_25",
    "low_confidence_50",
    "disagreement_escalation",
    "fusion_alpha_025",
    "fusion_alpha_050",
    "fusion_alpha_075",
)
CASE_FIELDS: Final = (
    "question_id",
    "reader",
    "truth",
    "doctor_score",
    "doctor_abstained",
    "ai_score",
    "difficulty",
    "doctor_correct",
    "ai_correct",
    "fused_correct_alpha_050",
    "rescue_or_harm_alpha_050",
    "source_center",
    "image_feedback",
)


@dataclass(frozen=True, slots=True)
class Case:
    """One complete paired case from the strict Web-2000 cohort."""

    question_id: str
    truth: int
    ai_score: float
    scores: tuple[float, ...]
    center: str
    feedback: bool


@dataclass(frozen=True, slots=True)
class PolicyOutcome:
    """A pre-defined assistance rule's scores, routing coverage, and binary decisions."""

    scores: np.ndarray
    selected: np.ndarray
    predictions: np.ndarray
    abstained: np.ndarray


@dataclass(frozen=True, slots=True)
class Metrics:
    """Continuous-score discrimination and explicitly defined binary performance."""

    n: int
    diagnostic_n: int
    diagnostic_coverage: float | None
    auc: float | None
    accuracy: float | None
    sensitivity: float | None
    specificity: float | None
    ppv: float | None
    npv: float | None
