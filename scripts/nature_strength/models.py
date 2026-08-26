"""Immutable values used by the Expert Team Nature-strength figures."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

METHOD_LABELS: Final = ("Expert Team", "ThyroPADA")
METRIC_LABELS: Final = (
    "Accuracy",
    "AUC",
    "Sensitivity",
    "Specificity",
    "PPV",
    "NPV",
)
DIFFICULTY_LABELS: Final = ("Easy", "Medium", "Hard")
TEAM_ANSWER_LEVELS: Final = (0.0, 0.3, 0.5, 0.7, 1.0)
TEAM_ANSWER_LABELS: Final = (
    "certain\nbenign",
    "likely\nbenign",
    "uncertain",
    "likely\nmalignant",
    "certain\nmalignant",
)
TEAM_ANSWER_LABELS_COMPACT: Final = (
    "cert.\nbenign",
    "likely\nbenign",
    "uncert.",
    "likely\nmalig.",
    "cert.\nmalig.",
)
ROUTED_ANSWER_LEVEL: Final = 0.5


@dataclass(frozen=True, slots=True)
class DiagnosticMetrics:
    """Continuous and thresholded diagnostic metrics for one method."""

    n: int
    diagnostic_n: int
    accuracy: float
    auc: float
    sensitivity: float
    specificity: float
    ppv: float
    npv: float

    def percent_values(self) -> tuple[float, float, float, float, float, float]:
        """Return metrics in the shared display order as percentages."""
        return (
            100 * self.accuracy,
            100 * self.auc,
            100 * self.sensitivity,
            100 * self.specificity,
            100 * self.ppv,
            100 * self.npv,
        )


@dataclass(frozen=True, slots=True)
class DifficultyComparison:
    """Strict accuracy values for one pre-specified difficulty stratum."""

    label: str
    team_accuracy_pct: float
    ai_accuracy_pct: float


@dataclass(frozen=True, slots=True)
class ConditionalAuc:
    """ThyroPADA discrimination inside one level of the five-point team answer.

    The team score is constant within a level, so the team's own conditional AUC is
    0.5 by construction: the answer partitions the cohort but supplies no ranking
    inside a partition.
    """

    label: str
    compact_label: str
    level: float
    n: int
    malignant: int
    auc: float
    ci_low: float
    ci_high: float


@dataclass(frozen=True, slots=True)
class RocComparison:
    """Paired ROC coordinates and DeLong test for Expert Team versus ThyroPADA."""

    team_fpr: tuple[float, ...]
    team_tpr: tuple[float, ...]
    ai_fpr: tuple[float, ...]
    ai_tpr: tuple[float, ...]
    team_auc: float
    ai_auc: float
    delta_auc: float
    delong_p: float


@dataclass(frozen=True, slots=True)
class ComplementarityCounts:
    """The four case-level correctness quadrants for the two methods."""

    both_correct: int
    ai_only_correct: int
    team_only_correct: int
    both_wrong: int

    @property
    def total(self) -> int:
        """Return the number of paired cases represented by the quadrants."""
        return self.both_correct + self.ai_only_correct + self.team_only_correct + self.both_wrong


@dataclass(frozen=True, slots=True)
class AssistanceSummary:
    """The effect of replacing the lowest-confidence 10% of team calls with AI."""

    assisted_n: int
    rescue: int
    harm: int
    baseline: DiagnosticMetrics
    assisted: DiagnosticMetrics
    hard_team: DiagnosticMetrics
    hard_ai: DiagnosticMetrics

    @property
    def net_gain(self) -> int:
        """Return corrected minus newly harmed cases on the pre-specified route."""
        return self.rescue - self.harm


@dataclass(frozen=True, slots=True)
class ExpertTeamFigureData:
    """Complete auditable data contract for all revised Nature-strength figures."""

    method_labels: tuple[str, str]
    metric_labels: tuple[str, str, str, str, str, str]
    metrics: dict[str, DiagnosticMetrics]
    team_missed_malignancies: int
    ai_recovered_team_misses: int
    difficulty: tuple[DifficultyComparison, DifficultyComparison, DifficultyComparison]
    conditional_auc: tuple[ConditionalAuc, ...]
    abstained_n: int
    ai_correct_when_team_abstains: int
    abstained_malignant_n: int
    ai_correct_when_team_abstains_malignant: int
    quadrants: ComplementarityCounts
    roc: RocComparison
    assistance: AssistanceSummary


class MetricUnavailableError(Exception):
    """Raised when a binary metric is undefined for the supplied cohort."""

    metric_name: str

    def __init__(self, metric_name: str) -> None:
        """Store the undefined metric while preserving normal exception state."""
        self.metric_name = metric_name
        super().__init__(metric_name)

    metric_name: str

    def __str__(self) -> str:
        """Describe the unavailable metric."""
        return f"metric is unavailable for the current cohort: {self.metric_name}"
