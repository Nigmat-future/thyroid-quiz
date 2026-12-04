"""Doctor-facing attempt view builders."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    MODE_INDEPENDENT,
    AiSuggestion,
    Answer,
    AnswerFinalRevision,
    Attempt,
    Question,
    Task,
)
from app.schemas import (
    AttemptHistoryItem,
    AttemptInProgress,
    AttemptResult,
    AttemptResultRow,
)
from app.services.answers import to_snapshot
from app.services.storage import public_url_of
from app.services.trial_arms import ai_enabled_ids_for_attempt, batch_phase


def questions_of_attempt(db: Session, attempt: Attempt) -> list[Question]:
    questions = list(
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
    order = attempt.question_order
    if order:
        # 教学站：按本人题序排列；不在题序里的题（理论上不会出现）排到最后
        rank = {qid: i for i, qid in enumerate(order)}
        questions.sort(key=lambda q: (rank.get(q.id, len(rank)), q.batch_position, q.id))
    return questions


def batch_total(db: Session, task_id: int) -> int:
    total = db.scalar(
        select(func.count(func.distinct(Question.batch_index))).where(
            Question.task_id == task_id,
            Question.is_deleted == 0,
        )
    )
    return int(total or 1)


def _question_total(db: Session, attempt: Attempt) -> int:
    total = db.scalar(
        select(func.count(Question.id)).where(
            Question.task_id == attempt.task_id,
            Question.batch_index == attempt.batch_index,
            Question.is_deleted == 0,
        )
    )
    return int(total or 0)


def _answered_total(db: Session, attempt: Attempt) -> int:
    answered = db.scalar(
        select(func.count(Answer.id)).where(
            Answer.attempt_id == attempt.id,
            Answer.answer_text != "",
        )
    )
    return int(answered or 0)


def build_in_progress_view(db: Session, attempt: Attempt, task: Task) -> AttemptInProgress:
    questions = questions_of_attempt(db, attempt)
    answers = db.scalars(select(Answer).where(Answer.attempt_id == attempt.id)).all()
    rev_counts: dict[int, int] = {}
    if answers:
        for qid, cnt in db.execute(
            select(AnswerFinalRevision.question_id, func.count(AnswerFinalRevision.id))
            .where(AnswerFinalRevision.attempt_id == attempt.id)
            .group_by(AnswerFinalRevision.question_id)
        ).all():
            rev_counts[int(qid)] = int(cnt)
    with_ai = ai_enabled_ids_for_attempt(db, attempt, questions)
    teaching = settings.is_teaching_site

    def public_question(position: int, question: Question) -> dict:
        if teaching:
            # 教学站：只暴露本人题序位置，不给全局题号与来源备注（来源路径会泄露良恶性，
            # 全局题号会让学员之间按编号对答案）。
            return {
                "id": question.id,
                "image_url": public_url_of(question.image_path),
                "order_index": position,
                "batch_index": question.batch_index,
                "batch_position": position,
                "note": None,
                "ai_available": question.id in with_ai,
            }
        return {
            "id": question.id,
            "image_url": public_url_of(question.image_path),
            "order_index": question.order_index,
            "batch_index": question.batch_index,
            "batch_position": question.batch_position,
            "note": question.note,
            "ai_available": question.id in with_ai,
        }

    phase = batch_phase(attempt.batch_index) if teaching else ""

    return AttemptInProgress(
        id=attempt.id,
        task_code=task.code,
        task_name=task.name,
        answer_options=task.answer_options,
        status=attempt.status,
        mode=attempt.mode,
        batch_index=attempt.batch_index,
        batch_total=batch_total(db, task.id),
        started_at=attempt.started_at,
        updated_at=attempt.updated_at,
        questions=[public_question(i, question) for i, question in enumerate(questions)],
        answers=[
            to_snapshot(answer, final_confirm_count=rev_counts.get(answer.question_id))
            for answer in answers
        ],
        lock_first_answer=teaching,
        phase=phase,
    )


def build_result_view(db: Session, attempt: Attempt) -> AttemptResult:
    task = db.get(Task, attempt.task_id)
    questions = questions_of_attempt(db, attempt)
    answers = db.scalars(select(Answer).where(Answer.attempt_id == attempt.id)).all()
    answer_map = {answer.question_id: answer for answer in answers}

    suggestions_by_qid: dict[int, str] = {}
    if attempt.mode != MODE_INDEPENDENT and questions:
        revealed_qids = [
            answer.question_id
            for answer in answers
            if answer.ai_revealed_at is not None
        ]
        if revealed_qids:
            suggestions_by_qid = {
                row.question_id: row.suggested_label
                for row in db.scalars(
                    select(AiSuggestion).where(AiSuggestion.question_id.in_(revealed_qids))
                ).all()
            }

    teaching = settings.is_teaching_site
    rows: list[AttemptResultRow] = []
    for position, question in enumerate(questions):
        answer = answer_map.get(question.id)
        saw_ai = bool(answer and answer.ai_revealed_at is not None)
        rows.append(
            AttemptResultRow(
                question_id=question.id,
                image_url=public_url_of(question.image_path),
                order_index=position if teaching else question.order_index,
                batch_index=question.batch_index,
                batch_position=position if teaching else question.batch_position,
                answer_text=answer.answer_text if answer else "",
                note=answer.note if answer else "",
                image_feedback=answer.image_feedback if answer else "",
                review_flag=bool(answer and answer.review_flag),
                time_spent_seconds=answer.time_spent_seconds if answer else 0,
                pre_ai_answer_text=answer.pre_ai_answer_text if saw_ai else None,
                ai_suggested_label=suggestions_by_qid.get(question.id) if saw_ai else None,
                ai_final_confirmed=bool(answer and answer.ai_final_at is not None),
                ai_disagree_reason=(answer.ai_disagree_reason or "") if answer else "",
            )
        )

    return AttemptResult(
        id=attempt.id,
        task_code=task.code if task else "",
        task_name=task.name if task else "(已删除)",
        status=attempt.status,
        mode=attempt.mode,
        batch_index=attempt.batch_index,
        total=len(rows),
        answered=sum(1 for row in rows if row.answer_text),
        submitted_at=attempt.submitted_at or attempt.updated_at,
        rows=rows,
    )


def build_attempt_history_items(db: Session, attempts: list[Attempt]) -> list[AttemptHistoryItem]:
    items: list[AttemptHistoryItem] = []
    for attempt in attempts:
        task = db.get(Task, attempt.task_id)
        items.append(
            AttemptHistoryItem(
                id=attempt.id,
                task_code=task.code if task else "",
                task_name=task.name if task else "(已删除)",
                status=attempt.status,
                mode=attempt.mode,
                batch_index=attempt.batch_index,
                batch_total=batch_total(db, task.id) if task else 1,
                answered=_answered_total(db, attempt),
                total=_question_total(db, attempt),
                started_at=attempt.started_at,
                submitted_at=attempt.submitted_at,
            )
        )
    return items
