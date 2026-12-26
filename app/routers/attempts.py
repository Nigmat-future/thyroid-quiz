"""答题 API：创建/续答 attempt、保存单题、提交、查看完成情况。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import require_profile_complete
from app.config import settings
from app.db import get_db
from app.models import (
    MODE_AI_REVIEW,
    MODE_INDEPENDENT,
    ROLE_DOCTOR,
    STATUS_IN_PROGRESS,
    STATUS_SUBMITTED,
    SUBMIT_EVENT_SOURCE_CLIENT,
    SUBMIT_OUTCOME_ALREADY_SUBMITTED,
    SUBMIT_OUTCOME_API_INCOMPLETE,
    SUBMIT_OUTCOME_API_SUCCESS,
    Answer,
    Attempt,
    Question,
    Task,
    User,
)
from app.schemas import (
    AnswerInput,
    AnswerSnapshot,
    AttemptCreate,
    AttemptHistoryItem,
    AttemptInProgress,
    AttemptResult,
    AttemptSubmitEventCreate,
    AttemptSubmitEventCreated,
    BulkAnswersInput,
    BulkAnswersResult,
)
from app.services.answers import to_snapshot, upsert_many_answers, upsert_one_answer
from app.services.attempt_views import (
    build_attempt_history_items,
    build_in_progress_view,
    build_result_view,
)
from app.services.scoring import IncompleteAttemptError, submit_attempt
from app.services.submit_events import (
    record_server_submit_outcome,
    record_submit_event,
)
from app.services.trial_arms import ai_enabled_ids_for_attempt

attempts_router = APIRouter(prefix="/api/attempts", tags=["attempts"])


def _published_task_or_404(db: Session, task_code: str, user: User) -> Task:
    task = db.scalar(select(Task).where(Task.code == task_code))
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")
    if user.role == ROLE_DOCTOR and not task.is_published:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")
    return task


def _own_attempt_or_404(db: Session, attempt_id: int, user: User) -> Attempt:
    a = db.get(Attempt, attempt_id)
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "答题记录不存在")
    if a.user_id != user.id:
        # 即便是 admin 也不能从 doctor 端口干预（admin 后台另有路径）
        raise HTTPException(status.HTTP_403_FORBIDDEN, "无权访问该答题记录")
    return a


def _batch_exists(db: Session, task_id: int, batch_index: int) -> bool:
    return bool(
        db.scalar(
            select(func.count(Question.id)).where(
                Question.task_id == task_id,
                Question.batch_index == batch_index,
                Question.is_deleted == 0,
            )
        )
    )


@attempts_router.post("", response_model=AttemptInProgress, status_code=status.HTTP_201_CREATED)
def create_or_resume_attempt(
    payload: AttemptCreate,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AttemptInProgress:
    if settings.is_teaching_site and user.role == ROLE_DOCTOR:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "请从教学工作台按分组和批次开始作答")
    task = _published_task_or_404(db, payload.task_code, user)
    batch_index = int(payload.batch_index or 0)
    if not _batch_exists(db, task.id, batch_index):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "该批次不存在或暂无题目")

    # 检查是否有 in_progress 的 attempt → 续答
    existing = db.scalar(
        select(Attempt).where(
            Attempt.user_id == user.id,
            Attempt.task_id == task.id,
            Attempt.batch_index == batch_index,
            Attempt.mode == MODE_INDEPENDENT,
            Attempt.status == STATUS_IN_PROGRESS,
        )
    )
    if existing is None:
        submitted = db.scalar(
            select(Attempt).where(
                Attempt.user_id == user.id,
                Attempt.task_id == task.id,
                Attempt.batch_index == batch_index,
                Attempt.mode == MODE_INDEPENDENT,
                Attempt.status == STATUS_SUBMITTED,
            )
        )
        if submitted is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "该批次已提交，请到完成情况页查看",
            )
        existing = Attempt(
            user_id=user.id,
            task_id=task.id,
            batch_index=batch_index,
            status=STATUS_IN_PROGRESS,
        )
        db.add(existing)
        db.commit()
        db.refresh(existing)

    return build_in_progress_view(db, existing, task)


@attempts_router.get("/{attempt_id}", response_model=AttemptInProgress)
def get_attempt(
    attempt_id: int,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AttemptInProgress:
    a = _own_attempt_or_404(db, attempt_id, user)
    if a.status != STATUS_IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "该答题已提交，请到完成情况页查看")
    task = db.get(Task, a.task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")
    return build_in_progress_view(db, a, task)


@attempts_router.put("/{attempt_id}/answers", response_model=BulkAnswersResult)
def upsert_answers_bulk(
    attempt_id: int,
    payload: BulkAnswersInput,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> BulkAnswersResult:
    attempt = _own_attempt_or_404(db, attempt_id, user)
    if attempt.status != STATUS_IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "该答题已提交，无法再修改")
    saved = upsert_many_answers(db, attempt=attempt, items=payload.answers)
    return BulkAnswersResult(answers=[to_snapshot(answer) for answer in saved])


@attempts_router.put("/{attempt_id}/answers/{question_id}", response_model=AnswerSnapshot)
def upsert_answer(
    attempt_id: int,
    question_id: int,
    payload: AnswerInput,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AnswerSnapshot:
    attempt = _own_attempt_or_404(db, attempt_id, user)
    if attempt.status != STATUS_IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "该答题已提交，无法再修改")
    saved = upsert_one_answer(
        db, attempt=attempt, question_id=question_id, payload=payload
    )
    return to_snapshot(saved)


@attempts_router.post(
    "/{attempt_id}/submit-events",
    response_model=AttemptSubmitEventCreated,
    status_code=status.HTTP_201_CREATED,
)
def create_submit_event(
    attempt_id: int,
    payload: AttemptSubmitEventCreate,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AttemptSubmitEventCreated:
    attempt = _own_attempt_or_404(db, attempt_id, user)
    if attempt.status != STATUS_IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "该答题已提交，无法再记录提交尝试")
    event = record_submit_event(
        db,
        attempt=attempt,
        source=SUBMIT_EVENT_SOURCE_CLIENT,
        stage=payload.stage,
        outcome=payload.outcome,
        answered=payload.answered,
        unanswered=payload.unanswered,
        total=payload.total,
        detail=payload.detail,
    )
    return AttemptSubmitEventCreated(ok=True, id=event.id)


@attempts_router.post("/{attempt_id}/submit", response_model=AttemptResult)
def submit(
    attempt_id: int,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AttemptResult:
    attempt = _own_attempt_or_404(db, attempt_id, user)
    if attempt.status == STATUS_SUBMITTED:
        record_server_submit_outcome(
            db,
            attempt=attempt,
            outcome=SUBMIT_OUTCOME_ALREADY_SUBMITTED,
        )
        # 幂等：已提交直接返回结果
        return build_result_view(db, attempt)
    if attempt.mode == MODE_AI_REVIEW:
        ai_ids = ai_enabled_ids_for_attempt(db, attempt)
        if ai_ids:
            pending = db.scalar(
                select(func.count(Answer.id)).where(
                    Answer.attempt_id == attempt.id,
                    Answer.question_id.in_(ai_ids),
                    Answer.answer_text != "",
                    Answer.ai_final_at.is_(None),
                )
            )
            if pending:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"还有 {pending} 题未在查看 AI 建议后确认最终判读",
                )
    if settings.is_teaching_site:
        # 教学站：每题首答都必须已提交锁定（无 AI 题“确认本题”，有 AI 题“锁定首答”）
        total_q = db.scalar(
            select(func.count(Question.id)).where(
                Question.task_id == attempt.task_id,
                Question.batch_index == attempt.batch_index,
                Question.is_deleted == 0,
            )
        )
        locked_q = db.scalar(
            select(func.count(Answer.id)).where(
                Answer.attempt_id == attempt.id,
                Answer.answer_text != "",
                Answer.first_locked_at.is_not(None),
            )
        )
        if int(locked_q or 0) < int(total_q or 0):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"还有 {int(total_q or 0) - int(locked_q or 0)} 题未锁定首答，不能交卷",
            )
    try:
        submit_attempt(db, attempt)
    except IncompleteAttemptError as exc:
        record_server_submit_outcome(
            db,
            attempt=attempt,
            outcome=SUBMIT_OUTCOME_API_INCOMPLETE,
            unanswered=exc.unanswered,
            total=exc.total,
            answered=(exc.total - exc.unanswered) if exc.total is not None else None,
            detail=str(exc),
        )
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    record_server_submit_outcome(
        db,
        attempt=attempt,
        outcome=SUBMIT_OUTCOME_API_SUCCESS,
        answered=attempt.total,
        unanswered=0,
        total=attempt.total,
    )
    return build_result_view(db, attempt)


@attempts_router.get("/{attempt_id}/result", response_model=AttemptResult)
def get_result(
    attempt_id: int,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AttemptResult:
    attempt = _own_attempt_or_404(db, attempt_id, user)
    if attempt.status != STATUS_SUBMITTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "该答题未提交")
    return build_result_view(db, attempt)


@attempts_router.get("", response_model=list[AttemptHistoryItem])
def my_attempts(
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> list[AttemptHistoryItem]:
    """医生看自己的答题历史。"""
    rows = list(
        db.scalars(
            select(Attempt).where(Attempt.user_id == user.id).order_by(Attempt.started_at.desc())
        ).all()
    )
    return build_attempt_history_items(db, rows)
