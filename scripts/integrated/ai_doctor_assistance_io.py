"""Input parsing and traceable CSV exports for AI–physician assistance analysis."""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path

from scripts.integrated.ai_doctor_assistance_models import READERS, Case, JsonValue


def load_centers(path: Path) -> Mapping[str, str]:
    """Load optional question-to-centre metadata without changing the primary cohort."""
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return {
            question_id: (row.get("center") or "").strip()
            for row in csv.DictReader(handle)
            if (question_id := (row.get("question_id") or "").strip())
        }


def load_feedback(path: Path) -> frozenset[str]:
    """Load optional feedback IDs for descriptive sensitivity labelling."""
    if not path.exists():
        return frozenset()
    payload = json.loads(path.read_text(encoding="utf-8"))
    return frozenset(str(item) for item in payload) if isinstance(payload, list) else frozenset()


def load_cases(
    path: Path, centers: Mapping[str, str], feedback_ids: frozenset[str]
) -> tuple[Case, ...]:
    """Read only complete AI-plus-five-reader cases from the canonical score matrix."""
    cases: list[Case] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            question_id = (row.get("question_id") or "").strip()
            truth = _number(row, "truth")
            ai_score = _number(row, "ai_bal_p1")
            scores = tuple(_number(row, column) for _, column in READERS)
            if (
                not question_id
                or truth not in (0.0, 1.0)
                or ai_score is None
                or any(score is None for score in scores)
            ):
                continue
            cases.append(
                Case(
                    question_id=question_id,
                    truth=int(truth),
                    ai_score=ai_score,
                    scores=tuple(float(score) for score in scores if score is not None),
                    center=centers.get(question_id, ""),
                    feedback=question_id in feedback_ids,
                )
            )
    return tuple(cases)


def write_csv(path: Path, fields: Sequence[str], rows: Sequence[Mapping[str, JsonValue]]) -> None:
    """Write a UTF-8 source-data table with a fixed field order."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _number(row: Mapping[str, str | None], column: str) -> float | None:
    value = (row.get(column) or "").strip()
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None
