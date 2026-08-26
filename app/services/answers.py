"""单题与批量答案写入。"""

from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Answer, Attempt, Question, Task
from app.schemas import AnswerInput, AnswerSnapshot, BulkAnswerItem

MAX_QUESTION_SECONDS = 1800


def to_snapshot(answer: Answer) -> AnswerSnapshot:
    return AnswerSnapshot(
        question_id=answer.question_id,
        answer_text=answer.answer_text,
        note=answer.note,
        image_feedback=answer.image_feedback or "",
        review_flag=bool(answer.review_flag),
        time_spent_seconds=answer.time_spent_seconds,
        updated_at=answer.updated_at,
    )


def _capped_time(existing: int, incoming: int) -> int:
    return min(MAX_QUESTION_SECONDS, max(existing or 0, incoming or 0, 0))


def _question_belongs(question: Question | None, attempt: Attempt) -> bool:
    return (
        question is not None
        and not question.is_deleted
        and question.task_id == attempt.task_id
        and question.batch_index == attempt.batch_index
    )


def apply_answer_payload(
    db: Session,
    *,
    attempt: Attempt,
    question: Question,
    payload: AnswerInput,
    task: Task,
    now: datetime,
) -> Answer:
    if payload.answer_text and payload.answer_text not in set(task.answer_options):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "答案不在选项列表里")

    existing = db.scalar(
        select(Answer).where(Answer.attempt_id == attempt.id, Answer.question_id == question.id)
    )
    previous = existing.time_spent_seconds if existing else 0
    time_spent = _capped_time(previous, payload.time_spent_seconds)
    if existing is None:
        existing = Answer(
            attempt_id=attempt.id,
            question_id=question.id,
            answer_text=payload.answer_text,
            note=payload.note,
            image_feedback=payload.image_feedback,
            review_flag=1 if payload.review_flag else 0,
            time_spent_seconds=time_spent,
            updated_at=now,
        )
        db.add(existing)
    else:
        existing.answer_text = payload.answer_text
        existing.note = payload.note
        existing.image_feedback = payload.image_feedback
        existing.review_flag = 1 if payload.review_flag else 0
        existing.time_spent_seconds = time_spent
        existing.updated_at = now
    attempt.updated_at = now
    return existing


def upsert_one_answer(
    db: Session,
    *,
    attempt: Attempt,
    question_id: int,
    payload: AnswerInput,
) -> Answer:
    question = db.get(Question, question_id)
    if not _question_belongs(question, attempt):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "题目不存在")
    task = db.get(Task, attempt.task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")
    now = datetime.utcnow()
    answer = apply_answer_payload(
        db, attempt=attempt, question=question, payload=payload, task=task, now=now
    )
    db.commit()
    db.refresh(answer)
    return answer


def upsert_many_answers(
    db: Session,
    *,
    attempt: Attempt,
    items: list[BulkAnswerItem],
) -> list[Answer]:
    if not items:
        return []
    task = db.get(Task, attempt.task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")
    now = datetime.utcnow()
    saved: list[Answer] = []
    seen: set[int] = set()
    for item in items:
        if item.question_id in seen:
            continue
        seen.add(item.question_id)
        question = db.get(Question, item.question_id)
        if not _question_belongs(question, attempt):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "题目不存在")
        saved.append(
            apply_answer_payload(
                db,
                attempt=attempt,
                question=question,
                payload=item,
                task=task,
                now=now,
            )
        )
    db.commit()
    for answer in saved:
        db.refresh(answer)
    return saved
