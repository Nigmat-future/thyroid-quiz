"""Submit attempt telemetry events."""

from __future__ import annotations

import io
import json

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.db import SessionLocal
from app.models import (
    ROLE_AUTHOR,
    ROLE_DOCTOR,
    ROLE_ADMIN,
    AttemptSubmitEvent,
    User,
)
from tests.conftest import register_user


def _png(seed: int) -> bytes:
    img = Image.new(
        "RGB",
        (32, 32),
        color=(seed % 255, (seed * 7) % 255, (seed * 13) % 255),
    )
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_user(client: TestClient, username: str, role: str = ROLE_DOCTOR) -> int:
    response = register_user(client, username, display_name=username)
    assert response.status_code == 201
    if role == ROLE_DOCTOR:
        return int(response.json()["id"])

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        assert user is not None
        user.role = role
        db.commit()
        return user.id


def _login(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/login", json={"username": username, "password": "secret123"}
    )
    assert response.status_code == 200, response.text


def _seed_task(client: TestClient, code: str = "thy", n_q: int = 3) -> None:
    response = client.post(
        "/api/tasks",
        json={
            "code": code,
            "name": f"任务 {code}",
            "answer_options": ["良性", "恶性"],
            "is_published": True,
        },
    )
    assert response.status_code == 201, response.text
    files = [("files", (f"q{i}.png", _png(100 + i), "image/png")) for i in range(n_q)]
    response = client.post(
        f"/api/tasks/{code}/questions/upload",
        data={"ground_truths": json.dumps(["良性"] * n_q)},
        files=files,
    )
    assert response.status_code == 201, response.text


def test_client_blocked_submit_event_aggregates_on_admin(client: TestClient) -> None:
    author = TestClient(client.app)
    _make_user(author, "auth1", ROLE_AUTHOR)
    _login(author, "auth1")
    _seed_task(author, code="t_block", n_q=3)

    doctor = TestClient(client.app)
    _make_user(doctor, "doc1", ROLE_DOCTOR)
    _login(doctor, "doc1")
    attempt = doctor.post("/api/attempts", json={"task_code": "t_block"}).json()

    response = doctor.post(
        f"/api/attempts/{attempt['id']}/submit-events",
        json={
            "stage": "review",
            "outcome": "blocked_unanswered",
            "answered": 1,
            "unanswered": 2,
            "total": 3,
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["ok"] is True

    with SessionLocal() as db:
        events = db.scalars(
            select(AttemptSubmitEvent).where(
                AttemptSubmitEvent.attempt_id == attempt["id"]
            )
        ).all()
        assert len(events) == 1
        assert events[0].outcome == "blocked_unanswered"
        assert events[0].source == "client"

    admin = TestClient(client.app)
    _make_user(admin, "root", ROLE_ADMIN)
    _login(admin, "root")
    detail = admin.get(f"/api/admin/attempts/{attempt['id']}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["submit_stats"]["submit_click_count"] == 1
    assert body["submit_stats"]["blocked_unanswered_count"] == 1
    assert len(body["submit_events"]) == 1

    listing = admin.get("/api/admin/attempts?task_code=t_block")
    assert listing.status_code == 200
    row = next(item for item in listing.json() if item["id"] == attempt["id"])
    assert row["submit_click_count"] == 1
    assert row["blocked_unanswered_count"] == 1


def test_submit_success_writes_api_success_event(client: TestClient) -> None:
    author = TestClient(client.app)
    _make_user(author, "auth1", ROLE_AUTHOR)
    _login(author, "auth1")
    _seed_task(author, code="t_ok", n_q=2)

    doctor = TestClient(client.app)
    _make_user(doctor, "doc1", ROLE_DOCTOR)
    _login(doctor, "doc1")
    attempt = doctor.post("/api/attempts", json={"task_code": "t_ok"}).json()
    for question in attempt["questions"]:
        doctor.put(
            f"/api/attempts/{attempt['id']}/answers/{question['id']}",
            json={"answer_text": "良性"},
        )

    doctor.post(
        f"/api/attempts/{attempt['id']}/submit-events",
        json={
            "stage": "review",
            "outcome": "modal_opened",
            "answered": 2,
            "unanswered": 0,
            "total": 2,
        },
    )
    doctor.post(
        f"/api/attempts/{attempt['id']}/submit-events",
        json={
            "stage": "confirm",
            "outcome": "confirm_clicked",
            "answered": 2,
            "unanswered": 0,
            "total": 2,
        },
    )
    response = doctor.post(f"/api/attempts/{attempt['id']}/submit")
    assert response.status_code == 200, response.text

    admin = TestClient(client.app)
    _make_user(admin, "root", ROLE_ADMIN)
    _login(admin, "root")
    detail = admin.get(f"/api/admin/attempts/{attempt['id']}").json()
    assert detail["submit_stats"]["submit_click_count"] == 1
    assert detail["submit_stats"]["modal_opened_count"] == 1
    assert detail["submit_stats"]["confirm_clicked_count"] == 1
    assert detail["submit_stats"]["api_success_count"] == 1
    outcomes = [event["outcome"] for event in detail["submit_events"]]
    assert "api_success" in outcomes


def test_submit_incomplete_still_409_and_logs_api_incomplete(client: TestClient) -> None:
    author = TestClient(client.app)
    _make_user(author, "auth1", ROLE_AUTHOR)
    _login(author, "auth1")
    _seed_task(author, code="t_inc", n_q=3)

    doctor = TestClient(client.app)
    _make_user(doctor, "doc1", ROLE_DOCTOR)
    _login(doctor, "doc1")
    attempt = doctor.post("/api/attempts", json={"task_code": "t_inc"}).json()
    doctor.put(
        f"/api/attempts/{attempt['id']}/answers/{attempt['questions'][0]['id']}",
        json={"answer_text": "良性"},
    )

    response = doctor.post(f"/api/attempts/{attempt['id']}/submit")
    assert response.status_code == 409
    assert "未作答" in response.json()["detail"]

    with SessionLocal() as db:
        events = db.scalars(
            select(AttemptSubmitEvent).where(
                AttemptSubmitEvent.attempt_id == attempt["id"]
            )
        ).all()
        assert len(events) == 1
        assert events[0].outcome == "api_incomplete"
        assert events[0].source == "server"
        assert events[0].unanswered == 2
