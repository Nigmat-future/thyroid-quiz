"""提交尝试事件：写入与按 attempt 聚合。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    SUBMIT_EVENT_SOURCE_CLIENT,
    SUBMIT_EVENT_SOURCE_SERVER,
    SUBMIT_EVENT_STAGE_API,
    SUBMIT_EVENT_STAGE_REVIEW,
    SUBMIT_OUTCOME_API_SUCCESS,
    SUBMIT_OUTCOME_BLOCKED_UNANSWERED,
    SUBMIT_OUTCOME_CONFIRM_CLICKED,
    SUBMIT_OUTCOME_MODAL_OPENED,
    Attempt,
    AttemptSubmitEvent,
)


@dataclass(frozen=True)
class SubmitEventAggregate:
    submit_click_count: int = 0
    blocked_unanswered_count: int = 0
    modal_opened_count: int = 0
    confirm_clicked_count: int = 0
    api_success_count: int = 0
    last_submit_event_at: datetime | None = None


def record_submit_event(
    db: Session,
    *,
    attempt: Attempt,
    source: str,
    stage: str,
    outcome: str,
    answered: int | None = None,
    unanswered: int | None = None,
    total: int | None = None,
    detail: str | None = None,
    commit: bool = True,
) -> AttemptSubmitEvent:
    event = AttemptSubmitEvent(
        attempt_id=attempt.id,
        user_id=attempt.user_id,
        source=source,
        stage=stage,
        outcome=outcome,
        answered=answered,
        unanswered=unanswered,
        total=total,
        detail=(detail[:255] if detail else None),
    )
    db.add(event)
    if commit:
        db.commit()
        db.refresh(event)
    else:
        db.flush()
    return event


def record_server_submit_outcome(
    db: Session,
    *,
    attempt: Attempt,
    outcome: str,
    answered: int | None = None,
    unanswered: int | None = None,
    total: int | None = None,
    detail: str | None = None,
    commit: bool = True,
) -> AttemptSubmitEvent:
    return record_submit_event(
        db,
        attempt=attempt,
        source=SUBMIT_EVENT_SOURCE_SERVER,
        stage=SUBMIT_EVENT_STAGE_API,
        outcome=outcome,
        answered=answered,
        unanswered=unanswered,
        total=total,
        detail=detail,
        commit=commit,
    )


def list_submit_events(
    db: Session,
    attempt_id: int,
    *,
    limit: int = 50,
) -> list[AttemptSubmitEvent]:
    return list(
        db.scalars(
            select(AttemptSubmitEvent)
            .where(AttemptSubmitEvent.attempt_id == attempt_id)
            .order_by(AttemptSubmitEvent.created_at.desc(), AttemptSubmitEvent.id.desc())
            .limit(limit)
        ).all()
    )


def aggregate_submit_events(
    events: list[AttemptSubmitEvent],
) -> SubmitEventAggregate:
    submit_click_count = 0
    blocked_unanswered_count = 0
    modal_opened_count = 0
    confirm_clicked_count = 0
    api_success_count = 0
    last_at: datetime | None = None

    for event in events:
        if last_at is None or event.created_at > last_at:
            last_at = event.created_at
        if (
            event.source == SUBMIT_EVENT_SOURCE_CLIENT
            and event.stage == SUBMIT_EVENT_STAGE_REVIEW
        ):
            submit_click_count += 1
        if event.outcome == SUBMIT_OUTCOME_BLOCKED_UNANSWERED:
            blocked_unanswered_count += 1
        if event.outcome == SUBMIT_OUTCOME_MODAL_OPENED:
            modal_opened_count += 1
        if event.outcome == SUBMIT_OUTCOME_CONFIRM_CLICKED:
            confirm_clicked_count += 1
        if event.outcome == SUBMIT_OUTCOME_API_SUCCESS:
            api_success_count += 1

    return SubmitEventAggregate(
        submit_click_count=submit_click_count,
        blocked_unanswered_count=blocked_unanswered_count,
        modal_opened_count=modal_opened_count,
        confirm_clicked_count=confirm_clicked_count,
        api_success_count=api_success_count,
        last_submit_event_at=last_at,
    )


def aggregate_submit_events_for_attempts(
    db: Session,
    attempt_ids: list[int],
) -> dict[int, SubmitEventAggregate]:
    if not attempt_ids:
        return {}
    rows = db.scalars(
        select(AttemptSubmitEvent).where(
            AttemptSubmitEvent.attempt_id.in_(attempt_ids)
        )
    ).all()
    by_attempt: dict[int, list[AttemptSubmitEvent]] = {aid: [] for aid in attempt_ids}
    for row in rows:
        by_attempt.setdefault(row.attempt_id, []).append(row)
    return {
        attempt_id: aggregate_submit_events(events)
        for attempt_id, events in by_attempt.items()
    }


__all__ = [
    "SubmitEventAggregate",
    "aggregate_submit_events",
    "aggregate_submit_events_for_attempts",
    "list_submit_events",
    "record_server_submit_outcome",
    "record_submit_event",
]
