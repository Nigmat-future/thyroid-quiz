"""Pure cohort-integrity and crosswalk calculations for the audit CLI."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

CsvRow = Mapping[str | None, str | None]


def field(row: CsvRow, column: str) -> str:
    """Normalize a text field while removing source-file NUL corruption."""
    return (row.get(column) or "").replace("\x00", "").strip()


def number(value: str) -> float | None:
    """Return a finite numeric score, or None for missing/invalid input."""
    if not value:
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def records(
    rows: Sequence[CsvRow], truth_column: str | None
) -> tuple[set[str], dict[str, set[str]]]:
    """Collect unique IDs and any valid truth labels associated with each ID."""
    ids: set[str] = set()
    labels: dict[str, set[str]] = {}
    for row in rows:
        question_id = field(row, "question_id")
        if not question_id:
            continue
        ids.add(question_id)
        truth = field(row, truth_column) if truth_column else ""
        if truth in {"0", "1"}:
            labels.setdefault(question_id, set()).add(truth)
    return ids, labels


def score_summary(rows: Sequence[CsvRow], column: str) -> dict[str, bool | int]:
    """Count usable, missing, and invalid scores without imputing them."""
    values = [field(row, column) for row in rows]
    parsed = [value for value in values if number(value) is not None]
    return {
        "available": True,
        "usable_n": len(parsed),
        "missing_n": sum(not value for value in values),
        "invalid_n": sum(bool(value) and number(value) is None for value in values),
    }


def auc(rows: Sequence[CsvRow], column: str) -> float | None:
    """Compute empirical AUC over available primary-cohort scores."""
    pairs = [
        (score, int(field(row, "truth")))
        for row in rows
        if field(row, "truth") in {"0", "1"}
        if (score := number(field(row, column))) is not None
    ]
    positive_n = sum(truth == 1 for _, truth in pairs)
    negative_n = len(pairs) - positive_n
    if not positive_n or not negative_n:
        return None
    ordered, rank_sum, start = sorted(pairs), 0.0, 0
    while start < len(ordered):
        end = start + 1
        while end < len(ordered) and ordered[end][0] == ordered[start][0]:
            end += 1
        rank_sum += (start + 1 + end) / 2 * sum(truth == 1 for _, truth in ordered[start:end])
        start = end
    return (rank_sum - positive_n * (positive_n + 1) / 2) / (positive_n * negative_n)


def crosswalk(
    primary_ids: set[str],
    primary_labels: Mapping[str, set[str]],
    primary_is_unique: bool,
    rows: Sequence[CsvRow],
    truth_column: str | None,
    score_limitation: str,
) -> dict[str, object]:
    """State exactly which same-case conclusions each auxiliary source supports."""
    source_ids, source_labels = records(rows, truth_column)
    overlap = primary_ids & source_ids
    comparisons = [
        (primary_labels.get(question_id, set()), source_labels.get(question_id, set()))
        for question_id in overlap
    ]
    comparisons = [pair for pair in comparisons if len(pair[0]) == len(pair[1]) == 1]
    agree_n = sum(primary == source for primary, source in comparisons)
    case_pairable = (
        bool(overlap)
        and primary_is_unique
        and truth_column is not None
        and len(comparisons) == len(overlap)
        and agree_n == len(overlap)
    )
    return {
        "source_row_n": len(rows),
        "source_question_id_n": len(source_ids),
        "intersection_n": len(overlap),
        "truth_checkable": truth_column is not None,
        "truth_comparable_n": len(comparisons),
        "truth_agree_n": agree_n,
        "truth_disagree_n": len(comparisons) - agree_n,
        "source_truth_conflict_n": sum(len(values) > 1 for values in source_labels.values()),
        "pairing": {
            "case_truth_directly_pairable": case_pairable,
            "score_directly_pairable": False,
            "score_limitation": score_limitation,
        },
    }
