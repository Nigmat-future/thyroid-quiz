"""Regression checks for the 2026-08 group-meeting figure revision."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import fitz
import pytest

from scripts.group_meeting_revision_data import (
    CANONICAL_READER,
    apply_reader_ai_routing,
    merge_duplicate_reader_accounts,
)
from scripts.group_meeting_revision_outputs import (
    InvalidFinalPdfError,
    validate_final_artifacts,
)
from scripts.nature_strength.figure1 import _metric_bar_chart
from scripts.nature_strength.models import (
    AssistanceSummary,
    ComplementarityCounts,
    DiagnosticMetrics,
    DifficultyComparison,
    ExpertTeamFigureData,
    RocComparison,
)
from scripts.pub_stratified_analysis import PubRecord


def _record(
    username: str,
    question_id: int,
    attempt_id: int,
    score: float,
) -> PubRecord:
    return PubRecord(
        username=username,
        truth=1,
        score=score,
        answer="不确定",
        years_bin="初级(<10年)",
        title_tier="初级",
        hospital_tier="三甲医院",
        region="江西",
        hospital="九江学院附属医院",
        question_id=question_id,
        attempt_id=attempt_id,
    )


def _metrics() -> DiagnosticMetrics:
    return DiagnosticMetrics(
        n=2_000,
        diagnostic_n=2_000,
        accuracy=0.8,
        auc=0.9,
        sensitivity=0.8,
        specificity=0.8,
        ppv=0.8,
        npv=0.8,
    )


def _figure_data() -> ExpertTeamFigureData:
    metrics = _metrics()
    return ExpertTeamFigureData(
        method_labels=("Expert Team", "ThyroPADA"),
        metric_labels=("Accuracy", "AUC", "Sensitivity", "Specificity", "PPV", "NPV"),
        metrics={"Expert Team": metrics, "ThyroPADA": metrics},
        team_missed_malignancies=1,
        ai_recovered_team_misses=1,
        difficulty=(
            DifficultyComparison("Easy", 90, 90),
            DifficultyComparison("Medium", 80, 80),
            DifficultyComparison("Hard", 70, 70),
        ),
        abstained_n=1,
        ai_correct_when_team_abstains=1,
        abstained_malignant_n=1,
        ai_correct_when_team_abstains_malignant=1,
        quadrants=ComplementarityCounts(1, 1, 1, 1),
        roc=RocComparison((0.0, 1.0), (0.0, 1.0), (0.0, 1.0), (0.0, 1.0), 0.9, 0.92, 0.02, 0.01),
        assistance=AssistanceSummary(1, 1, 0, metrics, metrics, metrics, metrics),
    )


def test_merge_duplicate_reader_accounts_keeps_latest_answer() -> None:
    """Given four aliases, merge identity before deduping repeated questions."""
    records = [
        _record("momo", 1, 10, 0.3),
        _record("18827971607", 1, 20, 0.7),
        _record("rfayel", 2, 30, 1.0),
        _record("other", 3, 40, 0.0),
    ]

    merged = merge_duplicate_reader_accounts(records)

    assert len(merged) == 3
    latest = next(row for row in merged if row.question_id == 1)
    assert latest.username == CANONICAL_READER
    assert latest.score == 0.7


def test_apply_reader_ai_routing_replaces_closest_ten_percent() -> None:
    """Given one reader, route only the least decisive 10% of matched cases."""
    records = [_record("reader", index, index, score / 10) for index, score in enumerate(range(10))]

    assisted = apply_reader_ai_routing(records, {index: 0.99 for index in range(10)})

    changed = [
        row for before, row in zip(records, assisted, strict=True) if before.score != row.score
    ]
    assert len(changed) == 1
    assert changed[0].question_id == 5
    assert changed[0].score == 0.99


def test_compact_metric_labels_use_full_words_without_periods() -> None:
    """Compact publication panels keep full metric names requested by reviewers."""
    axis = MagicMock()

    _metric_bar_chart(axis, _figure_data(), compact=True)

    labels = axis.set_xticklabels.call_args.args[0]
    assert labels == ("AUC", "Accuracy", "Sensitivity", "Specificity", "PPV", "NPV")
    assert all(not label.endswith(".") for label in labels)


def test_final_artifacts_reject_removed_interpretation_boxes(tmp_path: Path) -> None:
    """Given removed note-box text, final-package validation must reject its return."""
    pdf_path = tmp_path / "supplement.pdf"
    workbook_path = tmp_path / "supplement.xlsx"
    workbook_path.touch()
    document = fitz.open()
    page = document.new_page()
    page.insert_text((20, 40), "Experience split")
    document.save(pdf_path)
    document.close()

    with pytest.raises(InvalidFinalPdfError):
        validate_final_artifacts((pdf_path,), workbook_path)
