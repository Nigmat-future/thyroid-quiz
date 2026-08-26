"""Case-level assistance analysis and source-data export orchestration."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np

from scripts.integrated.ai_doctor_assistance_case_export import case_rows
from scripts.integrated.ai_doctor_assistance_io import (
    load_cases,
    load_centers,
    load_feedback,
    write_csv,
)
from scripts.integrated.ai_doctor_assistance_models import (
    AI_THRESHOLD,
    CASE_FIELDS,
    READERS,
    STRATEGIES,
    Case,
    JsonValue,
)
from scripts.integrated.ai_doctor_assistance_policy import (
    apply_policy,
    metrics_row,
    rescue_harm,
    score_metrics,
)
from scripts.integrated.ai_doctor_assistance_summary import reader_summary


def reader_arrays(
    cases: Sequence[Case], reader: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Extract truth, reader score, AI score, and stable IDs for a named reader."""
    index = tuple(name for name, _ in READERS).index(reader)
    return (
        np.asarray([case.truth for case in cases], dtype=int),
        np.asarray([case.scores[index] for case in cases], dtype=float),
        np.asarray([case.ai_score for case in cases], dtype=float),
        np.asarray([case.question_id for case in cases], dtype=str),
    )


def expert_matrix(cases: Sequence[Case]) -> np.ndarray:
    """Return a case-by-four-expert score matrix for leave-one-reader-out difficulty."""
    return np.asarray([case.scores[:4] for case in cases], dtype=float).reshape(len(cases), 4)


def loo_difficulty(expert_scores: np.ndarray, question_ids: np.ndarray) -> np.ndarray:
    """Assign hard/mid/easy terciles from the other three readers' confidence only."""
    count = len(expert_scores)
    labels = np.empty((count, 4), dtype="<U6")
    if not count:
        return labels
    for reader_index in range(4):
        distance = np.mean(
            np.abs(np.delete(expert_scores, reader_index, axis=1) - AI_THRESHOLD), axis=1
        )
        for rank, case_index in enumerate(np.lexsort((question_ids, distance))):
            labels[case_index, reader_index] = ("hard", "mid", "easy")[min(2, 3 * rank // count)]
    return labels


def run_analysis(
    scores_path: Path, centers_path: Path, feedback_path: Path, output_dir: Path
) -> Mapping[str, JsonValue]:
    """Generate fixed-policy assistance summaries without re-defining the primary cohort."""
    cases = load_cases(scores_path, load_centers(centers_path), load_feedback(feedback_path))
    ids = np.asarray([case.question_id for case in cases], dtype=str)
    difficulties = loo_difficulty(expert_matrix(cases), ids)
    payload: Mapping[str, JsonValue] = {
        "analysis": "AI+医生辅助策略病例级分析",
        "n": len(cases),
        "threshold": AI_THRESHOLD,
        "threshold_definitions": {
            "doctor_baseline": (
                "doctor_score > 0.5; score=0.5 is uncertain and not automatically malignant"
            ),
            "ai_probability": "ai_score >= 0.5",
            "fixed_fusion": "fused_score >= 0.5",
            "metric_accounting": (
                "Accuracy is strict across all cases, so abstentions are not correct; "
                "sensitivity/specificity/PPV/NPV exclude abstained cases."
            ),
        },
        "ai_source": {
            "column": "ai_bal_p1",
            "model": "ThyroPADA",
            "reported_auc": "0.92+",
            "input": scores_path.name,
        },
        "difficulty_definition": {
            "experts": (
                "Each expert uses the other three experts' mean abs(score-0.5); "
                "lower distance is harder."
            ),
            "softmean": "SoftMean is cohort-level only and is not called leave-one-out.",
        },
        "predefined_policies": {
            "replace_uncertain_050": "Replace a doctor score of exactly 0.5 with AI.",
            "low_confidence_10/25/50": (
                "Route fixed low-confidence coverages by abs(doctor_score-0.5)."
            ),
            "disagreement_escalation": (
                "Flag AI-doctor direction disagreement without replacing the doctor decision."
            ),
            "fusion_alpha_025/050/075": (
                "fused=alpha*AI+(1-alpha)*doctor; alpha is fixed before outcome evaluation."
            ),
        },
        "readers": reader_summary(cases, difficulties, reader_arrays),
    }
    write_csv(
        output_dir / "ai_doctor_case_level_lift.csv", CASE_FIELDS, case_rows(cases, difficulties)
    )
    write_csv(
        output_dir / "ai_doctor_strategy_metrics.csv",
        (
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
        ),
        _strategy_rows(cases, difficulties),
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "ai_doctor_assistance.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload


def _strategy_rows(
    cases: Sequence[Case], difficulties: np.ndarray
) -> list[Mapping[str, JsonValue]]:
    rows: list[Mapping[str, JsonValue]] = []
    for reader_index, (reader, _) in enumerate(READERS):
        truths, doctor, ai, ids = reader_arrays(cases, reader)
        strata: list[tuple[str, np.ndarray]] = [("all", np.ones(len(cases), dtype=bool))]
        if reader_index < 4:
            strata.extend(
                (label, difficulties[:, reader_index] == label) for label in ("easy", "mid", "hard")
            )
        outcomes = {strategy: apply_policy(strategy, doctor, ai, ids) for strategy in STRATEGIES}
        for stratum, mask in strata:
            for strategy, outcome in outcomes.items():
                count = int(np.sum(mask))
                assisted = int(np.sum(outcome.selected[mask]))
                rescue, harm = rescue_harm(
                    truths[mask],
                    doctor[mask],
                    outcome.predictions[mask],
                    outcome.abstained[mask],
                )
                rows.append(
                    {
                        "strategy": strategy,
                        "reader": reader,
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
