"""Case-level audit rows for one stacked physician consultation output."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from scripts.integrated.ai_doctor_assistance_models import JsonValue, PolicyOutcome


def case_rows(
    ids: np.ndarray,
    truths: np.ndarray,
    team_scores: np.ndarray,
    ai_scores: np.ndarray,
    difficulties: np.ndarray,
    outcomes: Mapping[str, PolicyOutcome],
) -> list[Mapping[str, JsonValue]]:
    """Build one auditable AI-versus-team record for every paired case."""
    team = outcomes["team_baseline"]
    ai = outcomes["ai_reference"]
    values = zip(
        ids,
        truths,
        team_scores,
        ai_scores,
        difficulties,
        team.predictions,
        ai.predictions,
        strict=True,
    )
    return [_row(value) for value in values]


def _row(values: tuple[object, ...]) -> Mapping[str, JsonValue]:
    question_id, truth, team_score, ai_score, difficulty, team_prediction, ai_prediction = values
    return {
        "question_id": str(question_id),
        "truth": int(truth),
        "expert_stack_oof": float(team_score),
        "ai_bal_p1": float(ai_score),
        "difficulty": str(difficulty),
        "team_correct": int(team_prediction == truth),
        "ai_correct": int(ai_prediction == truth),
    }
