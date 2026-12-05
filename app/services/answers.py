"""单题与批量答案写入。"""

from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import MODE_AI_REVIEW, Answer, Attempt, Question, Task
from app.schemas import AnswerInput, AnswerSnapshot, BulkAnswerItem

MAX_QUESTION_SECONDS = 1800
MAX_AWAY_SECONDS = 36000


def to_snapshot(answer: Answer, *, final_confirm_count: int | None = None) -> AnswerSnapshot:
    if final_confirm_count is None:
        count = 1 if answer.ai_final_at is not None else 0
    else:
        count = max(int(final_confirm_count), 1 if answer.ai_final_at is not None else 0)
    return AnswerSnapshot(
        question_id=answer.question_id,
        answer_text=answer.answer_text,
        note=answer.note,
        image_feedback=answer.image_feedback or "",
        review_flag=bool(answer.review_flag),
        time_spent_seconds=answer.time_spent_seconds,
        pre_ai_time_seconds=answer.pre_ai_time_seconds or 0,
        post_ai_time_seconds=answer.post_ai_time_seconds or 0,
        zoom_count=answer.zoom_count or 0,
        pre_ai_zoom_count=answer.pre_ai_zoom_count or 0,
        post_ai_zoom_count=answer.post_ai_zoom_count or 0,
        blur_count=answer.blur_count or 0,
        away_seconds=answer.away_seconds or 0,
        updated_at=answer.updated_at,
        pre_ai_answer_text=answer.pre_ai_answer_text,
        ai_revealed=answer.ai_revealed_at is not None,
        ai_final_confirmed=answer.ai_final_at is not None,
        ai_disagree_reason=answer.ai_disagree_reason or "",
        first_locked=answer.first_locked_at is not None,
        final_confirm_count=count,
    )


def _capped_time(existing: int, incoming: int) -> int:
    return min(MAX_QUESTION_SECONDS, max(existing or 0, incoming or 0, 0))


def _capped_count(existing: int, incoming: int | None, *, cap: int = 500) -> int:
    if incoming is None:
        return max(existing or 0, 0)
    return min(cap, max(existing or 0, incoming or 0, 0))


def _write_with_retry(db: Session, write):
    """同一题的行被并发请求抢先建出来时（唯一约束冲突），回滚后按更新重做一次。"""
    try:
        return write()
    except IntegrityError:
        db.rollback()
        return write()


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
    pre_time = _capped_time(
        existing.pre_ai_time_seconds if existing else 0,
        payload.pre_ai_time_seconds if payload.pre_ai_time_seconds is not None else 0,
    )
    post_time = _capped_time(
        existing.post_ai_time_seconds if existing else 0,
        payload.post_ai_time_seconds if payload.post_ai_time_seconds is not None else 0,
    )
    zoom_total = _capped_count(existing.zoom_count if existing else 0, payload.zoom_count)
    pre_zoom = _capped_count(
        existing.pre_ai_zoom_count if existing else 0, payload.pre_ai_zoom_count
    )
    post_zoom = _capped_count(
        existing.post_ai_zoom_count if existing else 0, payload.post_ai_zoom_count
    )
    zoom_total = max(zoom_total, pre_zoom + post_zoom)
    blur_cnt = _capped_count(existing.blur_count if existing else 0, payload.blur_count)
    away_sec = _capped_count(
        existing.away_seconds if existing else 0, payload.away_seconds, cap=MAX_AWAY_SECONDS
    )
    if existing is None:
        existing = Answer(
            attempt_id=attempt.id,
            question_id=question.id,
            answer_text=payload.answer_text,
            note=payload.note,
            image_feedback=payload.image_feedback,
            review_flag=1 if payload.review_flag else 0,
            time_spent_seconds=time_spent,
            pre_ai_time_seconds=pre_time,
            post_ai_time_seconds=post_time,
            zoom_count=zoom_total,
            pre_ai_zoom_count=pre_zoom,
            post_ai_zoom_count=post_zoom,
            blur_count=blur_cnt,
            away_seconds=away_sec,
            ai_disagree_reason=payload.ai_disagree_reason or "",
            updated_at=now,
        )
        db.add(existing)
    else:
        # 首答锁定后（教学站“确认本题”，或 AI 后复核看过 AI 建议），判读只能经
        # “确认最终判读”接口改动。自动保存仍会带着 answer_text 过来，这里保留库里的值而不是报错。
        answer_locked = existing.first_locked_at is not None or (
            attempt.mode == MODE_AI_REVIEW and existing.ai_revealed_at is not None
        )
        if not answer_locked:
            existing.answer_text = payload.answer_text
        existing.note = payload.note
        existing.image_feedback = payload.image_feedback
        existing.review_flag = 1 if payload.review_flag else 0
        existing.time_spent_seconds = time_spent
        existing.pre_ai_time_seconds = pre_time
        existing.post_ai_time_seconds = post_time
        existing.zoom_count = zoom_total
        existing.pre_ai_zoom_count = pre_zoom
        existing.post_ai_zoom_count = post_zoom
        existing.blur_count = blur_cnt
        existing.away_seconds = away_sec
        if payload.ai_disagree_reason is not None:
            existing.ai_disagree_reason = payload.ai_disagree_reason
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

    def write() -> Answer:
        answer = apply_answer_payload(
            db, attempt=attempt, question=question, payload=payload, task=task, now=now
        )
        db.commit()
        return answer

    answer = _write_with_retry(db, write)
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

    def write() -> list[Answer]:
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
        return saved

    saved = _write_with_retry(db, write)
    for answer in saved:
        db.refresh(answer)
    return saved
