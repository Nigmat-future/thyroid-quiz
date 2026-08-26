"""Compatibility facade for paired ThyroPADA figure calculations."""

from scripts.integrated.thyropada_figure_cohort import load_paired_cohort
from scripts.integrated.thyropada_figure_direct_metrics import (
    MODEL_LABELS,
    direct_comparison,
    operating_point,
)
from scripts.integrated.thyropada_figure_statistics import auc, paired_auc_difference
from scripts.integrated.thyropada_figure_types import (
    CohortDataError,
    CohortRecord,
    DirectMetric,
    OperatingPoint,
    PairedAucDifference,
)

__all__ = (
    "CohortDataError",
    "CohortRecord",
    "DirectMetric",
    "MODEL_LABELS",
    "OperatingPoint",
    "PairedAucDifference",
    "auc",
    "direct_comparison",
    "load_paired_cohort",
    "operating_point",
    "paired_auc_difference",
)
