"""Deduplicate submitted attempts by keeping the latest per user/task/batch."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import STATUS_SUBMITTED, Answer, Attempt, Task, User


@dataclass(frozen=True, slots=True)
class DedupeAction:
    username: str
    display_name: str | None
    task_code: str
    batch_index: int
    kept_attempt_id: int
    removed_attempt_ids: list[int]


def _attempt_sort_key(attempt: Attempt) -> tuple:
    submitted_at = attempt.submitted_at
    return (
        submitted_at is not None,
        submitted_at or attempt.started_at,
        attempt.id,
    )


def find_duplicate_submitted_attempts(
    db: Session,
    *,
    usernames: list[str] | None = None,
    task_code: str | None = None,
) -> list[DedupeAction]:
    stmt = (
        select(Attempt, User, Task)
        .join(User, Attempt.user_id == User.id)
        .join(Task, Attempt.task_id == Task.id)
        .where(Attempt.status == STATUS_SUBMITTED)
        .order_by(Attempt.user_id, Attempt.task_id, Attempt.batch_index, Attempt.id)
    )
    if usernames:
        stmt = stmt.where(User.username.in_(usernames))
    if task_code:
        stmt = stmt.where(Task.code == task_code)

    groups: dict[tuple[int, int, int], list[tuple[Attempt, User, Task]]] = defaultdict(list)
    for attempt, user, task in db.execute(stmt).all():
        key = (attempt.user_id, attempt.task_id, attempt.batch_index)
        groups[key].append((attempt, user, task))

    actions: list[DedupeAction] = []
    for items in groups.values():
        if len(items) < 2:
            continue
        attempts = [item[0] for item in items]
        user = items[0][1]
        task = items[0][2]
        attempts.sort(key=_attempt_sort_key)
        keep = attempts[-1]
        remove = attempts[:-1]
        actions.append(
            DedupeAction(
                username=user.username,
                display_name=user.display_name,
                task_code=task.code,
                batch_index=keep.batch_index,
                kept_attempt_id=keep.id,
                removed_attempt_ids=[attempt.id for attempt in remove],
            )
        )
    actions.sort(key=lambda action: (action.username, action.batch_index, action.kept_attempt_id))
    return actions


def dedupe_submitted_attempts(
    db: Session,
    *,
    usernames: list[str] | None = None,
    task_code: str | None = None,
    dry_run: bool = True,
) -> tuple[list[DedupeAction], int]:
    actions = find_duplicate_submitted_attempts(
        db,
        usernames=usernames,
        task_code=task_code,
    )
    remove_ids = [
        attempt_id
        for action in actions
        for attempt_id in action.removed_attempt_ids
    ]
    if not dry_run and remove_ids:
        db.execute(delete(Answer).where(Answer.attempt_id.in_(remove_ids)))
        db.execute(delete(Attempt).where(Attempt.id.in_(remove_ids)))
        db.commit()
    return actions, len(remove_ids)
