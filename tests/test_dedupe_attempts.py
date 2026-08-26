"""Tests for duplicate submitted attempt cleanup."""

from __future__ import annotations

import io
from datetime import datetime

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.db import SessionLocal
from app.models import ROLE_ADMIN, ROLE_AUTHOR, ROLE_DOCTOR, STATUS_SUBMITTED, Answer, Attempt, User
from tests.conftest import register_user


def _png(seed: int) -> bytes:
    image = Image.new(
        "RGB",
        (16, 16),
        color=(seed % 255, (seed * 5) % 255, (seed * 11) % 255),
    )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _make_user(client: TestClient, username: str, role: str) -> int:
    response = register_user(client, username, display_name=username)
    assert response.status_code == 201
    if role in (ROLE_AUTHOR, ROLE_ADMIN):
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.username == username))
            assert user is not None
            user.role = role
            db.commit()
            return user.id
    return int(response.json()["id"])


def _login(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": "secret123"},
    )
    assert response.status_code == 200, response.text


def test_dedupe_keeps_latest_submitted_attempt(client: TestClient) -> None:
    author = TestClient(client.app)
    _make_user(author, "dedupe_author", ROLE_AUTHOR)
    _login(author, "dedupe_author")

    task_response = author.post(
        "/api/tasks",
        json={
            "code": "dedupe_task",
            "name": "Dedupe Task",
            "description": "",
            "answer_options": ["A", "B"],
            "randomize_options": False,
            "is_published": True,
        },
    )
    assert task_response.status_code == 201, task_response.text

    upload_response = author.post(
        "/api/tasks/dedupe_task/questions/upload",
        data={"ground_truths": '["A","B"]', "batch_index_start": "0", "batch_size": "0"},
        files=[
            ("files", ("a.png", _png(1), "image/png")),
            ("files", ("b.png", _png(2), "image/png")),
        ],
    )
    assert upload_response.status_code == 201, upload_response.text
    questions = upload_response.json()

    doctor = TestClient(client.app)
    doctor_id = _make_user(doctor, "dup_doc", ROLE_DOCTOR)
    _login(doctor, "dup_doc")

    first = doctor.post(
        "/api/attempts",
        json={"task_code": "dedupe_task", "batch_index": 0},
    ).json()
    for question in questions:
        response = doctor.put(
            f"/api/attempts/{first['id']}/answers/{question['id']}",
            json={"answer_text": question["ground_truth"]},
        )
        assert response.status_code == 200, response.text
    assert doctor.post(f"/api/attempts/{first['id']}/submit").status_code == 200

    retry = doctor.post(
        "/api/attempts",
        json={"task_code": "dedupe_task", "batch_index": 0},
    )
    assert retry.status_code == 409, retry.text

    with SessionLocal() as db:
        kept = db.get(Attempt, first["id"])
        assert kept is not None
        duplicate = Attempt(
            user_id=kept.user_id,
            task_id=kept.task_id,
            batch_index=kept.batch_index,
            status=STATUS_SUBMITTED,
            score=kept.score,
            total=kept.total,
            correct=kept.correct,
            started_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            submitted_at=datetime.utcnow(),
        )
        db.add(duplicate)
        db.flush()
        for question in questions:
            db.add(
                Answer(
                    attempt_id=duplicate.id,
                    question_id=question["id"],
                    answer_text="B",
                )
            )
        db.commit()
        duplicate_id = duplicate.id

    admin = TestClient(client.app)
    _make_user(admin, "dedupe_admin", ROLE_ADMIN)
    _login(admin, "dedupe_admin")

    dry_run = admin.post(
        "/api/admin/attempts/dedupe-duplicates",
        json={"usernames": ["dup_doc"], "task_code": "dedupe_task", "dry_run": True},
    )
    assert dry_run.status_code == 200, dry_run.text
    payload = dry_run.json()
    assert payload["duplicate_slots"] == 1
    assert payload["removed_attempts"] == 1
    assert payload["actions"][0]["kept_attempt_id"] == duplicate_id
    assert first["id"] in payload["actions"][0]["removed_attempt_ids"]

    apply = admin.post(
        "/api/admin/attempts/dedupe-duplicates",
        json={"usernames": ["dup_doc"], "task_code": "dedupe_task", "dry_run": False},
    )
    assert apply.status_code == 200, apply.text
    assert apply.json()["removed_attempts"] == 1

    rows = admin.get(f"/api/admin/attempts?task_code=dedupe_task&user_id={doctor_id}").json()
    assert len(rows) == 1
    assert rows[0]["id"] == duplicate_id
