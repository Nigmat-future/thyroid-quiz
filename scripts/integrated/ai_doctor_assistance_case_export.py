"""Case-level exports with explicit handling of physician uncertainty."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from scripts.integrated.ai_doctor_assistance_models import AI_THRESHOLD, READERS, Case, JsonValue


def case_rows(cases: Sequence[Case], difficulties: np.ndarray) -> list[Mapping[str, JsonValue]]:
    """Create auditable per-reader records without converting abstentions into negatives."""
    rows: list[Mapping[str, JsonValue]] = []
    for case_index, case in enumerate(cases):
        for reader_index, (reader, _) in enumerate(READERS):
            doctor = case.scores[reader_index]
            doctor_abstained = bool(np.isclose(doctor, AI_THRESHOLD))
            doctor_ok = not doctor_abstained and bool((doctor > AI_THRESHOLD) == case.truth)
            ai_ok = bool((case.ai_score >= AI_THRESHOLD) == case.truth)
            fused_score = (doctor + case.ai_score) / 2
            fused_ok = not np.isclose(fused_score, AI_THRESHOLD) and bool(
                (fused_score >= AI_THRESHOLD) == case.truth
            )
            status = (
                "rescue"
                if not doctor_ok and fused_ok
                else "harm"
                if doctor_ok and not fused_ok
                else "none"
            )
            rows.append(
                {
                    "question_id": case.question_id,
                    "reader": reader,
                    "truth": case.truth,
                    "doctor_score": doctor,
                    "doctor_abstained": int(doctor_abstained),
                    "ai_score": case.ai_score,
                    "difficulty": str(difficulties[case_index, reader_index])
                    if reader_index < 4
                    else "cohort",
                    "doctor_correct": int(doctor_ok),
                    "ai_correct": int(ai_ok),
                    "fused_correct_alpha_050": int(fused_ok),
                    "rescue_or_harm_alpha_050": status,
                    "source_center": case.center,
                    "image_feedback": int(case.feedback),
                }
            )
    return rows
