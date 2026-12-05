"""Admin attempt routes and filtered user summaries."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import (
    IMAGE_FEEDBACK_INCORRECT,
    IMAGE_FEEDBACK_UNCLEAR,
    MODE_INDEPENDENT,
    AiSuggestion,
    Answer,
    Attempt,
    Question,
    Task,
    User,
)
from app.schemas_admin import (
    AdminAttemptDedupeRequest,
    AdminAttemptDedupeResult,
    AdminAttemptDetail,
    AdminAttemptDetailRow,
    AdminAttemptDetailTask,
    AdminAttemptDetailUser,
    AdminAttemptReopenRequest,
    AdminAttemptReopenResult,
    AdminAttemptUserSummary,
    AdminPerformanceMetrics,
    AdminSubmitEventItem,
    AdminSubmitEventStats,
    AttemptSummary,
)
from app.services.admin_user_metrics import summarize_attempt_groups, summarize_attempts_bulk
from app.services.attempt_metrics import (
    AnswerMetricRow,
    is_answer_correct,
    malignancy_score_for,
    summarize_attempt_metrics,
    truth_binary_for,
)
from app.services.csv_export import stream_answers_csv, stream_attempts_csv
from app.services.dedupe_attempts import dedupe_submitted_attempts
from app.services.fna import parse_source_note
from app.services.reopen_attempts import reopen_partial_attempts
from app.services.storage import public_url_of
from app.services.submit_events import (
    aggregate_submit_events,
    aggregate_submit_events_for_attempts,
    list_submit_events,
)
from app.services.trial_arms import ai_enabled_ids_for_attempt

admin_attempts_router = APIRouter()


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


def _answer_map(db: Session, attempt_id: int) -> dict[int, Answer]:
    answers = db.scalars(select(Answer).where(Answer.attempt_id == attempt_id)).all()
    return {answer.question_id: answer for answer in answers}


def _image_feedback_counts(answers_by_question: dict[int, Answer]) -> tuple[int, int]:
    unclear = sum(
        1
        for answer in answers_by_question.values()
        if answer.image_feedback == IMAGE_FEEDBACK_UNCLEAR
    )
    incorrect = sum(
        1
        for answer in answers_by_question.values()
        if answer.image_feedback == IMAGE_FEEDBACK_INCORRECT
    )
    return unclear, incorrect


def _metric_rows(
    questions: list[Question],
    answers_by_question: dict[int, Answer],
) -> list[AnswerMetricRow]:
    return [
        AnswerMetricRow(
            answer_text=answers_by_question[question.id].answer_text
            if question.id in answers_by_question
            else "",
            ground_truth=question.ground_truth,
        )
        for question in questions
    ]


def _attempt_query(
    task_code: str | None,
    user_id: int | None,
    status_: str | None,
):
    stmt = (
        select(Attempt, User, Task)
        .join(User, Attempt.user_id == User.id)
        .join(Task, Attempt.task_id == Task.id)
    )
    if task_code:
        stmt = stmt.where(Task.code == task_code)
    if user_id:
        stmt = stmt.where(Attempt.user_id == user_id)
    if status_:
        stmt = stmt.where(Attempt.status == status_)
    return stmt.order_by(Attempt.started_at.desc())


@admin_attempts_router.get("/attempts", response_model=list[AttemptSummary])
def list_attempts(
    task_code: str | None = Query(None),
    user_id: int | None = Query(None),
    status_: str | None = Query(None, alias="status"),
    db: Session = Depends(get_db),
) -> list[AttemptSummary]:
    rows = db.execute(_attempt_query(task_code, user_id, status_)).all()
    attempts_only = [attempt for attempt, _user, _task in rows]
    submit_stats = aggregate_submit_events_for_attempts(
        db, [attempt.id for attempt in attempts_only]
    )
    metric_rows_by_id, extra_by_id = summarize_attempts_bulk(db, attempts_only)
    out: list[AttemptSummary] = []
    for attempt, user, task in rows:
        metrics = summarize_attempt_metrics(metric_rows_by_id.get(attempt.id, []))
        extra = extra_by_id.get(attempt.id)
        stats = submit_stats.get(attempt.id)
        out.append(
            AttemptSummary(
                id=attempt.id,
                user_id=user.id,
                username=user.username,
                display_name=user.display_name,
                task_id=task.id,
                task_code=task.code,
                task_name=task.name,
                status=attempt.status,
                mode=attempt.mode,
                batch_index=attempt.batch_index,
                score=metrics.accuracy,
                total=metrics.total,
                correct=metrics.correct,
                answered=metrics.answered,
                auc=metrics.auc,
                feedback_unclear=extra.feedback_unclear if extra else 0,
                feedback_incorrect=extra.feedback_incorrect if extra else 0,
                total_time_seconds=extra.total_time_seconds if extra else 0,
                avg_time_seconds=extra.avg_time_seconds if extra else None,
                pre_ai_accuracy=extra.pre_ai_accuracy if extra else None,
                pre_ai_auc=extra.pre_ai_auc if extra else None,
                ai_changed_count=extra.ai_changed_count if extra else 0,
                ai_wrong_to_right=extra.ai_wrong_to_right if extra else 0,
                ai_right_to_wrong=extra.ai_right_to_wrong if extra else 0,
                ai_stayed_right=extra.ai_stayed_right if extra else 0,
                ai_stayed_wrong=extra.ai_stayed_wrong if extra else 0,
                submit_click_count=stats.submit_click_count if stats else 0,
                blocked_unanswered_count=stats.blocked_unanswered_count if stats else 0,
                modal_opened_count=stats.modal_opened_count if stats else 0,
                confirm_clicked_count=stats.confirm_clicked_count if stats else 0,
                api_success_count=stats.api_success_count if stats else 0,
                last_submit_event_at=stats.last_submit_event_at if stats else None,
                started_at=attempt.started_at,
                submitted_at=attempt.submitted_at,
            )
        )
    return out


@admin_attempts_router.get(
    "/attempts/user-summaries",
    response_model=list[AdminAttemptUserSummary],
)
def list_attempt_user_summaries(
    task_code: str | None = Query(None),
    user_id: int | None = Query(None),
    status_: str | None = Query(None, alias="status"),
    db: Session = Depends(get_db),
) -> list[AdminAttemptUserSummary]:
    rows = db.execute(_attempt_query(task_code, user_id, status_)).all()
    attempts = [attempt for attempt, _user, _task in rows]
    users_by_id = {user.id: user for _attempt, user, _task in rows}
    summaries = summarize_attempt_groups(db, list(users_by_id.values()), attempts, attempts)
    return [
        AdminAttemptUserSummary(
            user_id=user.id,
            username=user.username,
            display_name=user.display_name,
            work_hospital=user.work_hospital,
            physician_title=user.physician_title,
            career_stage=user.career_stage,
            career_stage_other=user.career_stage_other,
            trial_arm=user.trial_arm,
            submitted_attempts=summaries[user.id].submitted_attempts,
            in_progress_attempts=summaries[user.id].in_progress_attempts,
            submitted_answered=summaries[user.id].submitted_answered,
            in_progress_answered=summaries[user.id].in_progress_answered,
            total=summaries[user.id].total,
            answered=summaries[user.id].answered,
            correct=summaries[user.id].correct,
            accuracy=summaries[user.id].accuracy,
            auc=summaries[user.id].auc,
            auc_positive=summaries[user.id].auc_positive,
            auc_negative=summaries[user.id].auc_negative,
            uncertain=summaries[user.id].uncertain,
            ppv=summaries[user.id].ppv,
            npv=summaries[user.id].npv,
            sensitivity=summaries[user.id].sensitivity,
            specificity=summaries[user.id].specificity,
            total_time_seconds=summaries[user.id].total_time_seconds,
            avg_time_seconds=summaries[user.id].avg_time_seconds,
            pre_ai_accuracy=summaries[user.id].pre_ai_accuracy,
            pre_ai_auc=summaries[user.id].pre_ai_auc,
            ai_changed_count=summaries[user.id].ai_changed_count,
            ai_wrong_to_right=summaries[user.id].ai_wrong_to_right,
            ai_right_to_wrong=summaries[user.id].ai_right_to_wrong,
            ai_stayed_right=summaries[user.id].ai_stayed_right,
            ai_stayed_wrong=summaries[user.id].ai_stayed_wrong,
            feedback_unclear=summaries[user.id].feedback_unclear,
            feedback_incorrect=summaries[user.id].feedback_incorrect,
        )
        for user in sorted(users_by_id.values(), key=lambda current_user: current_user.id)
    ]


@admin_attempts_router.get("/attempts/{attempt_id}", response_model=AdminAttemptDetail)
def get_attempt_detail(
    attempt_id: int, db: Session = Depends(get_db)
) -> AdminAttemptDetail:
    attempt = db.get(Attempt, attempt_id)
    if attempt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "答题记录不存在")
    user = db.get(User, attempt.user_id)
    task = db.get(Task, attempt.task_id)
    questions = _questions_of_attempt(db, attempt)
    answers_by_question = _answer_map(db, attempt.id)
    enabled_ai_ids = (
        ai_enabled_ids_for_attempt(db, attempt, questions)
        if attempt.mode != MODE_INDEPENDENT and attempt.ai_question_ids is not None
        else None
    )
    ai_by_question = (
        {
            row.question_id: row.suggested_label
            for row in db.scalars(
                select(AiSuggestion).where(
                    AiSuggestion.question_id.in_([question.id for question in questions])
                )
            ).all()
            if enabled_ai_ids is None or row.question_id in enabled_ai_ids
        }
        if questions
        else {}
    )
    metrics = summarize_attempt_metrics(_metric_rows(questions, answers_by_question))
    feedback_unclear, feedback_incorrect = _image_feedback_counts(answers_by_question)
    submit_event_rows = list_submit_events(db, attempt.id, limit=50)
    submit_stats = aggregate_submit_events(submit_event_rows)
    rows: list[AdminAttemptDetailRow] = []
    for question in questions:
        answer = answers_by_question.get(question.id)
        answer_text = answer.answer_text if answer else ""
        source_center, source_file_path = parse_source_note(question.note)
        rows.append(
            AdminAttemptDetailRow(
                question_id=question.id,
                order_index=question.order_index,
                batch_index=question.batch_index,
                batch_position=question.batch_position,
                image_url=public_url_of(question.image_path),
                ground_truth=question.ground_truth,
                answer_text=answer_text,
                note=answer.note if answer else "",
                image_feedback=answer.image_feedback if answer else "",
                review_flag=bool(answer and answer.review_flag),
                time_spent_seconds=answer.time_spent_seconds if answer else 0,
                is_correct=is_answer_correct(answer_text, question.ground_truth),
                truth_binary=truth_binary_for(question.ground_truth),
                doctor_malignancy_score=malignancy_score_for(
                    answer_text, teaching=settings.is_teaching_site
                ),
                source_center=source_center,
                source_file_path=source_file_path,
                pre_ai_answer_text=answer.pre_ai_answer_text if answer else None,
                ai_suggested_label=ai_by_question.get(question.id),
                ai_disagree_reason=(answer.ai_disagree_reason or "") if answer else "",
            )
        )
    return AdminAttemptDetail(
        id=attempt.id,
        user=AdminAttemptDetailUser(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
        ),
        task=AdminAttemptDetailTask(id=task.id, code=task.code, name=task.name),
        status=attempt.status,
        batch_index=attempt.batch_index,
        score=metrics.accuracy,
        total=metrics.total,
        correct=metrics.correct,
        started_at=attempt.started_at,
        updated_at=attempt.updated_at,
        submitted_at=attempt.submitted_at,
        metrics=AdminPerformanceMetrics(
            total=metrics.total,
            answered=metrics.answered,
            correct=metrics.correct,
            accuracy=metrics.accuracy,
            auc=metrics.auc,
            auc_positive=metrics.auc_positive,
            auc_negative=metrics.auc_negative,
            uncertain=metrics.uncertain,
            ppv=metrics.ppv,
            npv=metrics.npv,
            sensitivity=metrics.sensitivity,
            specificity=metrics.specificity,
            feedback_unclear=feedback_unclear,
            feedback_incorrect=feedback_incorrect,
        ),
        submit_stats=AdminSubmitEventStats(
            submit_click_count=submit_stats.submit_click_count,
            blocked_unanswered_count=submit_stats.blocked_unanswered_count,
            modal_opened_count=submit_stats.modal_opened_count,
            confirm_clicked_count=submit_stats.confirm_clicked_count,
            api_success_count=submit_stats.api_success_count,
            last_submit_event_at=submit_stats.last_submit_event_at,
        ),
        submit_events=[
            AdminSubmitEventItem(
                id=event.id,
                source=event.source,
                stage=event.stage,
                outcome=event.outcome,
                answered=event.answered,
                unanswered=event.unanswered,
                total=event.total,
                detail=event.detail,
                created_at=event.created_at,
            )
            for event in submit_event_rows
        ],
        rows=rows,
    )


def _csv_response(stream, filename: str) -> StreamingResponse:
    return StreamingResponse(
        stream,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@admin_attempts_router.post(
    "/attempts/dedupe-duplicates",
    response_model=AdminAttemptDedupeResult,
)
def dedupe_duplicate_attempts(
    payload: AdminAttemptDedupeRequest,
    db: Session = Depends(get_db),
) -> AdminAttemptDedupeResult:
    actions, removed_count = dedupe_submitted_attempts(
        db,
        usernames=payload.usernames,
        task_code=payload.task_code,
        dry_run=payload.dry_run,
    )
    return AdminAttemptDedupeResult(
        dry_run=payload.dry_run,
        duplicate_slots=len(actions),
        removed_attempts=removed_count,
        actions=[
            {
                "username": action.username,
                "display_name": action.display_name,
                "task_code": action.task_code,
                "batch_index": action.batch_index,
                "kept_attempt_id": action.kept_attempt_id,
                "removed_attempt_ids": action.removed_attempt_ids,
            }
            for action in actions
        ],
    )


@admin_attempts_router.post(
    "/attempts/reopen-partial",
    response_model=AdminAttemptReopenResult,
)
def reopen_partial_submitted_attempts(
    payload: AdminAttemptReopenRequest,
    db: Session = Depends(get_db),
) -> AdminAttemptReopenResult:
    actions, reopened_count = reopen_partial_attempts(
        db,
        usernames=payload.usernames,
        attempt_ids=payload.attempt_ids,
        task_code=payload.task_code,
        dry_run=payload.dry_run,
    )
    return AdminAttemptReopenResult(
        dry_run=payload.dry_run,
        matched_attempts=len(actions),
        reopened_attempts=reopened_count,
        actions=[
            {
                "attempt_id": action.attempt_id,
                "username": action.username,
                "display_name": action.display_name,
                "task_code": action.task_code,
                "batch_index": action.batch_index,
                "answered": action.answered,
                "total": action.total,
                "unanswered": action.unanswered,
            }
            for action in actions
        ],
    )


@admin_attempts_router.get("/exports/attempts.csv")
def export_attempts_csv(db: Session = Depends(get_db)) -> StreamingResponse:
    filename = f"attempts_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
    return _csv_response(stream_attempts_csv(db), filename)


@admin_attempts_router.get("/exports/answers.csv")
def export_answers_csv(db: Session = Depends(get_db)) -> StreamingResponse:
    filename = f"answers_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
    return _csv_response(stream_answers_csv(db), filename)
