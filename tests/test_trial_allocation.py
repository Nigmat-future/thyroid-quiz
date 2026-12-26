"""Teaching enrolment invariants, exercised against the actual API and temporary SQLite."""

from __future__ import annotations

import csv
import io
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.config import Settings, settings
from app.db import SessionLocal
from app.models import ALL_TRIAL_ARMS, ROLE_ADMIN, TrialAllocation, User, UserBaseline
from app.schemas_teach import BaselineSubmitInput
from app.services.trial_allocation import allocate_at_baseline, stratum_key
from tests.test_attempts import _make_user
from tests.test_teach import _arm_of, _doctor, _sample_baseline_payload, _seed_rct_task

BASELINE = "/api/teach/baseline"


@pytest.fixture(autouse=True)
def _teaching(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "site_profile", "teaching")


def test_no_allocation_or_access_before_valid_consent_and_fna(client: TestClient) -> None:
    _seed_rct_task(client)
    doc = _doctor(client, "before")
    task = doc.get("/api/teach/tasks").json()[0]
    assert task["baseline_required"] and not task["enrollment_full"]
    assert not any(b["unlocked"] or b["ai_count"] for b in task["batches"])
    old = _sample_baseline_payload()
    old["thyroid_slides_viewed"] = old.pop("thyroid_fna_slides_viewed")
    assert doc.post(BASELINE, json=old).status_code == 422
    refused = _sample_baseline_payload(
        consent={"voluntary": True, "randomization": False, "independent": True}
    )
    assert doc.post(BASELINE, json=refused).status_code == 422
    for endpoint in ("/api/attempts", "/api/teach/attempts"):
        assert doc.post(endpoint, json={"task_code": "rct10"}).status_code == 403
    assert _arm_of("before") is None
    assert not doc.get(BASELINE).json()["completed"]


def test_first_baseline_is_frozen_and_export_hides_the_sequence(client: TestClient) -> None:
    _seed_rct_task(client)
    doc = _doctor(client, "first")
    original = _sample_baseline_payload()
    first = doc.post(BASELINE, json=original)
    assert first.status_code == 201, first.text
    arm = _arm_of("first")
    assert arm in ALL_TRIAL_ARMS
    assert doc.post(BASELINE, json=original).json() == first.json()
    changed = _sample_baseline_payload(thyroid_fna_slides_viewed="0 张")
    assert doc.post(BASELINE, json=changed).status_code == 409
    assert doc.get(BASELINE).json() == first.json()
    assert _arm_of("first") == arm
    assert doc.post("/api/attempts", json={"task_code": "rct10"}).status_code == 403
    assert doc.post("/api/teach/attempts", json={"task_code": "rct10"}).status_code == 201
    _make_user(client, "audit_admin", ROLE_ADMIN)
    response = client.get(BASELINE + "/export.csv")
    (row,) = csv.DictReader(io.StringIO(response.text.lstrip("\ufeff")))
    assert row["allocation_method"] == "stratified_block_v1"
    assert row["trial_stratum"] == "pathology_course=completed|thyroid_fna_slides=some"
    assert row["allocated_arm"] == row["trial_arm"] == arm
    assert row["allocated_at"] and row["thyroid_fna_slides_viewed"] == "1–9 张"
    assert not row["thyroid_slides_viewed"]
    assert not {"block_size", "position", "block_no"} & row.keys()
    assert doc.get(BASELINE + "/export.csv").status_code == 403


def test_simultaneous_submissions_for_same_student_only_take_one_slot(client: TestClient) -> None:
    doc = _doctor(client, "double")
    other = TestClient(client.app)
    other.cookies.update(doc.cookies)
    barrier = Barrier(2, timeout=10)

    def submit(session: TestClient) -> int:
        barrier.wait()
        return session.post(BASELINE, json=_sample_baseline_payload()).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(submit, (doc, other))) == [201, 201]
    with SessionLocal() as db:
        assert db.scalar(select(func.count(UserBaseline.id))) == 1
        n = db.scalar(select(func.count(TrialAllocation.user_id)))
        assert n == 1


def test_legacy_learners_count_when_two_strata_race_for_one_place(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "trial_arm_capacity", 1)
    with SessionLocal.begin() as db:
        for i, arm in enumerate(ALL_TRIAL_ARMS[:-1]):
            db.add(User(username=f"old_{i}", password_hash="unused", trial_arm=arm, is_active=0))
    docs = [_doctor(client, f"race_{i}") for i in range(2)]
    barrier = Barrier(2, timeout=10)

    def compete(i: int) -> int:
        payload = _sample_baseline_payload(thyroid_fna_slides_viewed=("0 张", "≥10 张")[i])
        barrier.wait()
        return docs[i].post(BASELINE, json=payload).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(compete, range(2))) == [201, 409]
    with SessionLocal() as db:
        assert db.scalar(select(func.count(UserBaseline.id))) == 1
        arms = db.scalars(select(User.trial_arm).where(User.trial_arm.is_not(None)))
        assert Counter(arms) == Counter(ALL_TRIAL_ARMS)


