"""Central allocation for the teaching site. The caller owns the baseline transaction."""

from __future__ import annotations

import json
import secrets
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import ALL_TRIAL_ARMS, ROLE_DOCTOR, TrialAllocation, User
from app.schemas_teach import BaselineSubmitInput
from app.services.trial_arms import trial_arm_capacity, trial_arm_counts


def lock_enrollment(db: Session) -> None:
    """Serialize allocation and administrative changes before reading the current user.

    SQLite's default legacy driver does not start a transaction on the authentication
    SELECT. Reserve the writer now, across processes and across all strata.
    """
    conn = db.connection()
    if conn.dialect.name == "sqlite":
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        return
    if conn.dialect.name == "postgresql":
        conn.exec_driver_sql("LOCK TABLE trial_allocations IN SHARE ROW EXCLUSIVE MODE")
        return
    msg = "当前数据库没有配置教学试验随机分组事务锁"
    raise RuntimeError(msg)


def stratum_key(payload: BaselineSubmitInput) -> str:
    """Both items are required, validated choices. There is no missing-data stratum."""
    course = "completed" if payload.pathology_status == "已修完" else "not_completed"
    slides = "none" if payload.thyroid_fna_slides_viewed == "0 张" else "some"
    return f"pathology_course={course}|thyroid_fna_slides={slides}"


def _new_block(db: Session, key: str) -> list[TrialAllocation]:
    last = db.scalar(
        select(func.max(TrialAllocation.block_no)).where(TrialAllocation.stratum_key == key)
    )
    number = 0 if last is None else last + 1
    rng = secrets.SystemRandom()
    size = rng.choice(settings.trial_block_sizes)
    arms = list(ALL_TRIAL_ARMS) * (size // len(ALL_TRIAL_ARMS))
    rng.shuffle(arms)
    slots = [
        TrialAllocation(
            stratum_key=key, block_no=number, block_size=size, position=i, arm=arm, status="open"
        )
        for i, arm in enumerate(arms)
    ]
    db.add_all(slots)
    return slots


def allocate_at_baseline(
    db: Session, user: User, payload: BaselineSubmitInput, now: datetime
) -> bool:
    """Take one concealed slot, preserving prior assignments. False means full.

    Only called on the first validated baseline under lock_enrollment. Do not commit
    independently: a rolled-back baseline must consume neither a slot nor capacity.
    """
    if user.role != ROLE_DOCTOR or user.trial_arm:
        return True
    counts = trial_arm_counts(db)
    cap = trial_arm_capacity()
    if min(counts.values()) >= cap:
        return False

    key = stratum_key(payload)
    slots = list(
        db.scalars(
            select(TrialAllocation)
            .where(TrialAllocation.stratum_key == key, TrialAllocation.status == "open")
            .order_by(TrialAllocation.block_no, TrialAllocation.position)
        )
    )
    # A fresh complete block necessarily contains at least one arm with a free place.
    while True:
        for slot in slots:
            if counts[slot.arm] >= cap:
                slot.status = "skipped_full"
                continue
            slot.status = "assigned"
            slot.user_id = user.id
            slot.assigned_at = now
            slot.strata_json = json.dumps(
                {
                    "pathology_status": payload.pathology_status,
                    "thyroid_fna_slides_viewed": payload.thyroid_fna_slides_viewed,
                },
                ensure_ascii=False,
            )
            user.trial_arm = slot.arm
            return True
        slots = _new_block(db, key)
