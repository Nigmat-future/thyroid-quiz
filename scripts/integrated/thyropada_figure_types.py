"""Immutable data contracts for the paired ThyroPADA figure calculations."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CohortRecord:
    """One paired Web-2000 case with AI and four expert scores."""

    question_id: int
    truth: int
    ai_score: float
    soft_mean: float
    zhao_hua: float
    huo_yuan_yuan: float
    yuan_li: float
    fan_ping: float


@dataclass(frozen=True, slots=True)
class OperatingPoint:
    """Threshold-based diagnostic performance at a pre-specified threshold."""

    accuracy: float
    sensitivity: float
    specificity: float
    ppv: float
    npv: float


@dataclass(frozen=True, slots=True)
class DirectMetric:
    """AUC with bootstrap interval plus a fixed-threshold operating point."""

    n: int
    auc: float
    auc_ci_low: float
    auc_ci_high: float
    operating_point: OperatingPoint


@dataclass(frozen=True, slots=True)
class PairedAucDifference:
    """Paired AUC difference with a case-resampling confidence interval."""

    delta_auc: float
    ci_low: float
    ci_high: float


@dataclass(frozen=True, slots=True)
class CohortDataError(ValueError):
    """Raised when a required paired-cohort field is missing or invalid."""

    field: str
    value: str | None

    def __str__(self) -> str:
        return f"invalid cohort value for {self.field}: {self.value!r}"
