"""Pre-specified AI assistance policies for one stacked four-doctor consultation score."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Final

import numpy as np

from scripts.integrated.ai_doctor_assistance_io import write_csv
from scripts.integrated.ai_doctor_assistance_models import JsonValue, PolicyOutcome
from scripts.integrated.ai_doctor_assistance_policy import (
    apply_policy,
    metrics_row,
    rescue_harm,
    score_metrics,
)
from scripts.integrated.expert_stack_assistance_cases import case_rows

EXPERT_COLUMNS: Final = ("s_赵华", "s_霍媛媛", "s_袁莉", "s_范萍")
TEAM_POLICIES: Final = (
    ("team_baseline", "doctor_baseline"),
    ("ai_reference", "ai_reference"),
    ("low_confidence_10", "low_confidence_10"),
    ("low_confidence_25", "low_confidence_25"),
    ("low_confidence_50", "low_confidence_50"),
    ("fusion_alpha_025", "fusion_alpha_025"),
    ("fusion_alpha_050", "fusion_alpha_050"),
    ("fusion_alpha_075", "fusion_alpha_075"),
)
METRIC_FIELDS: Final = (
    "strategy",
    "reader",
    "stratum",
    "n",
    "diagnostic_n",
    "diagnostic_coverage",
    "coverage",
    "assisted_n",
    "rescue",
    "harm",
    "net_gain",
    "net_correct_per_100_assisted",
    "auc",
    "accuracy",
    "sensitivity",
    "specificity",
    "ppv",
    "npv",
)


def run_team_assistance(
    stack_path: Path, raw_path: Path, output_dir: Path
) -> Mapping[str, JsonValue]:
    """Evaluate fixed AI routes for the cross-fitted expert consultation answer."""
    ids, truths, team_scores, ai_scores, difficulties = _load_inputs(stack_path, raw_path)
    outcomes = {
        name: apply_policy(policy, team_scores, ai_scores, ids) for name, policy in TEAM_POLICIES
    }
    metrics = _metric_rows(ids, truths, team_scores, difficulties, outcomes)
    cases = case_rows(ids, truths, team_scores, ai_scores, difficulties, outcomes)
    payload: Mapping[str, JsonValue] = {
        "analysis": "AI-assisted Expert Team (four-reader consensus)",
        "n": len(ids),
        "team_definition": {
            "reader": "Expert Team",
            "method": "four-reader consensus",
            "base_features": list(EXPERT_COLUMNS),
            "ai_feature_included": False,
        },
        "difficulty_definition": "Mean abs(four doctor scores - 0.5), split into stable terciles.",
        "policy_definition": {
            "low_confidence": "Route fixed 10/25/50% closest team scores to 0.5 to AI.",
            "fusion": "Fixed score fusion; no label-dependent selection.",
            "accuracy": (
                "Strict all-case accuracy; a team score of 0.5 is an abstention for "
                "thresholded metrics."
            ),
        },
    }
    write_csv(output_dir / "expert_stack_strategy_metrics.csv", METRIC_FIELDS, metrics)
    write_csv(
        output_dir / "expert_stack_case_level.csv",
        (
            "question_id",
            "truth",
            "expert_stack_oof",
            "ai_bal_p1",
            "difficulty",
            "team_correct",
            "ai_correct",
        ),
        cases,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "expert_stack_assistance.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload


def _load_inputs(
    stack_path: Path, raw_path: Path
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    raw_by_id = _raw_rows(raw_path)
    ids: list[str] = []
    truths: list[int] = []
    team_scores: list[float] = []
    ai_scores: list[float] = []
    distances: list[float] = []
    with stack_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            question_id = _text(row, "question_id")
            raw = raw_by_id[question_id]
            truth = int(_text(row, "truth"))
            if truth != int(_text(raw, "truth")):
                raise ValueError(f"truth disagreement for question_id={question_id}")
            ids.append(question_id)
            truths.append(truth)
            team_scores.append(float(_text(row, "expert_stack_oof")))
            ai_scores.append(float(_text(row, "ai_bal_p1")))
            distances.append(
                np.mean([abs(float(_text(raw, column)) - 0.5) for column in EXPERT_COLUMNS])
            )
    question_ids = np.asarray(ids, dtype=str)
    return (
        question_ids,
        np.asarray(truths, dtype=int),
        np.asarray(team_scores, dtype=float),
        np.asarray(ai_scores, dtype=float),
        _difficulty(np.asarray(distances, dtype=float), question_ids),
    )


def _raw_rows(path: Path) -> Mapping[str, Mapping[str | None, str | None]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = tuple(csv.DictReader(handle))
    return {_text(row, "question_id"): row for row in rows}


def _metric_rows(
    ids: np.ndarray,
    truths: np.ndarray,
    team_scores: np.ndarray,
    difficulties: np.ndarray,
    outcomes: Mapping[str, PolicyOutcome],
) -> list[Mapping[str, JsonValue]]:
    rows: list[Mapping[str, JsonValue]] = []
    for stratum, mask in [("all", np.ones(len(ids), dtype=bool))] + [
        (label, difficulties == label) for label in ("easy", "mid", "hard")
    ]:
        for name, outcome in outcomes.items():
            count = int(np.sum(mask))
            assisted = int(np.sum(outcome.selected[mask]))
            rescue, harm = rescue_harm(
                truths[mask],
                team_scores[mask],
                outcome.predictions[mask],
                outcome.abstained[mask],
            )
            rows.append(
                {
                    "strategy": name,
                    "reader": "Expert Team",
                    "stratum": stratum,
                    "coverage": assisted / count if count else None,
                    "assisted_n": assisted,
                    "rescue": rescue,
                    "harm": harm,
                    "net_gain": rescue - harm,
                    "net_correct_per_100_assisted": 100 * (rescue - harm) / assisted
                    if assisted
                    else None,
                    **metrics_row(
                        score_metrics(
                            truths[mask],
                            outcome.scores[mask],
                            outcome.predictions[mask],
                            outcome.abstained[mask],
                        )
                    ),
                }
            )
    return rows


def _difficulty(distances: np.ndarray, ids: np.ndarray) -> np.ndarray:
    labels = np.empty(len(ids), dtype="<U4")
    for rank, index in enumerate(np.lexsort((ids, distances))):
        labels[index] = ("hard", "mid", "easy")[min(2, 3 * rank // len(ids))]
    return labels


def _text(row: Mapping[str | None, str | None], column: str) -> str:
    value = row.get(column)
    if value is None or not value.strip():
        raise ValueError(f"missing {column}")
    return value.strip()
