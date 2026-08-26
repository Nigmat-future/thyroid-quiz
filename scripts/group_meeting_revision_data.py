# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "scipy"]
# ///
"""Identity correction and pre-specified AI-routing data for revised figures."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from app.services.answer_dedupe import dedupe_latest_per_question
from app.services.pub_strat_stats import _points_to_auc
from app.services.reader_identity import (
    CANONICAL_USERNAME,
    canonicalize_username,
)
from scripts.pub_stratified_analysis import PubRecord

CANONICAL_READER: Final = "merged_jiujiang_reader"


@dataclass(frozen=True, slots=True)
class InvalidCoverageError(Exception):
    """AI-routing coverage falls outside the supported interval."""

    coverage: float

    def __str__(self) -> str:
        return f"coverage must be within (0, 1], got {self.coverage}"


@dataclass(frozen=True, slots=True)
class UndefinedAucError(Exception):
    """A requested stratum lacks both outcome classes."""

    label: str

    def __str__(self) -> str:
        return f"AUC undefined for {self.label}"


@dataclass(frozen=True, slots=True)
class AssistanceEffect:
    """AUC before and after routing 10% least-decisive answers to ThyroPADA."""

    label: str
    n_physicians: int
    n_answers: int
    baseline_auc: float
    assisted_auc: float

    @property
    def delta_auc(self) -> float:
        """Return assisted minus baseline AUC."""
        return self.assisted_auc - self.baseline_auc


def merge_duplicate_reader_accounts(records: Sequence[PubRecord]) -> list[PubRecord]:
    """Merge four confirmed aliases, then keep latest response per unique question."""
    canonical = [
        replace(record, username=CANONICAL_READER)
        if record.username == CANONICAL_READER
        or canonicalize_username(record.username) == CANONICAL_USERNAME
        else record
        for record in records
    ]
    return dedupe_latest_per_question(
        canonical,
        username_of=lambda record: record.username,
        question_id_of=lambda record: record.question_id,
        attempt_id_of=lambda record: record.attempt_id,
    )


def apply_reader_ai_routing(
    records: Sequence[PubRecord],
    ai_scores: Mapping[int, float],
    *,
    coverage: float = 0.10,
) -> list[PubRecord]:
    """Replace each reader's least-decisive matched scores for AUC-only analysis."""
    if not 0 < coverage <= 1:
        raise InvalidCoverageError(coverage)
    by_reader: dict[str, list[PubRecord]] = defaultdict(list)
    for record in records:
        if record.question_id in ai_scores:
            by_reader[record.username].append(record)

    routed: set[tuple[str, int]] = set()
    for username, matched in by_reader.items():
        count = math.ceil(len(matched) * coverage)
        ranked = sorted(matched, key=lambda record: abs(record.score - 0.5))
        routed.update((username, record.question_id) for record in ranked[:count])

    return [
        replace(record, score=ai_scores[record.question_id])
        if (record.username, record.question_id) in routed
        else record
        for record in records
    ]


def assistance_effect(
    label: str,
    baseline: Sequence[PubRecord],
    assisted: Sequence[PubRecord],
) -> AssistanceEffect:
    """Summarize one matched stratum without changing thresholded outcomes."""
    baseline_auc = _points_to_auc([(record.truth, record.score) for record in baseline])
    assisted_auc = _points_to_auc([(record.truth, record.score) for record in assisted])
    if baseline_auc is None or assisted_auc is None:
        raise UndefinedAucError(label)
    return AssistanceEffect(
        label=label,
        n_physicians=len({record.username for record in baseline}),
        n_answers=len(baseline),
        baseline_auc=baseline_auc,
        assisted_auc=assisted_auc,
    )
