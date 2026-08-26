"""Deduplicate quiz answers: one row per physician × question (latest attempt wins).

The FNA bank is 2000 unique items (20×100). A few physicians historically had a
duplicate submitted batch (~2100 rows); analysis/figures must keep the latest
attempt per question so each physician contributes at most 2000 items.
"""

from __future__ import annotations

from typing import TypeVar

T = TypeVar("T")

BANK_QUESTION_N = 2000


def dedupe_latest_per_question(
    rows: list[T],
    *,
    username_of,
    question_id_of,
    attempt_id_of,
) -> list[T]:
    """Keep the row with the largest attempt_id for each (username, question_id)."""
    best: dict[tuple[str, int], tuple[int, T]] = {}
    for row in rows:
        key = (str(username_of(row)), int(question_id_of(row)))
        aid = int(attempt_id_of(row) or 0)
        prev = best.get(key)
        if prev is None or aid >= prev[0]:
            best[key] = (aid, row)
    # Stable-ish: group by username then question_id
    return [best[k][1] for k in sorted(best.keys(), key=lambda k: (k[0], k[1]))]
