"""Per-reader descriptive summaries for the AI–physician assistance export."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

import numpy as np

from scripts.integrated.ai_doctor_assistance_models import READERS, Case, JsonValue
from scripts.integrated.ai_doctor_assistance_policy import (
    apply_policy,
    metrics_row,
    quadrant_counts,
    score_metrics,
)

ReaderArrays = Callable[
    [Sequence[Case], str], tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]
]


def reader_summary(
    cases: Sequence[Case], difficulties: np.ndarray, array_for_reader: ReaderArrays
) -> Mapping[str, JsonValue]:
    """Return comparable baseline AI and physician summaries for every reader."""
    summaries: dict[str, JsonValue] = {}
    for index, (reader, _) in enumerate(READERS):
        truths, doctor, ai, _ = array_for_reader(cases, reader)
        doctor_outcome = apply_policy(
            "doctor_baseline", doctor, ai, np.arange(len(cases)).astype(str)
        )
        ai_outcome = apply_policy("ai_reference", doctor, ai, np.arange(len(cases)).astype(str))
        counts = (
            {
                label: int(np.sum(difficulties[:, index] == label))
                for label in ("easy", "mid", "hard")
            }
            if index < 4
            else {"cohort": len(cases)}
        )
        summaries[reader] = {
            "n": len(cases),
            "doctor_metrics": metrics_row(
                score_metrics(
                    truths,
                    doctor,
                    doctor_outcome.predictions,
                    doctor_outcome.abstained,
                )
            ),
            "ai_metrics": metrics_row(
                score_metrics(truths, ai, ai_outcome.predictions, ai_outcome.abstained)
            ),
            "quadrants": quadrant_counts(truths, doctor, ai),
            "doctor_uncertain_n": int(np.sum(doctor_outcome.abstained)),
            "doctor_uncertain_rate": float(np.mean(doctor_outcome.abstained)),
            "difficulty": "loo_other_three_experts" if index < 4 else "cohort_only",
            "difficulty_counts": counts,
        }
    return summaries