def test_failed_write_rolls_back_baseline_group_and_block(client: TestClient) -> None:
    doc = _doctor(client, "rollback")
    with SessionLocal.begin() as db:
        db.execute(
            text(
                "CREATE TRIGGER fail_slot BEFORE INSERT ON trial_allocations "
                "BEGIN SELECT RAISE(ABORT, 'simulated failure'); END"
            )
        )
    try:
        with pytest.raises(IntegrityError, match="simulated failure"):
            doc.post(BASELINE, json=_sample_baseline_payload())
    finally:
        with SessionLocal.begin() as db:
            db.execute(text("DROP TRIGGER fail_slot"))
    assert _arm_of("rollback") is None
    assert not doc.get(BASELINE).json()["completed"]
    assert doc.post(BASELINE, json=_sample_baseline_payload()).status_code == 201


@pytest.mark.parametrize("course", ["已修完", "在修", "未修读"])
@pytest.mark.parametrize("slides", ["0 张", "1–9 张", "≥10 张"])
def test_only_two_questions_define_four_strata(course: str, slides: str) -> None:
    payload = BaselineSubmitInput.model_validate(
        _sample_baseline_payload(pathology_status=course, thyroid_fna_slides_viewed=slides)
    )
    a = "completed" if course == "已修完" else "not_completed"
    b = "none" if slides == "0 张" else "some"
    assert stratum_key(payload) == f"pathology_course={a}|thyroid_fna_slides={b}"
    other = payload.model_copy(update={"school": "另一所学校", "grade": "大五", "major": "药学"})
    assert stratum_key(other) == stratum_key(payload)


@pytest.mark.parametrize("sizes", [(), (12,), (12, 12), (12, 7), (0, 12), (8, -4)])
def test_no_missing_fixed_or_unequal_blocks(sizes: tuple[int, ...]) -> None:
    with pytest.raises(ValidationError):
        Settings(site_profile="teaching", trial_block_sizes=sizes)


def test_blocks_stay_balanced_and_resume_independently_across_sessions() -> None:
    from datetime import datetime
    from itertools import product

    baselines = [
        BaselineSubmitInput.model_validate(
            _sample_baseline_payload(pathology_status=course, thyroid_fna_slides_viewed=slides)
        )
        for course, slides in product(("已修完", "在修"), ("0 张", "≥10 张"))
    ]
    for i in range(60):
        with SessionLocal.begin() as db:
            learner = User(username=f"block_{i}", password_hash="unused")
            db.add(learner)
            db.flush()
            assert allocate_at_baseline(db, learner, baselines[i % 4], datetime.utcnow())
    with SessionLocal() as db:
        for baseline in baselines:
            rows = db.scalars(
                select(TrialAllocation)
                .where(TrialAllocation.stratum_key == stratum_key(baseline))
                .order_by(TrialAllocation.block_no, TrialAllocation.position)
            ).all()
            assert [s.status for s in rows[:15]] == ["assigned"] * 15
            assert all(s.status == "open" and s.user_id is None for s in rows[15:])
            assert rows[-1].block_no >= 1
            for n in range(rows[-1].block_no + 1):
                block = [s for s in rows if s.block_no == n]
                assert len(block) in settings.trial_block_sizes
                assert all(s.block_size == len(block) for s in block)
                assert Counter(s.arm for s in block) == {
                    arm: len(block) // len(ALL_TRIAL_ARMS) for arm in ALL_TRIAL_ARMS
                }


def test_full_arms_leave_audit_trail_and_staff_take_no_slots(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "trial_arm_capacity", 1)
    _make_user(client, "staff", ROLE_ADMIN)
    assert client.post(BASELINE, json=_sample_baseline_payload()).status_code == 201
    with SessionLocal.begin() as db:
        assert db.scalar(select(func.count(TrialAllocation.id))) == 0
        db.add(User(username="legacy", password_hash="unused", trial_arm=ALL_TRIAL_ARMS[0]))
        for i, arm in enumerate(ALL_TRIAL_ARMS):
            db.add(
                TrialAllocation(
                    stratum_key="pathology_course=completed|thyroid_fna_slides=some",
                    block_no=0,
                    block_size=len(ALL_TRIAL_ARMS),
                    position=i,
                    arm=arm,
                )
            )
    doc = _doctor(client, "new_user")
    assert doc.post(BASELINE, json=_sample_baseline_payload()).status_code == 201
    with SessionLocal() as db:
        slots = list(db.scalars(select(TrialAllocation).order_by(TrialAllocation.position)))
        assert [s.status for s in slots] == ["skipped_full", "assigned", "open", "open"]
        assert slots[0].user_id is None
        assert slots[1].arm == _arm_of("new_user")
