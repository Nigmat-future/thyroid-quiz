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
import statistics
from collections.abc import Iterator
from datetime import datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_profile_complete, require_role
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
    TRIAL_ARM_AI_BATCHES,
    TRIAL_ARM_LABELS,
    AiSuggestion,
    Answer,
    AnswerFinalRevision,
    Attempt,
    Question,
    Task,
    TrialAllocation,
    User,
    UserBaseline,
    UserDeviceLog,
    UserPostSurvey,
)
from app.schemas import AnswerSnapshot, AttemptInProgress
from app.schemas_teach import (
    POST_MOST_HELPFUL_AI_OPTION,
    AiCoverage,
    AiRevealInput,
    AiSuggestionAdminItem,
    AiSuggestionImport,
    AiSuggestionImportResult,
    AiSuggestionView,
    BaselineSubmitInput,
    BaselineView,
    FinalAnswerInput,
    PostTrainingSurveyInput,
    PostTrainingSurveyView,
    TeachAttemptCreate,
)
from app.services.answers import to_snapshot
from app.services.attempt_views import build_in_progress_view
from app.services.device_log import record_device_event
from app.services.fna import is_answer_correct
from app.services.trial_allocation import allocate_at_baseline, lock_enrollment
from app.services.trial_arms import (
    ai_enabled_ids_for_attempt,
    batch_ai_share,
    batch_phase,
    effective_batch_mode,
    enrollment_full,
    select_ai_question_ids,
    shuffled_question_order,
    trial_arm_capacity,
)


def _require_teaching_site() -> None:
    if not settings.is_teaching_site:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "本站未启用 AI 教学评估")


teach_router = APIRouter(
    prefix="/api/teach", tags=["teach"], dependencies=[Depends(_require_teaching_site)]
)


@teach_router.get("/arm-capacity")
def get_arm_capacity(_: User = Depends(require_role(ROLE_ADMIN))) -> JSONResponse:
    return JSONResponse(
        {"per_arm": trial_arm_capacity()},
        headers={"Cache-Control": "private, no-store"},
    )


@teach_router.get("/guide/images/{number}", response_class=FileResponse)
def guide_image(number: int, user: User = Depends(get_current_user)) -> FileResponse:
    if user.role == ROLE_DOCTOR and not user.baseline_completed:
        raise HTTPException(403, "请先完成基线表")
    if not 1 <= number <= 10:
        raise HTTPException(404)
    # 独立于题库和 /storage 通用图片路由，沿用 Word 内嵌图片编号。
    folder = settings.storage_dir.parent / "reading-guide-v1"
    suffix = "png" if number == 9 else "jpeg"
    path = folder / f"image{number}.{suffix}"
    if not path.is_file():
        raise HTTPException(404, "教学图不存在")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600", "Vary": "Cookie"})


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
    request: Request,
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> list[dict]:
    """查询入口状态，不在读取任务时分组。"""
    record_device_event(db, user_id=user.id, request=request, event_type="visit")
    learner = user.role == ROLE_DOCTOR
    needs_baseline = learner and not user.baseline_completed
    pending = learner and (needs_baseline or not user.trial_arm)
    full = learner and not user.trial_arm and enrollment_full(db)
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
            ai_ready = not pending and all(question_id in with_ai for question_id in ids)
            effective_mode = effective_batch_mode(user.trial_arm, batch_index, ai_ready)
            share = batch_ai_share(user.trial_arm, batch_index) if ai_ready else 0.0
            ai_count = (
                0
                if effective_mode == MODE_INDEPENDENT
                else min(len(ids), max(1, round(len(ids) * share)))
            )
            earlier = [b for b in ordered_batches if b < batch_index]
            unlocked = not gate_batches or (
                not pending and all(b in submitted_batches for b in earlier)
            )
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
                "baseline_required": needs_baseline,
                "enrollment_full": full,
                "post_training_completed": user.post_training_completed,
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
    if user.role == ROLE_DOCTOR:
        if not user.baseline_completed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "请先完成知情同意与基线信息表")
        if not user.trial_arm:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "尚未获得研究名额，请联系研究者")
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
    """AI 后复核的第二次作答：看完 AI 建议后维持或修改判读。

    交卷前允许返回修改第二次作答并重新点击确认；每次新的确认都会按序号写入
    `answer_final_revisions` 表，保留完整的多次锁定轨迹以便分析犹豫程度。
    首答 (`pre_ai_answer_text` / `first_locked_at`) 永不被修改。
    """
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

    now = datetime.utcnow()
    existing_revs = list(
        db.scalars(
            select(AnswerFinalRevision)
            .where(AnswerFinalRevision.answer_id == answer.id)
            .order_by(AnswerFinalRevision.revision_no.asc(), AnswerFinalRevision.id.asc())
        ).all()
    )

    if answer.ai_final_at is not None:
        if answer.answer_text == payload.answer_text:
            return to_snapshot(answer, final_confirm_count=max(len(existing_revs), 1))
        if not existing_revs:
            # 兼容迁移前已定稿的旧数据：先补写第 1 条确认记录，再追加新修订
            db.add(
                AnswerFinalRevision(
                    answer_id=answer.id,
                    attempt_id=attempt.id,
                    question_id=question.id,
                    revision_no=1,
                    previous_answer_text=answer.pre_ai_answer_text,
                    answer_text=answer.answer_text,
                    confirmed_at=answer.ai_final_at,
                )
            )
            next_rev_no = 2
        else:
            next_rev_no = existing_revs[-1].revision_no + 1
        previous_text = answer.answer_text
    else:
        next_rev_no = (existing_revs[-1].revision_no + 1) if existing_revs else 1
        previous_text = answer.pre_ai_answer_text

    db.add(
        AnswerFinalRevision(
            answer_id=answer.id,
            attempt_id=attempt.id,
            question_id=question.id,
            revision_no=next_rev_no,
            previous_answer_text=previous_text,
            answer_text=payload.answer_text,
            confirmed_at=now,
        )
    )
    answer.answer_text = payload.answer_text
    answer.ai_final_at = now
    answer.updated_at = now
    attempt.updated_at = now
    db.commit()
    db.refresh(answer)
    return to_snapshot(answer, final_confirm_count=next_rev_no)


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
    payload: AiRevealInput | None = Body(default=None),
    user: User = Depends(require_profile_complete),
    db: Session = Depends(get_db),
) -> AiSuggestionView:
    """按模式放行 AI 建议，并记下首次查看时间与当时的首答。可重复调用。

    请求体可带首答（answer_text）：首次解锁时与「锁定首答、记录 AI 前判读」在同一次提交里完成，
    前端不必先等自动保存返回。已经解锁过的题，请求体里的首答一律忽略。
    """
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

    first_text = ((payload.answer_text if payload else None) or "").strip()
    if first_text:
        task = db.get(Task, attempt.task_id)
        if task is None or first_text not in set(task.answer_options):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "答案不在选项列表里")

    answer = db.scalar(
        select(Answer).where(Answer.attempt_id == attempt.id, Answer.question_id == question.id)
    )
    if attempt.mode == MODE_AI_REVIEW and not first_text and (
        answer is None or not answer.answer_text
    ):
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
        if first_text and answer.first_locked_at is None:
            answer.answer_text = first_text
            answer.updated_at = now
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


