"""Reopen partially submitted attempts so doctors can finish missing answers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    STATUS_IN_PROGRESS,
    STATUS_SUBMITTED,
    Answer,
    Attempt,
    Question,
    Task,
    User,
)


@dataclass(frozen=True, slots=True)
class ReopenAction:
    attempt_id: int
    username: str
    display_name: str | None
    task_code: str
    batch_index: int
    answered: int
    total: int
    unanswered: int


class ReopenAttemptError(ValueError):
    """Reopen preconditions failed."""


def _questions_of_attempt(db: Session, attempt: Attempt) -> list[Question]:
    return list(
        db.scalars(
            select(Question)
            .where(
                Question.task_id == attempt.task_id,
                Question.batch_index == attempt.batch_index,
                Question.is_deleted == 0,
            )
            .order_by(Question.batch_position, Question.order_index, Question.id)
        ).all()
    )


def _completion_counts(db: Session, attempt: Attempt) -> tuple[int, int, int]:
    questions = _questions_of_attempt(db, attempt)
    total = len(questions)
    answers = db.scalars(select(Answer).where(Answer.attempt_id == attempt.id)).all()
    answers_by_question = {answer.question_id: answer for answer in answers}
    answered = sum(
        1
        for question in questions
        if answers_by_question.get(question.id)
        and answers_by_question[question.id].answer_text.strip()
    )
    return answered, total, total - answered


def find_partial_submitted_attempts(
    db: Session,
    *,
    usernames: list[str] | None = None,
    attempt_ids: list[int] | None = None,
    task_code: str | None = None,
) -> list[ReopenAction]:
    stmt = (
        select(Attempt, User, Task)
        .join(User, Attempt.user_id == User.id)
        .join(Task, Attempt.task_id == Task.id)
        .where(Attempt.status == STATUS_SUBMITTED)
        .order_by(User.username, Attempt.batch_index, Attempt.id)
    )
    if usernames:
        stmt = stmt.where(User.username.in_(usernames))
    if attempt_ids:
        stmt = stmt.where(Attempt.id.in_(attempt_ids))
    if task_code:
        stmt = stmt.where(Task.code == task_code)

    actions: list[ReopenAction] = []
    for attempt, user, task in db.execute(stmt).all():
        answered, total, unanswered = _completion_counts(db, attempt)
        if unanswered <= 0:
            continue
        actions.append(
            ReopenAction(
                attempt_id=attempt.id,
                username=user.username,
                display_name=user.display_name,
                task_code=task.code,
                batch_index=attempt.batch_index,
                answered=answered,
                total=total,
                unanswered=unanswered,
            )
        )
    return actions


def reopen_attempt(db: Session, attempt: Attempt) -> Attempt:
    if attempt.status != STATUS_SUBMITTED:
        raise ReopenAttemptError(f"attempt #{attempt.id} 不是已提交状态")

    answered, total, unanswered = _completion_counts(db, attempt)
    if unanswered <= 0:
        raise ReopenAttemptError(f"attempt #{attempt.id} 已全部作答，无需退回")

    conflict = db.scalar(
        select(Attempt).where(
            Attempt.user_id == attempt.user_id,
            Attempt.task_id == attempt.task_id,
            Attempt.batch_index == attempt.batch_index,
            Attempt.status == STATUS_IN_PROGRESS,
            Attempt.id != attempt.id,
        )
    )
    if conflict is not None:
        raise ReopenAttemptError(
            f"用户在该批次已有进行中的 attempt #{conflict.id}，请先处理冲突"
        )

    answers = db.scalars(select(Answer).where(Answer.attempt_id == attempt.id)).all()
    now = datetime.utcnow()
    for answer in answers:
        answer.is_correct = None

    attempt.status = STATUS_IN_PROGRESS
    attempt.submitted_at = None
    attempt.score = None
    attempt.total = None
    attempt.correct = None
    attempt.updated_at = now
    db.commit()
    db.refresh(attempt)
    return attempt


def reopen_partial_attempts(
    db: Session,
    *,
    usernames: list[str] | None = None,
    attempt_ids: list[int] | None = None,
    task_code: str | None = None,
    dry_run: bool = True,
) -> tuple[list[ReopenAction], int]:
    actions = find_partial_submitted_attempts(
        db,
        usernames=usernames,
        attempt_ids=attempt_ids,
        task_code=task_code,
    )
    if dry_run or not actions:
        return actions, 0

    reopened = 0
    for action in actions:
        attempt = db.get(Attempt, action.attempt_id)
        if attempt is None:
            continue
        reopen_attempt(db, attempt)
        reopened += 1
    return actions, reopened
