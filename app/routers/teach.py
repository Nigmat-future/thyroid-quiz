"""AI 教学评估站 API：按模式开始作答、受控查看 AI 建议、导入建议、导出对照数据。

设计约束：
- 只在 SITE_PROFILE=teaching 的部署上启用，研究站数据库不会混入 AI 辅助作答。
- 作答模式在 attempt 创建时固定，不能逐题切换。
- AI 建议离线预先生成、导入后冻结；是否放行由服务端按模式判定。
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import require_profile_complete, require_role
from app.config import settings
from app.db import get_db
from app.models import (
    ALL_ATTEMPT_MODES,
    MODE_AI_REVIEW,
    MODE_INDEPENDENT,
    ROLE_ADMIN,
    ROLE_AUTHOR,
    ROLE_DOCTOR,
    STATUS_IN_PROGRESS,
    STATUS_SUBMITTED,
    TRIAL_ARM_LABELS,
    AiSuggestion,
    Answer,
    Attempt,
    Question,
    Task,
    User,
)
from app.schemas import AnswerSnapshot, AttemptInProgress
from app.schemas_teach import (
    AiCoverage,
    AiSuggestionAdminItem,
    AiSuggestionImport,
    AiSuggestionImportResult,
    AiSuggestionView,
    FinalAnswerInput,
    TeachAttemptCreate,
)
from app.services.answers import to_snapshot
from app.services.attempt_views import build_in_progress_view
from app.services.fna import is_answer_correct
from app.services.trial_arms import (
    ai_enabled_ids_for_attempt,
    assign_trial_arm,
    batch_ai_share,
    batch_phase,
    effective_batch_mode,
    select_ai_question_ids,
    shuffled_question_order,
)


def _require_teaching_site() -> None:
    if not settings.is_teaching_site:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "本站未启用 AI 教学评估")


teach_router = APIRouter(
    prefix="/api/teach", tags=["teach"], dependencies=[Depends(_require_teaching_site)]
)


def _task_or_404(db: Session, code: str) -> Task:
    task = db.scalar(select(Task).where(Task.code == code))
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")
    return task


def _batch_question_ids(db: Session, task_id: int, batch_index: int) -> list[int]:
    return list(
        db.scalars(
            select(Question.id).where(
                Question.task_id == task_id,
                Question.batch_index == batch_index,
                Question.is_deleted == 0,
            )
        ).all()
    )


def _ai_question_ids(db: Session, task_id: int) -> set[int]:
    return set(
        db.scalars(
            select(AiSuggestion.question_id)
            .join(Question, Question.id == AiSuggestion.question_id)
            .where(Question.task_id == task_id, Question.is_deleted == 0)
        ).all()
    )


# ---------- 判读者：任务入口 ----------


@teach_router.get("/tasks", response_model=list[dict])
def list_teach_tasks(
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> list[dict]:
    """已发布任务 × 批次 × 模式的入口状态。学员首次进入时随机入组。"""
    if user.role == ROLE_DOCTOR and not user.trial_arm:
        if assign_trial_arm(db, user) is not None:
            db.commit()
    tasks = db.scalars(select(Task).where(Task.is_published == 1).order_by(Task.id)).all()
    out: list[dict] = []
    for task in tasks:
        questions = db.execute(
            select(Question.id, Question.batch_index).where(
                Question.task_id == task.id, Question.is_deleted == 0
            )
        ).all()
        if not questions:
            continue
        with_ai = _ai_question_ids(db, task.id)
        attempts = db.scalars(
            select(Attempt).where(Attempt.user_id == user.id, Attempt.task_id == task.id)
        ).all()
        by_key: dict[tuple[int, str], Attempt] = {}
        for attempt in attempts:
            key = (attempt.batch_index, attempt.mode)
            current = by_key.get(key)
            if current is None or attempt.status == STATUS_IN_PROGRESS:
                by_key[key] = attempt

        submitted_batches = {
            attempt.batch_index for attempt in attempts if attempt.status == STATUS_SUBMITTED
        }
        attempt_ids = [attempt.id for attempt in by_key.values()]
        answered_qids_by_att: dict[int, set[int]] = {}
        finalized_qids_by_att: dict[int, set[int]] = {}
        locked_qids_by_att: dict[int, set[int]] = {}
        if attempt_ids:
            for att_id, qid, ai_final_at, first_locked_at in db.execute(
                select(
                    Answer.attempt_id,
                    Answer.question_id,
                    Answer.ai_final_at,
                    Answer.first_locked_at,
                ).where(
                    Answer.attempt_id.in_(attempt_ids),
                    Answer.answer_text != "",
                )
            ).all():
                aid = int(att_id)
                answered_qids_by_att.setdefault(aid, set()).add(int(qid))
                if ai_final_at is not None:
                    finalized_qids_by_att.setdefault(aid, set()).add(int(qid))
                if first_locked_at is not None:
                    locked_qids_by_att.setdefault(aid, set()).add(int(qid))

        batches: dict[int, list[int]] = {}
        for question_id, batch_index in questions:
            batches.setdefault(int(batch_index or 0), []).append(question_id)

        ordered_batches = sorted(batches)
        gate_batches = user.role == ROLE_DOCTOR
        batch_rows = []
        for batch_index in ordered_batches:
            ids = batches[batch_index]
            ai_ready = all(question_id in with_ai for question_id in ids)
            effective_mode = effective_batch_mode(user.trial_arm, batch_index, ai_ready)
            share = batch_ai_share(user.trial_arm, batch_index) if ai_ready else 0.0
            ai_count = (
                0
                if effective_mode == MODE_INDEPENDENT
                else min(len(ids), max(1, round(len(ids) * share)))
            )
            earlier = [b for b in ordered_batches if b < batch_index]
            unlocked = not gate_batches or all(b in submitted_batches for b in earlier)
            modes = {}
            for mode in ALL_ATTEMPT_MODES:
                attempt = by_key.get((batch_index, mode))
                if attempt is not None:
                    ans_qids = answered_qids_by_att.get(attempt.id, set())
                    fin_qids = finalized_qids_by_att.get(attempt.id, set())
                    lock_qids = locked_qids_by_att.get(attempt.id, set())
                    answered = len(ans_qids)
                    if mode == MODE_AI_REVIEW and ai_ready:
                        assigned = attempt.ai_question_ids
                        ai_set = with_ai if assigned is None else (assigned & with_ai)
                        completed = sum(
                            1
                            for qid in ans_qids
                            if ((qid in fin_qids) if qid in ai_set else (qid in lock_qids))
                        )
                    else:
                        completed = len(lock_qids)
                else:
                    answered = 0
                    completed = 0
                modes[mode] = {
                    "status": attempt.status if attempt else "not_started",
                    "attempt_id": attempt.id if attempt else None,
                    "answered": answered,
                    "completed": completed,
                }
            batch_rows.append(
                {
                    "batch_index": batch_index,
                    "total": len(ids),
                    "ai_ready": ai_ready,
                    "effective_mode": effective_mode,
                    "phase": batch_phase(batch_index),
                    "ai_count": ai_count,
                    "unlocked": unlocked,
                    "modes": modes,
                }
            )
        out.append(
            {
                "code": task.code,
                "name": task.name,
                "description": task.description,
                "answer_options": task.answer_options,
                "trial_arm": user.trial_arm,
                "trial_arm_label": TRIAL_ARM_LABELS.get(user.trial_arm or "", ""),
                "enrollment_full": user.role == ROLE_DOCTOR and not user.trial_arm,
                "training_batches": settings.teach_training_batches,
                "n_questions": len(questions),
                "n_with_ai": len(with_ai),
                "batches": batch_rows,
            }
        )
    return out


@teach_router.post(
    "/attempts", response_model=AttemptInProgress, status_code=status.HTTP_201_CREATED
)
def create_or_resume_teach_attempt(
    payload: TeachAttemptCreate,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AttemptInProgress:
    task = _task_or_404(db, payload.task_code)
    if not task.is_published:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")
    question_ids = _batch_question_ids(db, task.id, payload.batch_index)
    if not question_ids:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "该批次不存在或暂无题目")
    if user.role == ROLE_DOCTOR and not user.trial_arm:
        if assign_trial_arm(db, user) is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "本研究四个组的名额均已满")
        db.commit()
    with_ai = _ai_question_ids(db, task.id)
    ai_ready = all(question_id in with_ai for question_id in question_ids)
    # 作答模式由分组与批次决定（训练批次按组提供 AI，测试批次一律独立作答），不听前端
    effective_mode = effective_batch_mode(user.trial_arm, payload.batch_index, ai_ready)

    same_slot = (
        Attempt.user_id == user.id,
        Attempt.task_id == task.id,
        Attempt.batch_index == payload.batch_index,
        Attempt.mode == effective_mode,
    )
    attempt = db.scalar(select(Attempt).where(*same_slot, Attempt.status == STATUS_IN_PROGRESS))
    if attempt is None:
        if db.scalar(select(Attempt.id).where(*same_slot)) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "该批次在此模式下已提交")
        if user.role == ROLE_DOCTOR:
            submitted = set(
                db.scalars(
                    select(Attempt.batch_index).where(
                        Attempt.user_id == user.id,
                        Attempt.task_id == task.id,
                        Attempt.status == STATUS_SUBMITTED,
                    )
                ).all()
            )
            earlier = sorted(
                {
                    int(b)
                    for b in db.scalars(
                        select(Question.batch_index)
                        .where(Question.task_id == task.id, Question.is_deleted == 0)
                        .distinct()
                    ).all()
                    if int(b) < payload.batch_index
                }
            )
            missing = [b for b in earlier if b not in submitted]
            if missing:
                raise HTTPException(
                    status.HTTP_409_CONFLICT, f"请按顺序作答：先完成第 {missing[0] + 1} 批"
                )
        ai_json: str | None = None
        share = batch_ai_share(user.trial_arm, payload.batch_index)
        if effective_mode != MODE_INDEPENDENT and 0.0 < share < 1.0:
            selected_ids = select_ai_question_ids(
                db,
                task_id=task.id,
                batch_index=payload.batch_index,
                user_id=user.id,
                ratio=share,
            )
            ai_json = json.dumps(selected_ids)
        order = shuffled_question_order(
            question_ids, user_id=user.id, task_id=task.id, batch_index=payload.batch_index
        )
        attempt = Attempt(
            user_id=user.id,
            task_id=task.id,
            batch_index=payload.batch_index,
            mode=effective_mode,
            ai_question_ids_json=ai_json,
            question_order_json=json.dumps(order),
            status=STATUS_IN_PROGRESS,
        )
        db.add(attempt)
        db.commit()
        db.refresh(attempt)
    return build_in_progress_view(db, attempt, task)


# ---------- 判读者：提交首答 / 查看 AI 建议 ----------


def _own_open_attempt(db: Session, attempt_id: int, user: User) -> Attempt:
    attempt = db.get(Attempt, attempt_id)
    if attempt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "答题记录不存在")
    if attempt.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "无权访问该答题记录")
    if attempt.status != STATUS_IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "该答题已提交")
    return attempt


def _question_of_attempt(db: Session, attempt: Attempt, question_id: int) -> Question:
    question = db.get(Question, question_id)
    if (
        question is None
        or question.is_deleted
        or question.task_id != attempt.task_id
        or question.batch_index != attempt.batch_index
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "题目不存在")
    return question


@teach_router.post(
    "/attempts/{attempt_id}/questions/{question_id}/final", response_model=AnswerSnapshot
)
def confirm_final_answer(
    attempt_id: int,
    question_id: int,
    payload: FinalAnswerInput,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AnswerSnapshot:
    """AI 后复核的第二次作答：看完 AI 建议后维持或修改判读。每题只能确认一次。"""
    attempt = _own_open_attempt(db, attempt_id, user)
    if attempt.mode != MODE_AI_REVIEW:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "只有 AI 后复核模式需要确认最终判读")
    question = _question_of_attempt(db, attempt, question_id)
    if question.id not in ai_enabled_ids_for_attempt(db, attempt, [question]):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "本题在本轮作答中属于独立判读题，无需 AI 定稿"
        )
    task = db.get(Task, attempt.task_id)
    if task is None or payload.answer_text not in set(task.answer_options):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "答案不在选项列表里")
    answer = db.scalar(
        select(Answer).where(Answer.attempt_id == attempt.id, Answer.question_id == question.id)
    )
    if answer is None or answer.ai_revealed_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "请先查看 AI 建议，再确认最终判读")
    if answer.ai_final_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "该题的最终判读已确认，不能再修改")
    now = datetime.utcnow()
    answer.answer_text = payload.answer_text
    answer.ai_final_at = now
    answer.updated_at = now
    attempt.updated_at = now
    db.commit()
    db.refresh(answer)
    return to_snapshot(answer)


@teach_router.post(
    "/attempts/{attempt_id}/questions/{question_id}/lock", response_model=AnswerSnapshot
)
def lock_first_answer(
    attempt_id: int,
    question_id: int,
    payload: FinalAnswerInput,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AnswerSnapshot:
    """无 AI 的题：提交首答并锁定，之后不能再改。重复提交同一答案视为成功。"""
    attempt = _own_open_attempt(db, attempt_id, user)
    question = _question_of_attempt(db, attempt, question_id)
    if question.id in ai_enabled_ids_for_attempt(db, attempt, [question]):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "本题提供 AI 建议，请用“锁定首答，查看 AI”锁定首答"
        )
    task = db.get(Task, attempt.task_id)
    if task is None or payload.answer_text not in set(task.answer_options):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "答案不在选项列表里")

    def find() -> Answer | None:
        return db.scalar(
            select(Answer).where(Answer.attempt_id == attempt.id, Answer.question_id == question.id)
        )

    answer = find()
    if answer is None:
        answer = Answer(attempt_id=attempt.id, question_id=question.id)
        db.add(answer)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            answer = find()
            if answer is None:
                raise
    if answer.first_locked_at is not None:
        if answer.answer_text == payload.answer_text:
            return to_snapshot(answer)
        raise HTTPException(status.HTTP_409_CONFLICT, "本题首答已锁定，不能再修改")
    now = datetime.utcnow()
    answer.answer_text = payload.answer_text
    answer.first_locked_at = now
    answer.updated_at = now
    attempt.updated_at = now
    db.commit()
    db.refresh(answer)
    return to_snapshot(answer)


@teach_router.post(
    "/attempts/{attempt_id}/questions/{question_id}/ai", response_model=AiSuggestionView
)
def reveal_ai_suggestion(
    attempt_id: int,
    question_id: int,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AiSuggestionView:
    """按模式放行 AI 建议，并记下首次查看时间与当时的首答。可重复调用。"""
    attempt = _own_open_attempt(db, attempt_id, user)
    if attempt.mode == MODE_INDEPENDENT:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "独立作答模式不提供 AI 建议")

    question = _question_of_attempt(db, attempt, question_id)
    if question.id not in ai_enabled_ids_for_attempt(db, attempt, [question]):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "本题在本轮作答中属于独立判读题，不提供 AI 建议"
        )
    suggestion = db.scalar(select(AiSuggestion).where(AiSuggestion.question_id == question.id))
    if suggestion is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "该题暂无 AI 建议")

    answer = db.scalar(
        select(Answer).where(Answer.attempt_id == attempt.id, Answer.question_id == question.id)
    )
    if attempt.mode == MODE_AI_REVIEW and (answer is None or not answer.answer_text):
        raise HTTPException(status.HTTP_409_CONFLICT, "请先独立作答，再查看 AI 建议")

    if answer is None:
        answer = Answer(attempt_id=attempt.id, question_id=question.id)
        db.add(answer)
        try:
            db.flush()
        except IntegrityError:
            # 自动保存恰好同时建了这一行：改用已存在的记录。
            db.rollback()
            answer = db.scalar(
                select(Answer).where(
                    Answer.attempt_id == attempt_id, Answer.question_id == question_id
                )
            )
            if answer is None:
                raise
    if answer.ai_revealed_at is None:
        now = datetime.utcnow()
        answer.ai_revealed_at = now
        answer.pre_ai_answer_text = answer.answer_text or None
        if answer.first_locked_at is None:
            answer.first_locked_at = now
        db.commit()
        db.refresh(answer)

    return AiSuggestionView(
        question_id=question.id,
        suggested_label=suggestion.suggested_label,
        confidence_level=suggestion.confidence_level,
        features=suggestion.features,
        rationale=suggestion.rationale,
        source_kind=suggestion.source_kind,
        model_name=suggestion.model_name,
        probabilities=suggestion.probabilities,
        pre_ai_answer_text=answer.pre_ai_answer_text,
        revealed_at=answer.ai_revealed_at,
    )


# ---------- author/admin：导入 AI 建议 ----------

_manage = require_role(ROLE_ADMIN, ROLE_AUTHOR)


@teach_router.get("/tasks/{code}/ai-suggestions", response_model=AiCoverage)
def ai_coverage(
    code: str, _: User = Depends(_manage), db: Session = Depends(get_db)
) -> AiCoverage:
    task = _task_or_404(db, code)
    qids = list(
        db.scalars(
            select(Question.id).where(Question.task_id == task.id, Question.is_deleted == 0)
        ).all()
    )
    rows = (
        db.execute(
            select(
                AiSuggestion.model_name,
                AiSuggestion.source_kind,
                AiSuggestion.prompt_version,
            ).where(AiSuggestion.question_id.in_(qids))
        ).all()
        if qids
        else []
    )
    locked_count = (
        int(
            db.scalar(
                select(func.count(func.distinct(Answer.question_id))).where(
                    Answer.question_id.in_(qids), Answer.ai_revealed_at.is_not(None)
                )
            )
            or 0
        )
        if qids
        else 0
    )
    return AiCoverage(
        total=len(qids),
        with_ai=len(rows),
        locked=locked_count,
        model_names=sorted({r[0] for r in rows if r[0]}),
        source_kinds=sorted({r[1] for r in rows if r[1]}),
        prompt_versions=sorted({r[2] for r in rows if r[2]}),
    )


@teach_router.get("/tasks/{code}/ai-suggestions/items", response_model=list[AiSuggestionAdminItem])
def list_ai_suggestion_items(
    code: str, user: User = Depends(_manage), db: Session = Depends(get_db)
) -> list[AiSuggestionAdminItem]:
    task = _task_or_404(db, code)
    if user.role != ROLE_ADMIN and task.created_by != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "你没有权限管理此任务")
    questions = db.scalars(
        select(Question)
        .where(Question.task_id == task.id, Question.is_deleted == 0)
        .order_by(Question.batch_index, Question.batch_position, Question.order_index, Question.id)
    ).all()
    if not questions:
        return []
    qids = [q.id for q in questions]
    suggestions = {
        row.question_id: row
        for row in db.scalars(select(AiSuggestion).where(AiSuggestion.question_id.in_(qids))).all()
    }
    revealed = set(
        db.scalars(
            select(Answer.question_id)
            .where(Answer.question_id.in_(qids), Answer.ai_revealed_at.is_not(None))
            .distinct()
        ).all()
    )
    out: list[AiSuggestionAdminItem] = []
    for q in questions:
        s = suggestions.get(q.id)
        if s is None:
            continue
        out.append(
            AiSuggestionAdminItem(
                question_id=q.id,
                image_sha256=q.image_sha256,
                suggested_label=s.suggested_label,
                confidence_level=s.confidence_level or "",
                features=s.features,
                rationale=s.rationale or "",
                probabilities=s.probabilities,
                source_kind=s.source_kind,
                model_name=s.model_name or "",
                prompt_version=s.prompt_version or "",
                locked=q.id in revealed,
            )
        )
    return out


@teach_router.get("/tasks/{code}/ai-suggestions/export.json")
def export_ai_suggestions_json(
    code: str, user: User = Depends(_manage), db: Session = Depends(get_db)
) -> dict:
    items = list_ai_suggestion_items(code=code, user=user, db=db)
    model_name = items[0].model_name if items and items[0].model_name else "ThyroMentor"
    source_kind = items[0].source_kind if items else "classifier"
    prompt_version = items[0].prompt_version if items else ""
    return {
        "model_name": model_name,
        "source_kind": source_kind,
        "prompt_version": prompt_version,
        "items": [
            {
                "question_id": item.question_id,
                "image_sha256": item.image_sha256,
                "suggested_label": item.suggested_label,
                "confidence_level": item.confidence_level,
                "features": item.features,
                "rationale": item.rationale,
                **({"probabilities": item.probabilities} if item.probabilities else {}),
            }
            for item in items
        ],
    }


@teach_router.put("/tasks/{code}/ai-suggestions", response_model=AiSuggestionImportResult)
def import_ai_suggestions(
    code: str,
    payload: AiSuggestionImport,
    _: User = Depends(_manage),
    db: Session = Depends(get_db),
) -> AiSuggestionImportResult:
    task = _task_or_404(db, code)
    options = set(task.answer_options)
    questions = db.scalars(
        select(Question).where(Question.task_id == task.id, Question.is_deleted == 0)
    ).all()
    by_id = {question.id: question for question in questions}
    by_sha = {question.image_sha256: question for question in questions}

    binary_risk_keys = {"恶性", "良性"}
    for item in payload.items:
        if item.suggested_label not in options:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, f"建议等级不在任务选项里：{item.suggested_label}"
            )
        if item.probabilities:
            prob_keys = set(item.probabilities)
            if not (prob_keys <= options or prob_keys <= binary_risk_keys):
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST, "probabilities 含有任务选项以外的类别"
                )

    revealed = set(
        db.scalars(
            select(Answer.question_id)
            .where(Answer.question_id.in_(by_id), Answer.ai_revealed_at.is_not(None))
            .distinct()
        ).all()
    )
    existing = {
        row.question_id: row
        for row in db.scalars(
            select(AiSuggestion).where(AiSuggestion.question_id.in_(by_id))
        ).all()
    }

    result = AiSuggestionImportResult()
    now = datetime.utcnow()
    for item in payload.items:
        question = (
            by_id.get(item.question_id)
            if item.question_id is not None
            else by_sha.get(item.image_sha256 or "")
        )
        if question is None:
            result.not_found.append(str(item.question_id or item.image_sha256))
            continue
        if question.id in revealed:
            result.locked.append(question.id)
            continue
        row = existing.get(question.id)
        if row is None:
            row = AiSuggestion(question_id=question.id)
            db.add(row)
            existing[question.id] = row
            result.created += 1
        else:
            result.updated += 1
        row.suggested_label = item.suggested_label
        row.confidence_level = item.confidence_level
        row.features_json = json.dumps(item.features, ensure_ascii=False)
        row.rationale = item.rationale.strip()
        row.probabilities_json = (
            json.dumps(item.probabilities, ensure_ascii=False) if item.probabilities else None
        )
        row.source_kind = payload.source_kind
        row.model_name = payload.model_name
        row.prompt_version = payload.prompt_version
        row.updated_at = now
    db.commit()
    return result


# ---------- admin：导出人机对照数据 ----------

_EXPORT_HEADER = [
    "attempt_id",
    "username",
    "trial_arm",
    "phase",
    "mode",
    "attempt_status",
    "task_code",
    "batch_index",
    "question_id",
    "order_index",
    "display_position",
    "ground_truth",
    "ai_assigned",
    "pre_ai_answer",
    "final_answer",
    "ai_label",
    "ai_model",
    "first_locked_at",
    "ai_revealed_at",
    "ai_final_at",
    "changed_after_ai",
    "final_agrees_with_ai",
    "pre_ai_correct",
    "final_correct",
    "ai_correct",
    "ai_effect",
    "ai_disagree_reason",
    "time_spent_seconds",
]


# (首答是否正确, 终答是否正确) -> AI 的影响
_AI_EFFECT = {
    (False, True): "wrong_to_right",  # 带对
    (True, False): "right_to_wrong",  # 带错
    (True, True): "stayed_right",
    (False, False): "stayed_wrong",
}


def _flag(value: bool | None) -> str:
    return "" if value is None else ("1" if value else "0")


def _export_rows(db: Session) -> Iterator[bytes]:
    buf = io.StringIO()
    writer = csv.writer(buf)

    def flush() -> bytes:
        data = buf.getvalue().encode("utf-8")
        buf.seek(0)
        buf.truncate()
        return data

    writer.writerow(_EXPORT_HEADER)
    yield b"\xef\xbb\xbf" + flush()

    rows = db.execute(
        select(
            Answer, Attempt, Question, User.username, User.trial_arm, Task.code, AiSuggestion
        )
        .join(Attempt, Attempt.id == Answer.attempt_id)
        .join(Question, Question.id == Answer.question_id)
        .join(User, User.id == Attempt.user_id)
        .join(Task, Task.id == Attempt.task_id)
        .outerjoin(AiSuggestion, AiSuggestion.question_id == Question.id)
        .order_by(Attempt.id, Question.batch_position, Question.order_index, Question.id)
    )
    positions: dict[int, dict[int, int]] = {}
    for answer, attempt, question, username, trial_arm, task_code, suggestion in rows:
        if attempt.id not in positions:
            positions[attempt.id] = {qid: i for i, qid in enumerate(attempt.question_order or [])}
        display_position = positions[attempt.id].get(question.id)
        saw_ai = answer.ai_revealed_at is not None
        assigned_ids = attempt.ai_question_ids
        ai_assigned = (
            attempt.mode != MODE_INDEPENDENT
            and suggestion is not None
            and (assigned_ids is None or question.id in assigned_ids)
        )
        ai_label = suggestion.suggested_label if suggestion else ""
        truth = question.ground_truth
        changed = None
        agrees = None
        pre_correct = None
        final_correct = None
        if answer.answer_text:
            final_correct = is_answer_correct(answer.answer_text, truth)
        if saw_ai and answer.answer_text:
            agrees = answer.answer_text == ai_label
            if answer.pre_ai_answer_text:
                changed = answer.answer_text != answer.pre_ai_answer_text
                pre_correct = is_answer_correct(answer.pre_ai_answer_text, truth)
        # 只有“先答、看 AI、再确认”完整走完的题才判定 AI 的影响
        effect = ""
        if answer.ai_final_at is not None and pre_correct is not None:
            effect = _AI_EFFECT[(pre_correct, bool(final_correct))]
        writer.writerow(
            [
                attempt.id,
                username,
                trial_arm or "",
                batch_phase(attempt.batch_index),
                attempt.mode,
                attempt.status,
                task_code,
                attempt.batch_index,
                question.id,
                question.order_index,
                "" if display_position is None else display_position + 1,
                question.ground_truth,
                _flag(ai_assigned),
                answer.pre_ai_answer_text or "",
                answer.answer_text,
                ai_label,
                suggestion.model_name if suggestion else "",
                answer.first_locked_at.isoformat() if answer.first_locked_at else "",
                answer.ai_revealed_at.isoformat() if saw_ai else "",
                answer.ai_final_at.isoformat() if answer.ai_final_at else "",
                _flag(changed),
                _flag(agrees),
                _flag(pre_correct),
                _flag(final_correct),
                _flag(is_answer_correct(ai_label, truth)) if suggestion else "",
                effect,
                answer.ai_disagree_reason or "",
                answer.time_spent_seconds,
            ]
        )
        yield flush()


@teach_router.get("/export.csv")
def export_teach_csv(
    _: User = Depends(require_role(ROLE_ADMIN)), db: Session = Depends(get_db)
) -> StreamingResponse:
    return StreamingResponse(
        _export_rows(db),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="teach_answers.csv"'},
    )