# ---------- 受试者知情同意与基线信息表 ----------


def _baseline_view(user: User, row: UserBaseline | None) -> BaselineView:
    if row is None:
        return BaselineView(
            completed=user.baseline_completed,
            completed_at=user.baseline_completed_at,
        )
    try:
        consent = json.loads(row.consent_items_json or "{}")
    except (TypeError, ValueError):
        consent = {}
    try:
        payload = json.loads(row.payload_json or "{}")
    except (TypeError, ValueError):
        payload = {}
    return BaselineView(
        completed=True,
        completed_at=user.baseline_completed_at or row.updated_at,
        consent=consent if isinstance(consent, dict) else {},
        payload=payload if isinstance(payload, dict) else {},
    )


@teach_router.get("/baseline", response_model=BaselineView)
def get_my_baseline(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BaselineView:
    row = db.scalar(select(UserBaseline).where(UserBaseline.user_id == user.id))
    return _baseline_view(user, row)


@teach_router.post("/baseline", response_model=BaselineView, status_code=status.HTTP_201_CREATED)
def submit_my_baseline(
    payload: BaselineSubmitInput,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BaselineView:
    lock_enrollment(db)
    db.refresh(user)
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "账号已停用")
    now = datetime.utcnow()
    consent_dict = payload.consent.model_dump()
    data_dict = payload.model_dump(exclude={"consent"})
    row = db.scalar(select(UserBaseline).where(UserBaseline.user_id == user.id))
    if row is not None:
        original = _baseline_view(user, row)
        if original.consent != consent_dict or original.payload != data_dict:
            raise HTTPException(status.HTTP_409_CONFLICT, "已提交的基线资料已锁定，无法覆盖")
        return original
    if not allocate_at_baseline(db, user, payload, now):
        raise HTTPException(status.HTTP_409_CONFLICT, "研究名额已满，未提交基线资料")
    row = UserBaseline(
        user_id=user.id,
        consent_confirmed=1,
        consent_items_json=json.dumps(consent_dict, ensure_ascii=False),
        payload_json=json.dumps(data_dict, ensure_ascii=False),
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    user.baseline_completed_at = now
    user.display_name = payload.name
    user.work_hospital = payload.school
    db.commit()
    db.refresh(row)
    db.refresh(user)
    return _baseline_view(user, row)


_BASELINE_EXPORT_HEADER = [
    "user_id",
    "username",
    "trial_arm",
    "completed_at",
    "consent_voluntary",
    "consent_randomization",
    "consent_independent",
    "name",
    "school",
    "gender",
    "age",
    "hukou",
    "grade",
    "major",
    "major_other",
    "class_name",
    "pathology_status",
    "pathology_score",
    "imaging_status",
    "thyroid_learning",
    "stats_ebm_status",
    "ai_usage_freq",
    "used_medical_imaging_ai",
    "ai_main_purpose",
    *[f"ai_att_{i}" for i in range(1, 11)],
    "ai_att_dim1_usage_mean",
    "ai_att_dim2_trust_mean",
    "ai_att_dim3_critical_rev_mean",
    "ai_att_dim4_ethics_mean",
    "ai_att_total_mean",
    "academic_rank",
    "thyroid_slides_viewed",
    "ptc_features_familiarity",
    "microscope_experience",
    "research_experience",
    "eye_condition",
    *[f"cfq_{i}" for i in range(1, 12)],
    "cfq_physical_score",
    "cfq_mental_score",
    "cfq_total_score",
    "cfq_binary_score",
    "thyroid_fna_slides_viewed",
    "allocation_method",
    "trial_stratum",
    "allocated_arm",
    "allocated_at",
]


def _fmt_mean(nums: list[int | float]) -> str:
    return f"{sum(nums) / len(nums):.3f}" if nums else ""


def _export_baseline_rows(db: Session) -> Iterator[bytes]:
    buf = io.StringIO()
    writer = csv.writer(buf)

    def flush() -> bytes:
        data = buf.getvalue().encode("utf-8")
        buf.seek(0)
        buf.truncate()
        return data

    writer.writerow(_BASELINE_EXPORT_HEADER)
    yield b"\xef\xbb\xbf" + flush()

    rows = db.execute(
        select(UserBaseline, User, TrialAllocation)
        .select_from(UserBaseline)
        .join(User, User.id == UserBaseline.user_id)
        .outerjoin(TrialAllocation, TrialAllocation.user_id == User.id)
        .order_by(UserBaseline.created_at.asc(), UserBaseline.id.asc())
    ).all()
    for baseline, user, allocation in rows:
        try:
            consent = json.loads(baseline.consent_items_json or "{}")
        except (TypeError, ValueError):
            consent = {}
        try:
            data = json.loads(baseline.payload_json or "{}")
        except (TypeError, ValueError):
            data = {}
        att = data.get("ai_attitude") if isinstance(data.get("ai_attitude"), list) else []
        att_vals = [int(x) for x in att[:10]] if len(att) >= 10 else []
        dim1 = _fmt_mean(att_vals[0:3]) if len(att_vals) == 10 else ""
        dim2 = _fmt_mean(att_vals[3:6]) if len(att_vals) == 10 else ""
        # 第 7、8 条反向计分（6 - score）
        dim3_items = [6 - att_vals[6], 6 - att_vals[7]] if len(att_vals) == 10 else []
        dim3 = _fmt_mean(dim3_items) if dim3_items else ""
        dim4 = _fmt_mean(att_vals[8:10]) if len(att_vals) == 10 else ""
        att_total = (
            _fmt_mean([*att_vals[0:6], *dim3_items, *att_vals[8:10]])
            if len(att_vals) == 10
            else ""
        )

        cfq = data.get("cfq_fatigue") if isinstance(data.get("cfq_fatigue"), list) else []
        cfq_vals = [int(x) for x in cfq[:11]] if len(cfq) >= 11 else []
        cfq_phys = str(sum(cfq_vals[0:7])) if len(cfq_vals) == 11 else ""
        cfq_ment = str(sum(cfq_vals[7:11])) if len(cfq_vals) == 11 else ""
        cfq_tot = str(sum(cfq_vals)) if len(cfq_vals) == 11 else ""
        cfq_bin = str(sum(1 for v in cfq_vals if v >= 2)) if len(cfq_vals) == 11 else ""

        completed_at = user.baseline_completed_at or baseline.updated_at
        writer.writerow(
            [
                user.id,
                user.username,
                user.trial_arm or "",
                completed_at.isoformat() if completed_at else "",
                _flag(bool(consent.get("voluntary"))),
                _flag(bool(consent.get("randomization"))),
                _flag(bool(consent.get("independent"))),
                data.get("name", ""),
                data.get("school", ""),
                data.get("gender", ""),
                data.get("age", ""),
                data.get("hukou", ""),
                data.get("grade", ""),
                data.get("major", ""),
                data.get("major_other") or "",
                data.get("class_name", ""),
                data.get("pathology_status", ""),
                data.get("pathology_score") or "",
                data.get("imaging_status", ""),
                data.get("thyroid_learning", ""),
                data.get("stats_ebm_status", ""),
                data.get("ai_usage_freq", ""),
                data.get("used_medical_imaging_ai", ""),
                data.get("ai_main_purpose") or "",
                *(att_vals if len(att_vals) == 10 else [""] * 10),
                dim1,
                dim2,
                dim3,
                dim4,
                att_total,
                data.get("academic_rank", ""),
                data.get("thyroid_slides_viewed", ""),
                data.get("ptc_features_familiarity", ""),
                data.get("microscope_experience", ""),
                data.get("research_experience", ""),
                data.get("eye_condition", ""),
                *(cfq_vals if len(cfq_vals) == 11 else [""] * 11),
                cfq_phys,
                cfq_ment,
                cfq_tot,
                cfq_bin,
                data.get("thyroid_fna_slides_viewed", ""),
                allocation.method if allocation else ("legacy" if user.trial_arm else ""),
                allocation.stratum_key if allocation else "",
                allocation.arm if allocation else "",
                allocation.assigned_at.isoformat() if allocation and allocation.assigned_at else "",
            ]
        )
        yield flush()


@teach_router.get("/baseline/export.csv")
def export_teach_baselines_csv(
    _: User = Depends(require_role(ROLE_ADMIN)), db: Session = Depends(get_db)
) -> StreamingResponse:
    return StreamingResponse(
        _export_baseline_rows(db),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="teach_baselines.csv"'},
    )


# ---------- 阶段一（前 500 题）完成后测问卷 ----------


def _ai_attitude_scores(att: object) -> tuple[float, float, float, float, float] | None:
    if not isinstance(att, list) or len(att) < 10:
        return None
    vals = [int(x) for x in att[:10]]
    dim1 = sum(vals[0:3]) / 3
    dim2 = sum(vals[3:6]) / 3
    dim3_items = [6 - vals[6], 6 - vals[7]]
    dim3 = sum(dim3_items) / 2
    dim4 = sum(vals[8:10]) / 2
    total = sum([*vals[0:6], *dim3_items, *vals[8:10]]) / 10
    return dim1, dim2, dim3, dim4, total


def _user_has_training_ai(user: User) -> bool:
    """无 AI 对照组（g1_ai0）返回 False；其余三组及未入组管理员/作者预览返回 True。"""
    if not user.trial_arm:
        return True
    return TRIAL_ARM_AI_BATCHES.get(user.trial_arm, 0) > 0


def _post_survey_view(user: User, row: UserPostSurvey | None) -> PostTrainingSurveyView:
    include_ai = _user_has_training_ai(user)
    if row is None:
        return PostTrainingSurveyView(
            completed=user.post_training_completed,
            completed_at=user.post_training_completed_at,
            include_ai_section=include_ai,
        )
    try:
        payload = json.loads(row.payload_json or "{}")
    except (TypeError, ValueError):
        payload = {}
    return PostTrainingSurveyView(
        completed=True,
        completed_at=user.post_training_completed_at or row.updated_at,
        include_ai_section=include_ai,
        payload=payload if isinstance(payload, dict) else {},
    )


@teach_router.get("/post-training", response_model=PostTrainingSurveyView)
def get_my_post_training(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PostTrainingSurveyView:
    row = db.scalar(select(UserPostSurvey).where(UserPostSurvey.user_id == user.id))
    return _post_survey_view(user, row)


@teach_router.post(
    "/post-training",
    response_model=PostTrainingSurveyView,
    status_code=status.HTTP_201_CREATED,
)
def submit_my_post_training(
    payload: PostTrainingSurveyInput,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PostTrainingSurveyView:
    include_ai = _user_has_training_ai(user)
    data_dict = payload.model_dump()
    if include_ai:
        if not payload.ai_attitude or len(payload.ai_attitude) != 10:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "AI 信任与态度量表共 10 题，请完成全部 10 题后再提交",
            )
    else:
        if payload.most_helpful == POST_MOST_HELPFUL_AI_OPTION:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "当前阶段未包含 AI 辅助，请选择其他最有帮助的方面",
            )
        data_dict["ai_attitude"] = None
    now = datetime.utcnow()
    row = db.scalar(select(UserPostSurvey).where(UserPostSurvey.user_id == user.id))
    if row is None:
        row = UserPostSurvey(
            user_id=user.id,
            payload_json=json.dumps(data_dict, ensure_ascii=False),
            created_at=now,
            updated_at=now,
        )
        db.add(row)
    else:
        row.payload_json = json.dumps(data_dict, ensure_ascii=False)
        row.updated_at = now
    if user.post_training_completed_at is None:
        user.post_training_completed_at = now
    db.commit()
    db.refresh(row)
    db.refresh(user)
    return _post_survey_view(user, row)


_POST_EXPORT_HEADER = [
    "user_id",
    "username",
    "display_name",
    "trial_arm",
    "completed_at",
    *[f"post_ai_att_{i}" for i in range(1, 11)],
    "post_ai_att_dim1_usage_mean",
    "post_ai_att_dim2_trust_mean",
    "post_ai_att_dim3_critical_rev_mean",
    "post_ai_att_dim4_ethics_mean",
    "post_ai_att_total_mean",
    "delta_ai_att_dim1_usage",
    "delta_ai_att_dim2_trust",
    "delta_ai_att_dim3_critical_rev",
    "delta_ai_att_dim4_ethics",
    "delta_ai_att_total",
    "fatigue_nrs",
    "eye_fatigue",
    "focus_level",
    "fatigue_change",
    "perceived_gain",
    "test_confidence",
    "most_helpful",
    "perceived_difficulty",
    "feedback_text",
]


def _export_post_training_rows(db: Session) -> Iterator[bytes]:
    buf = io.StringIO()
    writer = csv.writer(buf)

    def flush() -> bytes:
        data = buf.getvalue().encode("utf-8")
        buf.seek(0)
        buf.truncate()
        return data

    writer.writerow(_POST_EXPORT_HEADER)
    yield b"\xef\xbb\xbf" + flush()

    baselines_by_uid: dict[int, tuple[float, float, float, float, float]] = {}
    for b in db.scalars(select(UserBaseline)).all():
        try:
            bdata = json.loads(b.payload_json or "{}")
        except (TypeError, ValueError):
            bdata = {}
        scores = _ai_attitude_scores(bdata.get("ai_attitude"))
        if scores is not None:
            baselines_by_uid[b.user_id] = scores

    rows = db.execute(
        select(UserPostSurvey, User)
        .join(User, User.id == UserPostSurvey.user_id)
        .order_by(UserPostSurvey.created_at.asc(), UserPostSurvey.id.asc())
    ).all()
    for survey, user in rows:
        try:
            data = json.loads(survey.payload_json or "{}")
        except (TypeError, ValueError):
            data = {}
        att = data.get("ai_attitude") if isinstance(data.get("ai_attitude"), list) else []
        att_vals = [int(x) for x in att[:10]] if len(att) >= 10 else []
        post_scores = _ai_attitude_scores(att_vals)
        base_scores = baselines_by_uid.get(user.id)
        if post_scores is not None:
            post_fmt = [f"{v:.3f}" for v in post_scores]
        else:
            post_fmt = [""] * 5
        if post_scores is not None and base_scores is not None:
            delta_fmt = [f"{p - b:.3f}" for p, b in zip(post_scores, base_scores, strict=True)]
        else:
            delta_fmt = [""] * 5
        completed_at = user.post_training_completed_at or survey.updated_at
        writer.writerow(
            [
                user.id,
                user.username,
                user.display_name or "",
                user.trial_arm or "",
                completed_at.isoformat() if completed_at else "",
                *(att_vals if len(att_vals) == 10 else [""] * 10),
                *post_fmt,
                *delta_fmt,
                data.get("fatigue_nrs", ""),
                data.get("eye_fatigue", ""),
                data.get("focus_level", ""),
                data.get("fatigue_change", ""),
                data.get("perceived_gain", ""),
                data.get("test_confidence", ""),
                data.get("most_helpful", ""),
                data.get("perceived_difficulty", ""),
                data.get("feedback_text", ""),
            ]
        )
        yield flush()


@teach_router.get("/post-training/export.csv")
def export_teach_post_training_csv(
    _: User = Depends(require_role(ROLE_ADMIN)), db: Session = Depends(get_db)
) -> StreamingResponse:
    return StreamingResponse(
        _export_post_training_rows(db),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="teach_post_training.csv"'},
    )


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
    "pre_ai_time_seconds",
    "post_ai_time_seconds",
    "zoomed",
    "zoom_count",
    "pre_ai_zoom_count",
    "post_ai_zoom_count",
    "blur_count",
    "away_seconds",
    "is_fast_response",
    "final_confirm_count",
    "final_revision_count",
    "first_final_answer",
    "first_final_at",
    "final_history_json",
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

    revs_by_answer: dict[int, list[AnswerFinalRevision]] = {}
    for rev in db.scalars(
        select(AnswerFinalRevision).order_by(
            AnswerFinalRevision.answer_id.asc(),
            AnswerFinalRevision.revision_no.asc(),
            AnswerFinalRevision.id.asc(),
        )
    ).all():
        revs_by_answer.setdefault(rev.answer_id, []).append(rev)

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
        revs = revs_by_answer.get(answer.id, [])
        confirm_count = len(revs) if revs else (1 if answer.ai_final_at is not None else 0)
        revision_count = max(0, confirm_count - 1)
        first_final_answer = (
            revs[0].answer_text
            if revs
            else (answer.answer_text if answer.ai_final_at is not None else "")
        )
        first_final_at = (
            revs[0].confirmed_at.isoformat()
            if revs
            else (answer.ai_final_at.isoformat() if answer.ai_final_at else "")
        )
        history_json = (
            json.dumps(
                [
                    {
                        "seq": r.revision_no,
                        "answer": r.answer_text,
                        "prev": r.previous_answer_text or "",
                        "at": r.confirmed_at.isoformat(),
                    }
                    for r in revs
                ],
                ensure_ascii=False,
            )
            if revs
            else ""
        )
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
                answer.pre_ai_time_seconds or 0,
                answer.post_ai_time_seconds or 0,
                _flag((answer.zoom_count or 0) > 0),
                answer.zoom_count or 0,
                answer.pre_ai_zoom_count or 0,
                answer.post_ai_zoom_count or 0,
                answer.blur_count or 0,
                answer.away_seconds or 0,
                _flag(bool(answer.answer_text) and (answer.time_spent_seconds or 0) < 2),
                confirm_count,
                revision_count,
                first_final_answer,
                first_final_at,
                history_json,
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


_REVISIONS_EXPORT_HEADER = [
    "revision_id",
    "attempt_id",
    "username",
    "trial_arm",
    "task_code",
    "batch_index",
    "question_id",
    "revision_no",
    "pre_ai_answer",
    "ai_label",
    "previous_answer",
    "answer_text",
    "agrees_with_ai",
    "is_correct",
    "ground_truth",
    "confirmed_at",
    "seconds_since_ai_reveal",
    "seconds_since_prev_confirm",
]


def _export_final_revision_rows(db: Session) -> Iterator[bytes]:
    buf = io.StringIO()
    writer = csv.writer(buf)

    def flush() -> bytes:
        data = buf.getvalue().encode("utf-8")
        buf.seek(0)
        buf.truncate()
        return data

    writer.writerow(_REVISIONS_EXPORT_HEADER)
    yield b"\xef\xbb\xbf" + flush()

    rows = db.execute(
        select(
            AnswerFinalRevision,
            Answer,
            Attempt,
            Question,
            User.username,
            User.trial_arm,
            Task.code,
            AiSuggestion,
        )
        .join(Answer, Answer.id == AnswerFinalRevision.answer_id)
        .join(Attempt, Attempt.id == AnswerFinalRevision.attempt_id)
        .join(Question, Question.id == AnswerFinalRevision.question_id)
        .join(User, User.id == Attempt.user_id)
        .join(Task, Task.id == Attempt.task_id)
        .outerjoin(AiSuggestion, AiSuggestion.question_id == Question.id)
        .order_by(
            Attempt.id.asc(),
            AnswerFinalRevision.answer_id.asc(),
            AnswerFinalRevision.revision_no.asc(),
            AnswerFinalRevision.id.asc(),
        )
    )
    prev_time_by_answer: dict[int, datetime] = {}
    for rev, answer, attempt, question, username, trial_arm, task_code, suggestion in rows:
        ai_label = suggestion.suggested_label if suggestion else ""
        since_reveal = ""
        if answer.ai_revealed_at and rev.confirmed_at:
            delta_reveal = max(0.0, (rev.confirmed_at - answer.ai_revealed_at).total_seconds())
            since_reveal = f"{delta_reveal:.2f}"
        prev_at = prev_time_by_answer.get(answer.id)
        since_prev = ""
        if prev_at and rev.confirmed_at:
            since_prev = f"{max(0.0, (rev.confirmed_at - prev_at).total_seconds()):.2f}"
        prev_time_by_answer[answer.id] = rev.confirmed_at

        writer.writerow(
            [
                rev.id,
                attempt.id,
                username,
                trial_arm or "",
                task_code,
                attempt.batch_index,
                question.id,
                rev.revision_no,
                answer.pre_ai_answer_text or "",
                ai_label,
                rev.previous_answer_text or "",
                rev.answer_text,
                _flag(rev.answer_text == ai_label) if ai_label else "",
                _flag(is_answer_correct(rev.answer_text, question.ground_truth)),
                question.ground_truth,
                rev.confirmed_at.isoformat(),
                since_reveal,
                since_prev,
            ]
        )
        yield flush()


@teach_router.get("/final-revisions.csv")
def export_teach_final_revisions_csv(
    _: User = Depends(require_role(ROLE_ADMIN)), db: Session = Depends(get_db)
) -> StreamingResponse:
    return StreamingResponse(
        _export_final_revision_rows(db),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="teach_final_revisions.csv"'},
    )


_QC_EXPORT_HEADER = [
    "user_id",
    "username",
    "display_name",
    "trial_arm",
    "baseline_completed",
    "post_training_completed",
    "total_answered",
    "training_answered",
    "test_answered",
    "fast_response_count",
    "fast_response_rate",
    "median_time_seconds",
    "median_pre_ai_time_seconds",
    "median_post_ai_time_seconds",
    "zoomed_questions",
    "zoom_rate",
    "post_ai_zoomed_questions",
    "post_ai_zoom_rate",
    "total_zoom_opens",
    "max_same_option_streak",
    "max_same_option_label",
    "final_revision_questions",
    "total_final_revisions",
    "blurred_questions",
    "blur_rate",
    "total_blur_count",
    "total_away_seconds",
    "test_blurred_questions",
    "test_blur_rate",
    "test_total_away_seconds",
    "distinct_devices",
    "distinct_ips",
    "shared_device_with_users",
    "duplicate_baseline_name_users",
    "device_flag",
]


def _longest_streak(labels: list[str]) -> tuple[int, str]:
    best_len = 0
    best_label = ""
    cur_len = 0
    cur_label = ""
    for label in labels:
        if not label:
            cur_len = 0
            cur_label = ""
            continue
        if label == cur_label:
            cur_len += 1
        else:
            cur_label = label
            cur_len = 1
        if cur_len > best_len:
            best_len = cur_len
            best_label = cur_label
    return best_len, best_label


def _fmt_median(values: list[int]) -> str:
    return f"{statistics.median(values):.2f}" if values else ""


def _export_qc_summary_rows(db: Session) -> Iterator[bytes]:
    buf = io.StringIO()
    writer = csv.writer(buf)

    def flush() -> bytes:
        data = buf.getvalue().encode("utf-8")
        buf.seek(0)
        buf.truncate()
        return data

    writer.writerow(_QC_EXPORT_HEADER)
    yield b"\xef\xbb\xbf" + flush()

    users = list(
        db.scalars(select(User).where(User.role == ROLE_DOCTOR).order_by(User.id.asc())).all()
    )
    doctor_usernames = {u.id: u.username for u in users}

    # 设备 / IP 日志汇总（仅学员之间互相交叉检查，避免管理员自测污染）
    devices_by_user: dict[int, set[str]] = {}
    ips_by_user: dict[int, set[str]] = {}
    users_by_device: dict[str, set[int]] = {}
    for uid, dev_id, ip_addr in db.execute(
        select(UserDeviceLog.user_id, UserDeviceLog.device_id, UserDeviceLog.ip_address)
    ).all():
        uid_int = int(uid)
        if uid_int not in doctor_usernames:
            continue
        if dev_id:
            devices_by_user.setdefault(uid_int, set()).add(dev_id)
            users_by_device.setdefault(dev_id, set()).add(uid_int)
        if ip_addr:
            ips_by_user.setdefault(uid_int, set()).add(ip_addr)

    # 基线表「姓名 + 院校」去重核查（辅助识别同人重注册 / 忘密码开新号）
    users_by_name_school: dict[tuple[str, str], set[int]] = {}
    name_school_by_user: dict[int, tuple[str, str]] = {}
    for b in db.scalars(select(UserBaseline)).all():
        if b.user_id not in doctor_usernames:
            continue
        try:
            bdata = json.loads(b.payload_json or "{}")
        except (TypeError, ValueError):
            bdata = {}
        name_norm = str(bdata.get("name") or "").strip().lower()
        school_norm = str(bdata.get("school") or "").strip().lower()
        if name_norm:
            key = (name_norm, school_norm)
            name_school_by_user[b.user_id] = key
            users_by_name_school.setdefault(key, set()).add(b.user_id)

    rev_counts: dict[int, int] = {}
    for aid, cnt in db.execute(
        select(AnswerFinalRevision.answer_id, func.count(AnswerFinalRevision.id)).group_by(
            AnswerFinalRevision.answer_id
        )
    ).all():
        rev_counts[int(aid)] = int(cnt)

    rows = db.execute(
        select(Answer, Attempt, Question)
        .join(Attempt, Attempt.id == Answer.attempt_id)
        .join(Question, Question.id == Answer.question_id)
        .where(Answer.answer_text != "")
    ).all()

    by_user: dict[int, list[tuple[int, int, Answer, Attempt]]] = {}
    pos_cache: dict[int, dict[int, int]] = {}
    for answer, attempt, question in rows:
        if attempt.id not in pos_cache:
            pos_cache[attempt.id] = {qid: i for i, qid in enumerate(attempt.question_order or [])}
        disp = pos_cache[attempt.id].get(question.id, question.batch_position)
        by_user.setdefault(attempt.user_id, []).append((attempt.batch_index, disp, answer, attempt))

    for user in users:
        entries = sorted(by_user.get(user.id, []), key=lambda item: (item[0], item[1], item[2].id))
        total_ans = len(entries)
        train_ans = sum(1 for b, _, _, _ in entries if batch_phase(b) == "training")
        test_ans = total_ans - train_ans
        times = [int(a.time_spent_seconds or 0) for _, _, a, _ in entries]
        pre_times = [
            int(a.pre_ai_time_seconds or 0)
            for _, _, a, _ in entries
            if (a.pre_ai_time_seconds or 0) > 0
        ]
        post_times = [
            int(a.post_ai_time_seconds or 0)
            for _, _, a, _ in entries
            if a.ai_revealed_at is not None
        ]
        fast_cnt = sum(1 for t in times if t < 2)
        fast_rate = f"{fast_cnt / total_ans:.4f}" if total_ans else ""
        zoomed_q = sum(1 for _, _, a, _ in entries if (a.zoom_count or 0) > 0)
        zoom_rate = f"{zoomed_q / total_ans:.4f}" if total_ans else ""
        ai_entries = [a for _, _, a, _ in entries if a.ai_revealed_at is not None]
        post_zoom_q = sum(1 for a in ai_entries if (a.post_ai_zoom_count or 0) > 0)
        post_zoom_rate = f"{post_zoom_q / len(ai_entries):.4f}" if ai_entries else ""
        total_zooms = sum(int(a.zoom_count or 0) for _, _, a, _ in entries)
        streak_len, streak_label = _longest_streak([a.answer_text for _, _, a, _ in entries])

        rev_q = 0
        rev_total = 0
        for _, _, a, _ in entries:
            cnt = rev_counts.get(a.id, 0)
            if cnt > 1:
                rev_q += 1
                rev_total += cnt - 1

        blur_q = sum(1 for _, _, a, _ in entries if (a.blur_count or 0) > 0)
        blur_rate = f"{blur_q / total_ans:.4f}" if total_ans else ""
        total_blurs = sum(int(a.blur_count or 0) for _, _, a, _ in entries)
        total_away = sum(int(a.away_seconds or 0) for _, _, a, _ in entries)
        test_entries = [a for b, _, a, _ in entries if batch_phase(b) == "test"]
        test_blur_q = sum(1 for a in test_entries if (a.blur_count or 0) > 0)
        test_blur_rate = f"{test_blur_q / len(test_entries):.4f}" if test_entries else ""
        test_away = sum(int(a.away_seconds or 0) for a in test_entries)

        u_devs = devices_by_user.get(user.id, set())
        u_ips = ips_by_user.get(user.id, set())
        shared_uids: set[int] = set()
        for dev_id in u_devs:
            shared_uids.update(users_by_device.get(dev_id, set()))
        shared_uids.discard(user.id)
        shared_names = sorted(doctor_usernames[i] for i in shared_uids if i in doctor_usernames)

        dup_uids: set[int] = set()
        ns_key = name_school_by_user.get(user.id)
        if ns_key is not None:
            dup_uids.update(users_by_name_school.get(ns_key, set()))
            dup_uids.discard(user.id)
        dup_names = sorted(doctor_usernames[i] for i in dup_uids if i in doctor_usernames)

        flags: list[str] = []
        if shared_names:
            flags.append("shared_device")
        if len(u_devs) > 1:
            flags.append("multi_device")
        if dup_names:
            flags.append("dup_baseline_name")

        writer.writerow(
            [
                user.id,
                user.username,
                user.display_name or "",
                user.trial_arm or "",
                _flag(user.baseline_completed),
                _flag(user.post_training_completed),
                total_ans,
                train_ans,
                test_ans,
                fast_cnt,
                fast_rate,
                _fmt_median(times),
                _fmt_median(pre_times),
                _fmt_median(post_times),
                zoomed_q,
                zoom_rate,
                post_zoom_q,
                post_zoom_rate,
                total_zooms,
                streak_len,
                streak_label,
                rev_q,
                rev_total,
                blur_q,
                blur_rate,
                total_blurs,
                total_away,
                test_blur_q,
                test_blur_rate,
                test_away,
                len(u_devs),
                len(u_ips),
                "|".join(shared_names),
                "|".join(dup_names),
                ";".join(flags),
            ]
        )
        yield flush()


@teach_router.get("/qc-summary.csv")
def export_teach_qc_summary_csv(
    _: User = Depends(require_role(ROLE_ADMIN)), db: Session = Depends(get_db)
) -> StreamingResponse:
    return StreamingResponse(
        _export_qc_summary_rows(db),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="teach_qc_summary.csv"'},
    )
