"""Confirmed duplicate physician accounts: treat as one reader in analysis.

九江学院附属医院的沈春晓 / 李泽芬 / 郭焱佳 使用四个账号拆批答题，
以后凡按医生汇总的指标、分层和出表，都先并成同一人再算。
"""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping, Sequence
from typing import Any

# 主账号沿用 18827971607，以便挂上 prod_users 中的医院/职称/年限
CANONICAL_USERNAME = "18827971607"
CANONICAL_DISPLAY_NAME = "沈春晓 / 李泽芬 / 郭焱佳"
DUPLICATE_READER_ALIASES = frozenset({"123456_", "18827971607", "momo", "rfayel"})
ALIAS_USERNAMES = tuple(sorted(DUPLICATE_READER_ALIASES - {CANONICAL_USERNAME}))


def canonicalize_username(username: str) -> str:
    if username in DUPLICATE_READER_ALIASES:
        return CANONICAL_USERNAME
    return username


def latest_attempts_per_batch(attempts: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Keep the attempt with the largest attempt_id in each batch."""
    best: dict[int, dict[str, Any]] = {}
    for att in attempts:
        batch = int(att.get("batch_index") or 0)
        prev = best.get(batch)
        aid = int(att.get("attempt_id") or att.get("id") or 0)
        if prev is None or aid >= int(prev.get("attempt_id") or prev.get("id") or 0):
            best[batch] = dict(att)
    return [best[key] for key in sorted(best)]


def merge_alias_attempt_map(
    by_user_attempt: MutableMapping[str, dict[int, dict[str, Any]]],
    display_names: MutableMapping[str, str],
) -> int:
    """Fold alias users into the canonical username. Returns extra accounts consumed."""
    members = [name for name in DUPLICATE_READER_ALIASES if name in by_user_attempt]
    if len(members) < 2:
        return 0
    combined: dict[int, dict[str, Any]] = {}
    for uname in members:
        for attempt_id, att in by_user_attempt.pop(uname).items():
            prev = combined.get(int(attempt_id))
            if prev is None or int(att["attempt_id"]) >= int(prev["attempt_id"]):
                combined[int(attempt_id)] = att
        display_names.pop(uname, None)
    by_user_attempt[CANONICAL_USERNAME] = combined
    display_names[CANONICAL_USERNAME] = CANONICAL_DISPLAY_NAME
    return len(members) - 1


def merge_auc_curve_users(raw: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Merge alias objects in auc_curve_points.json; overlapping batches keep latest."""
    by_name = {str(item["username"]): dict(item) for item in raw}
    present = [by_name[name] for name in DUPLICATE_READER_ALIASES if name in by_name]
    if len(present) < 2:
        return [dict(item) for item in raw]
    attempts: list[dict[str, Any]] = []
    for item in present:
        attempts.extend(list(item.get("attempts") or []))
    merged = {
        "username": CANONICAL_USERNAME,
        "display_name": CANONICAL_DISPLAY_NAME,
        "attempts": latest_attempts_per_batch(attempts),
    }
    skip = {str(item["username"]) for item in present}
    return [merged] + [dict(item) for item in raw if str(item["username"]) not in skip]
