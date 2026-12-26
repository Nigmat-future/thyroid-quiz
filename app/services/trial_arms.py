"""Four-group RCT helpers for the teaching site.

- Random allocation on enrolment, capped per group (settings.trial_arm_capacity).
- Batches < settings.teach_training_batches are training; the rest are test (no AI).
- AI is assigned by whole batches: group 2 gets batch 1, group 3 batches 1–3, group 4
  batches 1–5 (every question in those batches has AI); group 1 never gets AI.
- Every learner sees the same questions in a batch, in their own deterministic order.
"""

from __future__ import annotations

import json
import random
import secrets
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    ALL_TRIAL_ARMS,
    MODE_AI_REVIEW,
    MODE_INDEPENDENT,
    ROLE_DOCTOR,
    TRIAL_ARM_AI_BATCHES,
    AiSuggestion,
    Attempt,
    Question,
    User,
)

PHASE_TRAINING = "training"
PHASE_TEST = "test"


# ---------- 入组 ----------


def trial_arm_capacity() -> int:
    return max(0, int(settings.trial_arm_capacity))


def trial_arm_counts(db: Session) -> dict[str, int]:
    # 只统计学员：注册后被改成作者/管理员的账号即使留着组别也不占名额
    rows = db.execute(
        select(User.trial_arm, func.count(User.id))
        .where(User.trial_arm.in_(ALL_TRIAL_ARMS), User.role == ROLE_DOCTOR)
        .group_by(User.trial_arm)
    ).all()
    counts = {arm: 0 for arm in ALL_TRIAL_ARMS}
    for arm, n in rows:
        counts[str(arm)] = int(n)
    return counts


def assign_trial_arm(db: Session, user: User, *, rng: random.Random | None = None) -> str | None:
    """Randomly allocate a learner to a group that still has places. Idempotent.

    Only learners (role=doctor) are allocated; admins/authors stay unassigned.
    Returns the arm, or None when every group is full. Caller commits.
    """
    if user.trial_arm or user.role != ROLE_DOCTOR:
        return user.trial_arm
    capacity = trial_arm_capacity()
    counts = trial_arm_counts(db)
    open_arms = [arm for arm in ALL_TRIAL_ARMS if counts.get(arm, 0) < capacity]
    if not open_arms:
        return None
    chooser = rng or secrets.SystemRandom()
    user.trial_arm = chooser.choice(open_arms)
    db.flush()
    return user.trial_arm


# ---------- 批次与 AI 剂量 ----------


def batch_phase(batch_index: int) -> str:
    return PHASE_TRAINING if batch_index < settings.teach_training_batches else PHASE_TEST


def batch_ai_share(trial_arm: str | None, batch_index: int) -> float:
    """Share of questions in this batch that come with AI for this learner (0 or 1)."""
    if batch_phase(batch_index) == PHASE_TEST:
        return 0.0
    if not trial_arm:
        # 未入组账号（管理员/作者预览）：训练批次全部带 AI，便于检查内容
        return 1.0
    return 1.0 if batch_index < TRIAL_ARM_AI_BATCHES.get(trial_arm, 0) else 0.0


def effective_batch_mode(trial_arm: str | None, batch_index: int, ai_ready: bool) -> str:
    if ai_ready and batch_ai_share(trial_arm, batch_index) > 0:
        return MODE_AI_REVIEW
    return MODE_INDEPENDENT


def _difficulty_of(note: str | None) -> str:
    if not note:
        return ""
    try:
        data = json.loads(note)
    except (TypeError, ValueError):
        return ""
    return str(data.get("difficulty", "")) if isinstance(data, dict) else ""


def _allocate_stratum_quotas(counts_by_bucket: dict[str, int], target_total: int) -> dict[str, int]:
    """Allocate `target_total` items proportionally across strata via Hamilton method."""
    total_items = sum(counts_by_bucket.values())
    if total_items <= 0 or target_total <= 0:
        return {bucket: 0 for bucket in counts_by_bucket}
    if target_total >= total_items:
        return dict(counts_by_bucket)

    raw = {
        bucket: (count * target_total) / total_items
        for bucket, count in counts_by_bucket.items()
    }
    quotas = {bucket: int(val) for bucket, val in raw.items()}
    remaining = target_total - sum(quotas.values())
    remainders = sorted(
        counts_by_bucket.keys(),
        key=lambda bucket: (-(raw[bucket] - quotas[bucket]), bucket),
    )
    for bucket in remainders:
        if remaining <= 0:
            break
        if quotas[bucket] < counts_by_bucket[bucket]:
            quotas[bucket] += 1
            remaining -= 1
    return quotas


def select_ai_question_ids(
    db: Session,
    *,
    task_id: int,
    batch_index: int,
    user_id: int,
    ratio: float,
    seed_salt: str = "thyromentor",
) -> list[int]:
    """Deterministic subset for AI, stratified by ground truth × difficulty (Hamilton quotas)."""
    if ratio <= 0:
        return []

    rows = db.execute(
        select(Question.id, Question.ground_truth, Question.note)
        .join(AiSuggestion, AiSuggestion.question_id == Question.id)
        .where(
            Question.task_id == task_id,
            Question.batch_index == batch_index,
            Question.is_deleted == 0,
        )
        .order_by(Question.batch_position, Question.order_index, Question.id)
    ).all()
    if not rows:
        return []
    if ratio >= 1.0:
        return [int(qid) for qid, _truth, _note in rows]

    buckets: dict[str, list[int]] = {}
    for qid, ground_truth, note in rows:
        key = f"{ground_truth or ''}|{_difficulty_of(note)}"
        buckets.setdefault(key, []).append(int(qid))

    target_total = max(1, min(len(rows), round(len(rows) * ratio)))
    quotas = _allocate_stratum_quotas(
        {bucket: len(qids) for bucket, qids in buckets.items()},
        target_total,
    )
    selected: list[int] = []
    for bucket in sorted(buckets):
        pool = list(buckets[bucket])
        rng = random.Random(
            f"{seed_salt}:u{user_id}:t{task_id}:b{batch_index}:r{ratio:.4f}:{bucket}"
        )
        rng.shuffle(pool)
        selected.extend(pool[: quotas.get(bucket, 0)])

    return sorted(selected)


def shuffled_question_order(
    question_ids: Sequence[int],
    *,
    user_id: int,
    task_id: int,
    batch_index: int,
    seed_salt: str = "thyromentor-order",
) -> list[int]:
    """Same questions for everyone in a batch, each learner in their own fixed order."""
    order = sorted(int(qid) for qid in question_ids)
    random.Random(f"{seed_salt}:u{user_id}:t{task_id}:b{batch_index}").shuffle(order)
    return order


def ai_enabled_ids_for_attempt(
    db: Session,
    attempt: Attempt,
    questions: Sequence[Question] | None = None,
) -> set[int]:
    """Return the set of question IDs in `attempt` that actually have AI revealed/allowed."""
    if attempt.mode == MODE_INDEPENDENT:
        return set()

    if questions is not None:
        qids = [question.id for question in questions]
        if not qids:
            return set()
        available = set(
            db.scalars(
                select(AiSuggestion.question_id).where(AiSuggestion.question_id.in_(qids))
            ).all()
        )
    else:
        available = set(
            db.scalars(
                select(AiSuggestion.question_id)
                .join(Question, Question.id == AiSuggestion.question_id)
                .where(
                    Question.task_id == attempt.task_id,
                    Question.batch_index == attempt.batch_index,
                    Question.is_deleted == 0,
                )
            ).all()
        )

    assigned = attempt.ai_question_ids
    if assigned is None:
        return available
    return available & assigned
