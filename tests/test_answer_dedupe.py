"""Tests for physician×question answer dedupe (2100 → 2000)."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.answer_dedupe import BANK_QUESTION_N, dedupe_latest_per_question


@dataclass
class _Row:
    username: str
    question_id: int
    attempt_id: int
    score: float


def test_dedupe_keeps_latest_attempt_per_question():
    rows = [
        _Row("u1", 1, attempt_id=10, score=0.3),
        _Row("u1", 1, attempt_id=20, score=0.7),  # keep
        _Row("u1", 2, attempt_id=10, score=0.5),
        _Row("u2", 1, attempt_id=5, score=1.0),
    ]
    out = dedupe_latest_per_question(
        rows,
        username_of=lambda r: r.username,
        question_id_of=lambda r: r.question_id,
        attempt_id_of=lambda r: r.attempt_id,
    )
    by = {(r.username, r.question_id): r for r in out}
    assert len(out) == 3
    assert by[("u1", 1)].score == 0.7
    assert by[("u1", 1)].attempt_id == 20
    assert by[("u2", 1)].score == 1.0


def test_bank_size_constant():
    assert BANK_QUESTION_N == 2000
