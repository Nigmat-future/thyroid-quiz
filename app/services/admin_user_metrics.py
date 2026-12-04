"""Admin-facing aggregated metrics per user and per attempt."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models import (
    IMAGE_FEEDBACK_INCORRECT,
    IMAGE_FEEDBACK_UNCLEAR,
    STATUS_IN_PROGRESS,
    STATUS_SUBMITTED,
    Answer,
    Attempt,
    Question,
    User,
)
from app.services.attempt_metrics import AnswerMetricRow, summarize_attempt_metrics
from app.services.fna import is_answer_correct


@dataclass(frozen=True, slots=True)
class AttemptExtraStats:
    total_time_seconds: int = 0
    avg_time_seconds: float | None = None
    pre_ai_accuracy: float | None = None
    pre_ai_auc: float | None = None
    ai_changed_count: int = 0
    ai_wrong_to_right: int = 0
    ai_right_to_wrong: int = 0
    ai_stayed_right: int = 0
    ai_stayed_wrong: int = 0
    feedback_unclear: int = 0
    feedback_incorrect: int = 0


@dataclass(frozen=True, slots=True)
class AdminUserMetricsSummary:
    submitted_attempts: int
    in_progress_attempts: int
    submitted_answered: int
    in_progress_answered: int
    total: int
    answered: int
    correct: int
    accuracy: float | None
    auc: float | None
    auc_positive: int
    auc_negative: int
    uncertain: int
    ppv: float | None
    npv: float | None
    sensitivity: float | None
    specificity: float | None
    total_time_seconds: int = 0
    avg_time_seconds: float | None = None
    pre_ai_accuracy: float | None = None
    pre_ai_auc: float | None = None
    ai_changed_count: int = 0
    ai_wrong_to_right: int = 0
    ai_right_to_wrong: int = 0
    ai_stayed_right: int = 0
    ai_stayed_wrong: int = 0
    feedback_unclear: int = 0
    feedback_incorrect: int = 0


def _load_attempt_rows(
    db: Session,
    attempts: Sequence[Attempt],
) -> tuple[
    dict[int, list[AnswerMetricRow]],
    dict[int, list[AnswerMetricRow]],
    dict[int, AttemptExtraStats],
]:
    attempt_ids = [attempt.id for attempt in attempts]
    if not attempt_ids:
        return {}, {}, {}

    answer_rows = db.execute(
        select(
            Answer.attempt_id,
            Answer.question_id,
            Answer.answer_text,
            Answer.pre_ai_answer_text,
            Answer.ai_final_at,
            Answer.time_spent_seconds,
            Answer.image_feedback,
        ).where(Answer.attempt_id.in_(attempt_ids))
    ).all()
    answer_by_key = {
        (attempt_id, question_id): (
            answer_text,
            pre_ai_answer_text,
            ai_final_at,
            int(time_spent_seconds or 0),
            image_feedback or "",
        )
        for (
            attempt_id,
            question_id,
            answer_text,
            pre_ai_answer_text,
            ai_final_at,
            time_spent_seconds,
            image_feedback,
        ) in answer_rows
    }

    question_rows = db.execute(
        select(Attempt.id, Question.id, Question.ground_truth)
        .join(
            Question,
            and_(
                Question.task_id == Attempt.task_id,
                Question.batch_index == Attempt.batch_index,
                Question.is_deleted == 0,
            ),
        )
        .where(Attempt.id.in_(attempt_ids))
        .order_by(Attempt.id, Question.batch_position, Question.order_index, Question.id)
    ).all()

    rows_by_attempt_id: dict[int, list[AnswerMetricRow]] = {}
    pre_rows_by_attempt_id: dict[int, list[AnswerMetricRow]] = {}
    accum: dict[int, dict[str, int]] = {}

    for attempt_id, question_id, ground_truth in question_rows:
        rec = answer_by_key.get((attempt_id, question_id))
        answer_text = rec[0] if rec else ""
        pre_text = (rec[1] or "") if rec else ""
        ai_final_at = rec[2] if rec else None
        time_sec = rec[3] if rec else 0
        feedback = rec[4] if rec else ""

        rows_by_attempt_id.setdefault(attempt_id, []).append(
            AnswerMetricRow(answer_text=answer_text, ground_truth=ground_truth)
        )
        pre_rows_by_attempt_id.setdefault(attempt_id, []).append(
            AnswerMetricRow(answer_text=pre_text, ground_truth=ground_truth)
        )

        st = accum.setdefault(
            attempt_id,
            {
                "answered": 0,
                "time_total": 0,
                "changed": 0,
                "w2r": 0,
                "r2w": 0,
                "sr": 0,
                "sw": 0,
                "unclear": 0,
                "incorrect": 0,
            },
        )
        if answer_text:
            st["answered"] += 1
        st["time_total"] += max(0, time_sec)
        if feedback == IMAGE_FEEDBACK_UNCLEAR:
            st["unclear"] += 1
        elif feedback == IMAGE_FEEDBACK_INCORRECT:
            st["incorrect"] += 1
        if ai_final_at is not None and pre_text and answer_text:
            if answer_text != pre_text:
                st["changed"] += 1
            pre_ok = is_answer_correct(pre_text, ground_truth)
            final_ok = is_answer_correct(answer_text, ground_truth)
            if not pre_ok and final_ok:
                st["w2r"] += 1
            elif pre_ok and not final_ok:
                st["r2w"] += 1
            elif pre_ok and final_ok:
                st["sr"] += 1
            else:
                st["sw"] += 1

    extra_by_attempt_id: dict[int, AttemptExtraStats] = {}
    for attempt_id in attempt_ids:
        st = accum.get(attempt_id)
        pre_rows = pre_rows_by_attempt_id.get(attempt_id, [])
        has_pre = any(r.answer_text for r in pre_rows)
        pre_metrics = summarize_attempt_metrics(pre_rows) if has_pre else None
        answered_n = st["answered"] if st else 0
        time_total = st["time_total"] if st else 0
        extra_by_attempt_id[attempt_id] = AttemptExtraStats(
            total_time_seconds=time_total,
            avg_time_seconds=(time_total / answered_n) if answered_n else None,
            pre_ai_accuracy=pre_metrics.accuracy if pre_metrics else None,
            pre_ai_auc=pre_metrics.auc if pre_metrics else None,
            ai_changed_count=st["changed"] if st else 0,
            ai_wrong_to_right=st["w2r"] if st else 0,
            ai_right_to_wrong=st["r2w"] if st else 0,
            ai_stayed_right=st["sr"] if st else 0,
            ai_stayed_wrong=st["sw"] if st else 0,
            feedback_unclear=st["unclear"] if st else 0,
            feedback_incorrect=st["incorrect"] if st else 0,
        )

    return rows_by_attempt_id, pre_rows_by_attempt_id, extra_by_attempt_id


def summarize_attempts_bulk(
    db: Session,
    attempts: Sequence[Attempt],
) -> tuple[dict[int, list[AnswerMetricRow]], dict[int, AttemptExtraStats]]:
    rows_by_attempt_id, _pre_rows, extra_by_attempt_id = _load_attempt_rows(db, attempts)
    return rows_by_attempt_id, extra_by_attempt_id


def _answered_counts_by_attempt_id(
    db: Session,
    attempts: Sequence[Attempt],
) -> dict[int, int]:
    attempt_ids = [attempt.id for attempt in attempts]
    if not attempt_ids:
        return {}

    rows = db.execute(
        select(Answer.attempt_id, func.count(Answer.id))
        .where(
            Answer.attempt_id.in_(attempt_ids),
            Answer.answer_text != "",
        )
        .group_by(Answer.attempt_id)
    ).all()
    return {attempt_id: int(answered_count) for attempt_id, answered_count in rows}


def summarize_attempt_groups(
    db: Session,
    users: Sequence[User],
    metric_attempts: Sequence[Attempt],
    progress_attempts: Sequence[Attempt],
) -> dict[int, AdminUserMetricsSummary]:
    """Summarize user performance from metric attempts and progress from all attempts."""
    answered_counts_by_attempt_id = _answered_counts_by_attempt_id(db, progress_attempts)
    rows_by_attempt_id, pre_rows_by_attempt_id, extra_by_attempt_id = _load_attempt_rows(
        db, metric_attempts
    )
    submitted_attempts_by_user_id: dict[int, int] = {}
    in_progress_attempts_by_user_id: dict[int, int] = {}
    submitted_answered_by_user_id: dict[int, int] = {}
    in_progress_answered_by_user_id: dict[int, int] = {}
    metric_rows_by_user_id: dict[int, list[AnswerMetricRow]] = {}
    pre_rows_by_user_id: dict[int, list[AnswerMetricRow]] = {}
    extra_accum_by_user_id: dict[int, dict[str, int]] = {}

    for attempt in progress_attempts:
        answered_count = answered_counts_by_attempt_id.get(attempt.id, 0)
        if attempt.status == STATUS_SUBMITTED:
            submitted_attempts_by_user_id[attempt.user_id] = (
                submitted_attempts_by_user_id.get(attempt.user_id, 0) + 1
            )
            submitted_answered_by_user_id[attempt.user_id] = (
                submitted_answered_by_user_id.get(attempt.user_id, 0) + answered_count
            )
        elif attempt.status == STATUS_IN_PROGRESS:
            in_progress_attempts_by_user_id[attempt.user_id] = (
                in_progress_attempts_by_user_id.get(attempt.user_id, 0) + 1
            )
            in_progress_answered_by_user_id[attempt.user_id] = (
                in_progress_answered_by_user_id.get(attempt.user_id, 0) + answered_count
            )

    for attempt in metric_attempts:
        metric_rows_by_user_id.setdefault(attempt.user_id, []).extend(
            rows_by_attempt_id.get(attempt.id, [])
        )
        pre_rows_by_user_id.setdefault(attempt.user_id, []).extend(
            pre_rows_by_attempt_id.get(attempt.id, [])
        )
        extra = extra_by_attempt_id.get(attempt.id)
        if extra is not None:
            acc = extra_accum_by_user_id.setdefault(
                attempt.user_id,
                {
                    "time": 0,
                    "changed": 0,
                    "w2r": 0,
                    "r2w": 0,
                    "sr": 0,
                    "sw": 0,
                    "unclear": 0,
                    "incorrect": 0,
                },
            )
            acc["time"] += extra.total_time_seconds
            acc["changed"] += extra.ai_changed_count
            acc["w2r"] += extra.ai_wrong_to_right
            acc["r2w"] += extra.ai_right_to_wrong
            acc["sr"] += extra.ai_stayed_right
            acc["sw"] += extra.ai_stayed_wrong
            acc["unclear"] += extra.feedback_unclear
            acc["incorrect"] += extra.feedback_incorrect

    summaries: dict[int, AdminUserMetricsSummary] = {}
    for user in users:
        metrics = summarize_attempt_metrics(metric_rows_by_user_id.get(user.id, []))
        pre_rows = pre_rows_by_user_id.get(user.id, [])
        pre_metrics = (
            summarize_attempt_metrics(pre_rows) if any(r.answer_text for r in pre_rows) else None
        )
        acc = extra_accum_by_user_id.get(user.id, {})
        total_time = acc.get("time", 0)
        summaries[user.id] = AdminUserMetricsSummary(
            submitted_attempts=submitted_attempts_by_user_id.get(user.id, 0),
            in_progress_attempts=in_progress_attempts_by_user_id.get(user.id, 0),
            submitted_answered=submitted_answered_by_user_id.get(user.id, 0),
            in_progress_answered=in_progress_answered_by_user_id.get(user.id, 0),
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
            total_time_seconds=total_time,
            avg_time_seconds=(total_time / metrics.answered) if metrics.answered else None,
            pre_ai_accuracy=pre_metrics.accuracy if pre_metrics else None,
            pre_ai_auc=pre_metrics.auc if pre_metrics else None,
            ai_changed_count=acc.get("changed", 0),
            ai_wrong_to_right=acc.get("w2r", 0),
            ai_right_to_wrong=acc.get("r2w", 0),
            ai_stayed_right=acc.get("sr", 0),
            ai_stayed_wrong=acc.get("sw", 0),
            feedback_unclear=acc.get("unclear", 0),
            feedback_incorrect=acc.get("incorrect", 0),
        )
    return summaries


def summarize_users_metrics(
    db: Session,
    users: Sequence[User],
) -> dict[int, AdminUserMetricsSummary]:
    """Summarize submitted performance plus current progress for the given users."""
    user_ids = [user.id for user in users]
    if not user_ids:
        return {}

    progress_attempts = list(
        db.scalars(
            select(Attempt)
            .where(
                Attempt.user_id.in_(user_ids),
                Attempt.status.in_((STATUS_SUBMITTED, STATUS_IN_PROGRESS)),
            )
            .order_by(Attempt.user_id, Attempt.id)
        ).all()
    )
    metric_attempts = [
        attempt for attempt in progress_attempts if attempt.status == STATUS_SUBMITTED
    ]
    return summarize_attempt_groups(db, users, metric_attempts, progress_attempts)
