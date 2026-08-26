"""Canonical paired Web-2000 cohort loading for ThyroPADA figures."""

from __future__ import annotations

import csv
from collections.abc import Mapping
from pathlib import Path

from scripts.integrated.thyropada_figure_types import CohortDataError, CohortRecord


def load_paired_cohort(path: Path) -> tuple[CohortRecord, ...]:
    """Load the strict paired cohort from the canonical four-expert score CSV."""
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = tuple(csv.DictReader(handle))
    records = tuple(_record_from_row(row) for row in rows)
    question_ids = tuple(record.question_id for record in records)
    if len(question_ids) != len(set(question_ids)):
        raise CohortDataError("question_id", "duplicate")
    return records


def _record_from_row(row: Mapping[str | None, str | None]) -> CohortRecord:
    return CohortRecord(
        question_id=int(_required(row, "question_id")),
        truth=int(_required(row, "truth")),
        ai_score=float(_required(row, "ai_bal_p1")),
        soft_mean=float(_required(row, "SoftMean")),
        zhao_hua=float(_required(row, "s_赵华")),
        huo_yuan_yuan=float(_required(row, "s_霍媛媛")),
        yuan_li=float(_required(row, "s_袁莉")),
        fan_ping=float(_required(row, "s_范萍")),
    )


def _required(row: Mapping[str | None, str | None], field: str) -> str:
    value = row.get(field)
    if value is None or not value.strip():
        raise CohortDataError(field, value)
    return value
