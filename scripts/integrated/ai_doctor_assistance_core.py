"""Stable compatibility facade for the modular AI–physician assistance analysis."""

from scripts.integrated.ai_doctor_assistance_analysis import (
    expert_matrix,
    loo_difficulty,
    reader_arrays,
    run_analysis,
)
from scripts.integrated.ai_doctor_assistance_io import load_cases
from scripts.integrated.ai_doctor_assistance_policy import (
    apply_policy,
    quadrant_counts,
    rescue_harm,
)

__all__ = (
    "apply_policy",
    "expert_matrix",
    "load_cases",
    "loo_difficulty",
    "quadrant_counts",
    "reader_arrays",
    "rescue_harm",
    "run_analysis",
)
