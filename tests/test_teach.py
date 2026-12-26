"""AI 教学评估站：四组随机对照、训练/测试批次、首答锁定、AI 建议受控放行、导入与导出。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.config import settings
from app.db import SessionLocal
from app.models import ROLE_ADMIN, ROLE_AUTHOR, Question, User
from tests.test_attempts import _login, _make_user, _seed_task

OPTS = ["良性", "恶性"]


@pytest.fixture
def teaching(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "site_profile", "teaching")


def _set_arm(username: str, arm: str | None) -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        user.trial_arm = arm
        db.commit()


def _arm_of(username: str) -> str | None:
    with SessionLocal() as db:
        return db.scalar(select(User.trial_arm).where(User.username == username))


def _setup(
    client: TestClient, *, with_ai: bool = True, arm: str = "g4_ai500"
) -> tuple[TestClient, list[dict]]:
    """author 建任务（3 题，第 1 批 = 训练批次）并可选导入 AI 建议；doc1 固定分到 arm 组。"""
    author = TestClient(client.app)
    _make_user(author, "auth1", ROLE_AUTHOR)
    _login(author, "auth1")
    questions = _seed_task(author, code="t1", n_q=3, opts=OPTS)
    if with_ai:
        r = author.put(
            "/api/teach/tasks/t1/ai-suggestions",
            json={
                "model_name": "demo-llm",
                "prompt_version": "v1",
                "items": [
                    {
                        "question_id": q["id"],
                        "suggested_label": "恶性",
                        "confidence_level": "medium",
                        "features": ["核沟", "核内假包涵体"],
                        "rationale": "见乳头状核特征。",
                    }
                    for q in questions
                ],
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["created"] == 3
    _make_user(client, "doc1")
    _set_arm("doc1", arm)
    _login(client, "doc1")
    baseline = _sample_baseline_payload(name="示例学员")
    assert client.post("/api/teach/baseline", json=baseline).status_code == 201
    return author, questions


def _start(client: TestClient, code: str = "t1", batch_index: int = 0) -> dict:
    # 作答模式由服务端按分组与批次决定，前端传什么都不影响
    r = client.post(
        "/api/teach/attempts",
        json={"task_code": code, "batch_index": batch_index, "mode": "ai_assist"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_teach_api_is_absent_on_research_site(client: TestClient) -> None:
    _make_user(client, "doc1")
    _login(client, "doc1")
    assert client.get("/api/teach/tasks").status_code == 404
    r = client.post("/api/teach/attempts", json={"task_code": "t1", "mode": "ai_assist"})
    assert r.status_code == 404


def test_home_page_follows_site_profile(client: TestClient, teaching: None) -> None:
    assert "teach_home.js" in client.get("/").text


def test_independent_mode_never_serves_ai(client: TestClient, teaching: None) -> None:
    _, questions = _setup(client, arm="g1_ai0")
    attempt = _start(client)
    assert attempt["mode"] == "independent"
    assert not any(q["ai_available"] for q in attempt["questions"])
    r = client.post(f"/api/teach/attempts/{attempt['id']}/questions/{questions[0]['id']}/ai")
    assert r.status_code == 403


def test_ai_review_requires_first_answer_and_snapshots_it(
    client: TestClient, teaching: None
) -> None:
    _, questions = _setup(client)
    attempt = _start(client)
    assert attempt["mode"] == "ai_review"
    qid = questions[0]["id"]
    url = f"/api/teach/attempts/{attempt['id']}/questions/{qid}/ai"

    assert client.post(url).status_code == 409  # 还没独立作答

    client.put(f"/api/attempts/{attempt['id']}/answers/{qid}", json={"answer_text": "良性"})
    r = client.post(url)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["suggested_label"] == "恶性"
    assert body["pre_ai_answer_text"] == "良性"
    assert body["probabilities"] is None
    assert "ground_truth" not in body

    # 看过 AI 后首答锁定：普通保存改不了判读，但备注、理由照常保存
    r = client.put(
        f"/api/attempts/{attempt['id']}/answers/{qid}",
        json={"answer_text": "恶性", "ai_disagree_reason": "涂片细胞量不足"},
    )
    assert r.status_code == 200
    assert r.json()["answer_text"] == "良性"
    assert r.json()["ai_disagree_reason"] == "涂片细胞量不足"
    assert r.json()["ai_final_confirmed"] is False

    # 不带理由字段的保存（旧前端）不会清掉已写的理由
    r = client.put(f"/api/attempts/{attempt['id']}/answers/{qid}", json={"answer_text": "良性"})
    assert r.json()["ai_disagree_reason"] == "涂片细胞量不足"
    assert client.post(url).json()["pre_ai_answer_text"] == "良性"


def test_ai_reveal_carries_first_answer_in_one_request(
    client: TestClient, teaching: None
) -> None:
    """锁定首答、查看 AI 一次请求完成：首答随请求体提交，不必先等自动保存。"""
    _, questions = _setup(client)
    attempt = _start(client)
    q0, q1 = questions[0]["id"], questions[1]["id"]
    url0 = f"/api/teach/attempts/{attempt['id']}/questions/{q0}/ai"

    # 不在选项里的首答：400，且不解锁
    assert client.post(url0, json={"answer_text": "不确定X"}).status_code == 400
    assert client.post(url0).status_code == 409

    # 自动保存还没到（库里没有这题）也能一次解锁，首答即请求体里的答案
    r = client.post(url0, json={"answer_text": "良性"})
    assert r.status_code == 200, r.text
    assert r.json()["pre_ai_answer_text"] == "良性"
    assert r.json()["suggested_label"] == "恶性"

    # 已解锁后再带别的答案：忽略，首答快照不变
    r = client.post(url0, json={"answer_text": "恶性"})
    assert r.status_code == 200
    assert r.json()["pre_ai_answer_text"] == "良性"
    # 迟到的自动保存（带着同一首答和计时）照常落库，不改判读
    r = client.put(
        f"/api/attempts/{attempt['id']}/answers/{q0}",
        json={"answer_text": "良性", "time_spent_seconds": 12, "pre_ai_time_seconds": 12},
    )
    assert r.status_code == 200
    assert r.json()["answer_text"] == "良性"
    assert r.json()["pre_ai_time_seconds"] == 12
    assert r.json()["ai_revealed"] is True

    # 自动保存的旧首答与点击时的首答不同：以点击解锁时请求体里的为准
    client.put(f"/api/attempts/{attempt['id']}/answers/{q1}", json={"answer_text": "恶性"})
    url1 = f"/api/teach/attempts/{attempt['id']}/questions/{q1}/ai"
    r = client.post(url1, json={"answer_text": "良性"})
    assert r.status_code == 200
    assert r.json()["pre_ai_answer_text"] == "良性"


def test_ai_review_second_answer_supports_revisions_until_submit(
    client: TestClient, teaching: None
) -> None:
    _, questions = _setup(client)
    attempt = _start(client)
    base = f"/api/teach/attempts/{attempt['id']}/questions"
    for q in questions:
        client.put(f"/api/attempts/{attempt['id']}/answers/{q['id']}", json={"answer_text": "良性"})
    qid = questions[0]["id"]

    # 没看 AI 不能确认；选项外的答案不接受
    assert client.post(f"{base}/{qid}/final", json={"answer_text": "良性"}).status_code == 409
    client.post(f"{base}/{qid}/ai")
    assert client.post(f"{base}/{qid}/final", json={"answer_text": "未知"}).status_code == 400

    # 第 1 次确认终答：改为恶性
    r = client.post(f"{base}/{qid}/final", json={"answer_text": "恶性"})
    assert r.status_code == 200, r.text
    assert r.json()["answer_text"] == "恶性"
    assert r.json()["pre_ai_answer_text"] == "良性"
    assert r.json()["ai_final_confirmed"] is True
    assert r.json()["final_confirm_count"] == 1

    # 重复确认同一答案保持幂等，不产生冗余记录
    r_dup = client.post(f"{base}/{qid}/final", json={"answer_text": "恶性"})
    assert r_dup.status_code == 200
    assert r_dup.json()["final_confirm_count"] == 1

    # 交卷前返回修改第二次作答并重新确认：记录第 2 次锁定，首答永不变
    r2 = client.post(f"{base}/{qid}/final", json={"answer_text": "良性"})
    assert r2.status_code == 200, r2.text
    assert r2.json()["answer_text"] == "良性"
    assert r2.json()["pre_ai_answer_text"] == "良性"
    assert r2.json()["final_confirm_count"] == 2

    # 再改回恶性并锁定：记录第 3 次锁定
    r3 = client.post(f"{base}/{qid}/final", json={"answer_text": "恶性"})
    assert r3.status_code == 200, r3.text
    assert r3.json()["answer_text"] == "恶性"
    assert r3.json()["pre_ai_answer_text"] == "良性"
    assert r3.json()["final_confirm_count"] == 3

    # 其余题没确认最终判读时，服务端拒绝提交
    r = client.post(f"/api/attempts/{attempt['id']}/submit")
    assert r.status_code == 409
    for q in questions[1:]:
        client.post(f"{base}/{q['id']}/ai")
        r = client.post(f"{base}/{q['id']}/final", json={"answer_text": "良性"})  # 维持
        assert r.status_code == 200
    assert client.post(f"/api/attempts/{attempt['id']}/submit").status_code == 200

    # 交卷后不可再修改终答
    assert client.post(f"{base}/{qid}/final", json={"answer_text": "良性"}).status_code == 409

    # 管理员导出包含完整多次锁定轨迹与犹豫度统计
    admin = TestClient(client.app)
    _make_user(admin, "rev_boss", ROLE_ADMIN)
    _login(admin, "rev_boss")

    import csv
    import io
    import json

    export_text = admin.get("/api/teach/export.csv").text.lstrip("\ufeff")
    export_rows = list(csv.DictReader(io.StringIO(export_text)))
    q0_row = next(row for row in export_rows if int(row["question_id"]) == qid)
    assert q0_row["final_confirm_count"] == "3"
    assert q0_row["final_revision_count"] == "2"
    assert q0_row["first_final_answer"] == "恶性"
    history = json.loads(q0_row["final_history_json"])
    assert [h["seq"] for h in history] == [1, 2, 3]
    assert [h["answer"] for h in history] == ["恶性", "良性", "恶性"]

    rev_text = admin.get("/api/teach/final-revisions.csv").text.lstrip("\ufeff")
    rev_rows = [
        row for row in csv.DictReader(io.StringIO(rev_text)) if int(row["question_id"]) == qid
    ]
    assert [r["revision_no"] for r in rev_rows] == ["1", "2", "3"]
    assert [r["previous_answer"] for r in rev_rows] == ["良性", "恶性", "良性"]
    assert [r["answer_text"] for r in rev_rows] == ["恶性", "良性", "恶性"]


def test_final_answer_endpoint_is_ai_review_only(client: TestClient, teaching: None) -> None:
    _, questions = _setup(client, arm="g1_ai0")
    attempt = _start(client)
    assert attempt["mode"] == "independent"
    url = f"/api/teach/attempts/{attempt['id']}/questions/{questions[0]['id']}"
    assert client.post(f"{url}/final", json={"answer_text": "良性"}).status_code == 403


def test_modes_are_separate_attempts_and_need_full_ai_coverage(
    client: TestClient, teaching: None
) -> None:
    # AI 建议没导入完整的训练批次：即使分在第四组也只能独立作答
    _setup(client, with_ai=False)
    first = _start(client)
    assert first["mode"] == "independent"
    assert _start(client)["id"] == first["id"]  # 续答

    tasks = client.get("/api/teach/tasks").json()
    batch = tasks[0]["batches"][0]
    assert batch["ai_ready"] is False
    assert batch["modes"]["independent"]["attempt_id"] == first["id"]
    assert batch["modes"]["ai_review"]["status"] == "not_started"


def test_import_rejects_llm_probabilities_and_locks_viewed_items(
    client: TestClient, teaching: None
) -> None:
    author, questions = _setup(client)
    qid = questions[0]["id"]
    item = {"question_id": qid, "suggested_label": "良性"}

    r = author.put(
        "/api/teach/tasks/t1/ai-suggestions",
        json={"model_name": "m", "items": [{**item, "probabilities": {"良性": 0.7, "恶性": 0.3}}]},
    )
    assert r.status_code == 422  # LLM 不能提供分类概率

    r = author.put(
        "/api/teach/tasks/t1/ai-suggestions",
        json={"model_name": "m", "items": [{**item, "suggested_label": "不存在"}]},
    )
    assert r.status_code == 400

    # source_kind=classifier 允许导入校准后的二分类风险概率（{"恶性", "良性"}）
    r = author.put(
        "/api/teach/tasks/t1/ai-suggestions",
        json={
            "model_name": "m-cal",
            "source_kind": "classifier",
            "items": [
                {
                    **item,
                    "confidence_level": "medium",
                    "probabilities": {"恶性": 0.18, "良性": 0.82},
                }
            ],
        },
    )
    assert r.status_code == 200
    assert r.json()["updated"] == 1

    # 非法概率键名仍被拒绝
    r = author.put(
        "/api/teach/tasks/t1/ai-suggestions",
        json={
            "model_name": "m-cal",
            "source_kind": "classifier",
            "items": [{**item, "probabilities": {"未知类别": 0.5}}],
        },
    )
    assert r.status_code == 400

    attempt = _start(client)
    client.put(f"/api/attempts/{attempt['id']}/answers/{qid}", json={"answer_text": "良性"})
    revealed = client.post(f"/api/teach/attempts/{attempt['id']}/questions/{qid}/ai")
    assert revealed.status_code == 200
    assert revealed.json()["probabilities"] == {"恶性": 0.18, "良性": 0.82}
    assert revealed.json()["confidence_level"] == "medium"
    r = author.put(
        "/api/teach/tasks/t1/ai-suggestions",
        json={
            "model_name": "m2",
            "items": [item, {"question_id": 999999, "suggested_label": "良性"}],
        },
    )
    assert r.status_code == 200
    assert r.json() == {"created": 0, "updated": 0, "locked": [qid], "not_found": ["999999"]}

    assert client.put("/api/teach/tasks/t1/ai-suggestions", json={}).status_code == 403


def test_export_has_pre_and_post_ai_columns(client: TestClient, teaching: None) -> None:
    # _seed_task 的标准答案依次为 良性 / 恶性 / 良性；AI 一律建议“恶性”
    _, questions = _setup(client)
    attempt = _start(client)
    base = f"/api/teach/attempts/{attempt['id']}/questions"
    # 第 1 题真值良性：首答对，跟了 AI 改错 → 带错
    # 第 2 题真值恶性：首答错，跟了 AI 改对 → 带对
    # 第 3 题真值良性：首答对，没跟 AI → 维持正确
    finals = ["恶性", "恶性", "良性"]
    for q, final in zip(questions, finals, strict=True):
        client.put(f"/api/attempts/{attempt['id']}/answers/{q['id']}", json={"answer_text": "良性"})
        client.post(f"{base}/{q['id']}/ai")
        client.post(f"{base}/{q['id']}/final", json={"answer_text": final})

    assert client.get("/api/teach/export.csv").status_code == 403
    admin = TestClient(client.app)
    _make_user(admin, "boss", ROLE_ADMIN)
    _login(admin, "boss")
    import csv
    import io

    csv_text = admin.get("/api/teach/export.csv").text.lstrip("\ufeff")
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    row = rows[0]
    assert row["mode"] == "ai_review"
    assert row["phase"] == "training"
    assert row["first_locked_at"]
    order = [q["id"] for q in attempt["questions"]]
    assert row["display_position"] == str(order.index(int(row["question_id"])) + 1)
    assert row["pre_ai_answer"] == "良性"
    assert row["final_answer"] == "恶性"
    assert row["ai_label"] == "恶性"
    assert row["changed_after_ai"] == "1"
    assert row["final_agrees_with_ai"] == "1"
    assert row["ai_final_at"]
    assert (row["pre_ai_correct"], row["final_correct"], row["ai_correct"]) == ("1", "0", "0")
    assert [r["ai_effect"] for r in rows] == ["right_to_wrong", "wrong_to_right", "stayed_right"]
    assert [r["final_agrees_with_ai"] for r in rows] == ["1", "1", "0"]


def test_answer_write_is_redone_after_concurrent_insert() -> None:
    """自动保存与“查看 AI”同时给同一题建行时，输的一方回滚后重做，而不是报 500。"""
    from sqlalchemy.exc import IntegrityError

    from app.services.answers import _write_with_retry

    calls: list[str] = []

    class FakeSession:
        def rollback(self) -> None:
            calls.append("rollback")

    def write() -> str:
        calls.append("write")
        if calls.count("write") == 1:
            raise IntegrityError("insert", {}, Exception("unique"))
        return "saved"

    assert _write_with_retry(FakeSession(), write) == "saved"
    assert calls == ["write", "rollback", "write"]


def test_teach_result_exposes_three_stage_journey_without_ground_truth(
    client: TestClient, teaching: None
) -> None:
    _, questions = _setup(client)
    attempt = _start(client)
    base = f"/api/teach/attempts/{attempt['id']}/questions"
    for idx, q in enumerate(questions):
        client.put(
            f"/api/attempts/{attempt['id']}/answers/{q['id']}",
            json={"answer_text": "良性", "ai_disagree_reason": "核沟不明显" if idx == 2 else ""},
        )
        client.post(f"{base}/{q['id']}/ai")
        client.post(
            f"{base}/{q['id']}/final",
            json={"answer_text": "恶性" if idx == 0 else "良性"},
        )

    sub = client.post(f"/api/attempts/{attempt['id']}/submit")
    assert sub.status_code == 200, sub.text
    res = client.get(f"/api/attempts/{attempt['id']}/result").json()
    assert res["mode"] == "ai_review"
    assert "score" not in res
    assert "correct" not in res
    row0 = next(row for row in res["rows"] if row["question_id"] == questions[0]["id"])
    assert row0["pre_ai_answer_text"] == "良性"
    assert row0["ai_suggested_label"] == "恶性"
    assert row0["answer_text"] == "恶性"
    assert row0["ai_final_confirmed"] is True
    assert "ground_truth" not in row0
    assert "is_correct" not in row0


def test_teach_tasks_completed_count_and_ai_storage_endpoints(
    client: TestClient, teaching: None
) -> None:
    author, questions = _setup(client)
    attempt = _start(client)
    q0 = questions[0]["id"]
    # 仅完成首答但未确认终答：answered=1，但 completed 仍为 0
    client.put(f"/api/attempts/{attempt['id']}/answers/{q0}", json={"answer_text": "良性"})
    client.post(f"/api/teach/attempts/{attempt['id']}/questions/{q0}/ai")

    tasks = client.get("/api/teach/tasks").json()
    mode_state = tasks[0]["batches"][0]["modes"]["ai_review"]
    assert mode_state["answered"] == 1
    assert mode_state["completed"] == 0

    client.post(
        f"/api/teach/attempts/{attempt['id']}/questions/{q0}/final",
        json={"answer_text": "恶性"},
    )
    tasks_after = client.get("/api/teach/tasks").json()
    assert tasks_after[0]["batches"][0]["modes"]["ai_review"]["completed"] == 1

    # author 可查看已存储 AI 建议及锁定标记，并导出备份 JSON
    items = author.get("/api/teach/tasks/t1/ai-suggestions/items").json()
    assert len(items) == 3
    by_qid = {item["question_id"]: item for item in items}
    assert by_qid[q0]["locked"] is True
    assert by_qid[questions[1]["id"]]["locked"] is False

    exported = author.get("/api/teach/tasks/t1/ai-suggestions/export.json").json()
    assert exported["model_name"] == "demo-llm"
    assert len(exported["items"]) == 3


def test_teach_ui_mobile_and_storage_assets() -> None:
    from pathlib import Path

    web = Path(__file__).parents[1] / "web"
    home_html = (web / "teach_home.html").read_text(encoding="utf-8")
    quiz_html = (web / "teach_quiz.html").read_text(encoding="utf-8")
    author_html = (web / "author_task.html").read_text(encoding="utf-8")
    teach_css = (web / "teach.css").read_text(encoding="utf-8")
    store_js = (web / "js" / "attempt_store.js").read_text(encoding="utf-8")

    assert "viewport-fit=cover" in home_html
    assert "viewport-fit=cover" in quiz_html
    assert "resume-banner" in home_html
    assert "inline-stepper" in quiz_html
    assert "export-backup-btn" in quiz_html
    assert "teach-ai-storage-panel" in author_html
    assert "font-size: 16px" in teach_css
    assert "safe-area-inset-bottom" in teach_css
    assert "loadAiSuggestionCache" in store_js
    assert "downloadAttemptBackup" in store_js


def test_admin_attempts_expose_pre_ai_and_shift_metrics_for_charts(
    client: TestClient, teaching: None
) -> None:
    _, questions = _setup(client)
    attempt = _start(client)
    base = f"/api/teach/attempts/{attempt['id']}/questions"
    # _setup 真值依次为 良性 / 恶性 / 良性；AI 全建议“恶性”
    # 第 1 题首答良性(对)->终答恶性(错): 带错 1
    # 第 2 题首答良性(错)->终答恶性(对): 带对 1
    # 第 3 题首答良性(对)->终答良性(对): 维持
    finals = ["恶性", "恶性", "良性"]
    for q, final in zip(questions, finals, strict=True):
        client.put(
            f"/api/attempts/{attempt['id']}/answers/{q['id']}",
            json={"answer_text": "良性", "time_spent_seconds": 10},
        )
        client.post(f"{base}/{q['id']}/ai")
        client.post(f"{base}/{q['id']}/final", json={"answer_text": final})
    client.post(f"/api/attempts/{attempt['id']}/submit")

    admin = TestClient(client.app)
    _make_user(admin, "chart_boss", ROLE_ADMIN)
    _login(admin, "chart_boss")

    attempts = admin.get("/api/admin/attempts").json()
    assert len(attempts) == 1
    a0 = attempts[0]
    assert a0["mode"] == "ai_review"
    assert a0["pre_ai_accuracy"] == pytest.approx(2 / 3)
    assert a0["score"] == pytest.approx(2 / 3)
    assert a0["ai_changed_count"] == 2
    assert a0["ai_wrong_to_right"] == 1
    assert a0["ai_right_to_wrong"] == 1
    assert a0["total_time_seconds"] == 30
    assert a0["avg_time_seconds"] == pytest.approx(10.0)

    summaries = admin.get("/api/admin/attempts/user-summaries").json()
    doc_sum = next(item for item in summaries if item["username"] == "doc1")
    assert doc_sum["ai_wrong_to_right"] == 1
    assert doc_sum["ai_right_to_wrong"] == 1
    assert doc_sum["pre_ai_accuracy"] == pytest.approx(2 / 3)

    detail = admin.get(f"/api/admin/attempts/{attempt['id']}").json()
    assert detail["rows"][0]["pre_ai_answer_text"] == "良性"
    assert detail["rows"][0]["ai_suggested_label"] == "恶性"

    from pathlib import Path

    admin_html = (Path(__file__).parents[1] / "web" / "admin.html").read_text(encoding="utf-8")
    admin_js = (Path(__file__).parents[1] / "web" / "js" / "admin.js").read_text(encoding="utf-8")
    charts_js = (
        Path(__file__).parents[1] / "web" / "js" / "admin_charts.js"
    ).read_text(encoding="utf-8")
    assert "attempts-charts-root" in admin_html
    assert "by-user" in admin_html
    assert "renderPersonGroupedList" in admin_js
    assert "renderCohortCharts" in charts_js
    assert "renderUserDetailCharts" in charts_js
    assert a0["ai_stayed_right"] == 1
    assert a0["ai_stayed_wrong"] == 0


def _seed_rct_task(client: TestClient, *, n_q: int = 10, code: str = "rct10") -> list[dict]:
    author = TestClient(client.app)
    _make_user(author, f"auth_{code}", ROLE_AUTHOR)
    _login(author, f"auth_{code}")
    questions = _seed_task(author, code=code, n_q=n_q, opts=OPTS, gts=["良性", "恶性"] * (n_q // 2))
    imp = author.put(
        f"/api/teach/tasks/{code}/ai-suggestions",
        json={
            "model_name": "demo",
            "items": [
                {"question_id": q["id"], "suggested_label": "恶性", "confidence_level": "high"}
                for q in questions
            ],
        },
    )
    assert imp.status_code == 200, imp.text
    return questions


def _doctor(client: TestClient, username: str, arm: str | None = None) -> TestClient:
    doc = TestClient(client.app)
    _make_user(doc, username)
    if arm is not None:
        _set_arm(username, arm)
    _login(doc, username)
    return doc


def test_only_valid_baseline_randomizes_until_each_arm_is_full(
    client: TestClient, teaching: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "trial_arm_capacity", 1)
    _seed_rct_task(client)
    arms = []
    for i in range(4):
        doc = _doctor(client, f"rand{i}")
        assert _arm_of(f"rand{i}") is None
        assert doc.post("/api/teach/baseline", json=_sample_baseline_payload()).status_code == 201
        arms.append(_arm_of(f"rand{i}"))
    # 每组上限 1 人：4 人恰好各占一组，满组不再分入
    assert sorted(arms) == ["g1_ai0", "g2_ai100", "g3_ai300", "g4_ai500"]

    late = _doctor(client, "late")
    assert late.post("/api/teach/baseline", json=_sample_baseline_payload()).status_code == 409
    assert not late.get("/api/teach/baseline").json()["completed"]
    assert _arm_of("late") is None
    task = late.get("/api/teach/tasks").json()[0]
    assert task["enrollment_full"] is True
    r = late.post("/api/teach/attempts", json={"task_code": "rct10", "batch_index": 0})
    assert r.status_code == 403


def test_ai_is_assigned_by_whole_batches_and_never_in_test(
    client: TestClient, teaching: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 10 题分到 5 个训练批（每批 2 题）；AI 按整批分配
    questions = _seed_rct_task(client)
    with SessionLocal() as db:
        for i, q in enumerate(questions):
            db.execute(update(Question).where(Question.id == q["id"]).values(batch_index=i // 2))
        db.commit()
    expected = {
        "g1_ai0": [False] * 5,
        "g2_ai100": [True, False, False, False, False],
        "g3_ai300": [True, True, True, False, False],
        "g4_ai500": [True] * 5,
    }
    for arm, pattern in expected.items():
        doc = _doctor(client, f"dose_{arm}", arm)
        assert doc.post("/api/teach/baseline", json=_sample_baseline_payload()).status_code == 201
        batches = doc.get("/api/teach/tasks").json()[0]["batches"]
        assert [b["phase"] for b in batches] == ["training"] * 5
        assert [b["effective_mode"] == "ai_review" for b in batches] == pattern
        assert [b["ai_count"] for b in batches] == [2 if on else 0 for on in pattern]
        att = _start(doc, "rct10")
        assert att["lock_first_answer"] is True
        assert att["mode"] == ("ai_review" if pattern[0] else "independent")
        # 有 AI 的批次里每道题都带 AI
        assert sum(q["ai_available"] for q in att["questions"]) == (2 if pattern[0] else 0)

    # 测试阶段：第四组也只能独立作答
    monkeypatch.setattr(settings, "teach_training_batches", 0)
    doc = _doctor(client, "dose_test_phase", "g4_ai500")
    assert doc.post("/api/teach/baseline", json=_sample_baseline_payload()).status_code == 201
    batch = doc.get("/api/teach/tasks").json()[0]["batches"][0]
    assert batch["phase"] == "test"
    att = _start(doc, "rct10")
    assert att["mode"] == "independent"
    assert not any(q["ai_available"] for q in att["questions"])


def test_batches_unlock_in_order_and_order_is_shuffled_per_learner(
    client: TestClient, teaching: None
) -> None:
    questions = _seed_rct_task(client)
    second_half = [q["id"] for q in questions[5:]]
    with SessionLocal() as db:
        db.execute(update(Question).where(Question.id.in_(second_half)).values(batch_index=1))
        db.commit()

    a = _doctor(client, "order_a", "g1_ai0")
    b = _doctor(client, "order_b", "g1_ai0")
    for doc in (a, b):
        assert doc.post("/api/teach/baseline", json=_sample_baseline_payload()).status_code == 201
    batches = a.get("/api/teach/tasks").json()[0]["batches"]
    assert [x["unlocked"] for x in batches] == [True, False]
    r = a.post("/api/teach/attempts", json={"task_code": "rct10", "batch_index": 1})
    assert r.status_code == 409

    att_a = _start(a, "rct10")
    att_b = _start(b, "rct10")
    ids_a = [q["id"] for q in att_a["questions"]]
    ids_b = [q["id"] for q in att_b["questions"]]
    assert sorted(ids_a) == sorted(ids_b)  # 同批题目相同
    assert ids_a != ids_b  # 顺序因人而异（种子固定，可复现）
    assert [q["id"] for q in _start(a, "rct10")["questions"]] == ids_a
    # 学员视图不暴露来源备注与全局题号
    assert all(q["note"] is None for q in att_a["questions"])
    assert [q["batch_position"] for q in att_a["questions"]] == list(range(5))

    for q in att_a["questions"]:
        r = a.post(
            f"/api/teach/attempts/{att_a['id']}/questions/{q['id']}/lock",
            json={"answer_text": "良性"},
        )
        assert r.status_code == 200, r.text
    assert a.post(f"/api/attempts/{att_a['id']}/submit").status_code == 200
    assert a.get("/api/teach/tasks").json()[0]["batches"][1]["unlocked"] is True
    assert _start(a, "rct10", batch_index=1)["batch_index"] == 1


def test_first_answer_is_locked_once_submitted(client: TestClient, teaching: None) -> None:
    _, questions = _setup(client, arm="g1_ai0")
    attempt = _start(client)
    aid = attempt["id"]
    q0, q1, q2 = (q["id"] for q in questions)
    lock = f"/api/teach/attempts/{aid}/questions/{{}}/lock"

    client.put(f"/api/attempts/{aid}/answers/{q0}", json={"answer_text": "良性"})
    r = client.post(lock.format(q0), json={"answer_text": "良性"})
    assert r.status_code == 200
    assert r.json()["first_locked"] is True
    # 自动保存改不动已提交的首答，备注照常保存
    r = client.put(f"/api/attempts/{aid}/answers/{q0}", json={"answer_text": "恶性", "note": "x"})
    assert (r.json()["answer_text"], r.json()["note"]) == ("良性", "x")
    assert client.post(lock.format(q0), json={"answer_text": "恶性"}).status_code == 409
    assert client.post(lock.format(q0), json={"answer_text": "良性"}).status_code == 200
    assert client.post(lock.format(q1), json={"answer_text": "未知"}).status_code == 400

    # 只选了答案、没提交首答的题不能交卷
    client.put(f"/api/attempts/{aid}/answers/{q1}", json={"answer_text": "恶性"})
    client.put(f"/api/attempts/{aid}/answers/{q2}", json={"answer_text": "良性"})
    r = client.post(f"/api/attempts/{aid}/submit")
    assert r.status_code == 409
    client.post(lock.format(q1), json={"answer_text": "恶性"})
    client.post(lock.format(q2), json={"answer_text": "良性"})
    assert client.post(f"/api/attempts/{aid}/submit").status_code == 200


def test_lock_endpoint_refuses_ai_questions(client: TestClient, teaching: None) -> None:
    _, questions = _setup(client, arm="g4_ai500")
    attempt = _start(client)
    qid = questions[0]["id"]
    r = client.post(
        f"/api/teach/attempts/{attempt['id']}/questions/{qid}/lock",
        json={"answer_text": "良性"},
    )
    assert r.status_code == 409
    # 有 AI 的题：查看 AI 即提交首答
    client.put(f"/api/attempts/{attempt['id']}/answers/{qid}", json={"answer_text": "良性"})
    client.post(f"/api/teach/attempts/{attempt['id']}/questions/{qid}/ai")
    snap = client.get(f"/api/attempts/{attempt['id']}").json()["answers"]
    assert next(a for a in snap if a["question_id"] == qid)["first_locked"] is True


def test_capacity_is_private_and_uses_teaching_settings(
    client: TestClient, teaching: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint = "/api/teach/arm-capacity"
    assert client.get(endpoint).status_code == 401
    assert _doctor(client, "capacity_doc").get(endpoint).status_code == 403
    _make_user(client, "capacity_admin", ROLE_ADMIN)
    _login(client, "capacity_admin")
    monkeypatch.setattr(settings, "trial_arm_capacity", 17)
    response = client.get(endpoint)
    assert response.json() == {"per_arm": 17}
    assert "no-store" in response.headers["cache-control"]
    monkeypatch.setattr(settings, "trial_arm_capacity", -1)
    assert client.get(endpoint).json() == {"per_arm": 0}
    monkeypatch.setattr(settings, "site_profile", "research")
    assert client.get(endpoint).status_code == 404


def test_admin_cannot_choose_or_change_teaching_arm(client: TestClient, teaching: None) -> None:
    admin = TestClient(client.app)
    _make_user(admin, "grp_admin", ROLE_ADMIN)
    _login(admin, "grp_admin")
    uid = _make_user(TestClient(client.app), "grp_doc")
    assert admin.patch(f"/api/admin/users/{uid}", json={"trial_arm": "g3_ai300"}).status_code == 409
    assert _arm_of("grp_doc") is None
    _set_arm("grp_doc", "g2_ai100")
    assert admin.patch(f"/api/admin/users/{uid}", json={"trial_arm": ""}).status_code == 409
    assert admin.patch(f"/api/admin/users/{uid}", json={"role": ROLE_AUTHOR}).status_code == 409
    assert admin.delete(f"/api/admin/users/{uid}").status_code == 409
    assert admin.patch(f"/api/admin/users/{uid}", json={"is_active": 0}).status_code == 200
    assert _arm_of("grp_doc") == "g2_ai100"
    assert admin.patch(f"/api/admin/users/{uid}", json={"trial_arm": "full_100"}).status_code == 400


def test_new_ux_navigation_lightbox_and_admin_matrix_assets() -> None:
    from pathlib import Path

    web = Path(__file__).parents[1] / "web"
    quiz_html = (web / "teach_quiz.html").read_text(encoding="utf-8")
    quiz_js = (web / "js" / "quiz.js").read_text(encoding="utf-8")
    lightbox_js = (web / "js" / "lightbox.js").read_text(encoding="utf-8")
    ai_panel_js = (web / "js" / "ai_panel.js").read_text(encoding="utf-8")
    admin_html = (web / "admin.html").read_text(encoding="utf-8")
    admin_js = (web / "js" / "admin.js").read_text(encoding="utf-8")
    detail_js = (web / "js" / "admin_attempt_detail.js").read_text(encoding="utf-8")
    charts_js = (web / "js" / "admin_charts.js").read_text(encoding="utf-8")

    assert "jump-first-pending-btn" in quiz_html
    assert "lightbox-prev-btn" in quiz_html
    assert "lightbox-next-btn" in quiz_html
    assert "jumpToFirstPending" in quiz_js
    assert "ArrowLeft" in lightbox_js
    assert "questionById.get(questionId)?.ai_available" in ai_panel_js
    # 教学站：终答在主选项区选、AI 栏不再有“不采纳理由”输入框
    assert "inlineDecision" in ai_panel_js
    assert "ai-reason-input" not in ai_panel_js
    assert "lock_first_answer" in quiz_js
    assert "f-query" in admin_html
    assert "m-trial-arm" in admin_html
    assert 'id="m-arm-capacity"' in admin_html
    assert "每组上限" not in admin_html
    assert "/api/teach/arm-capacity" in admin_js
    assert "syncUrlState" in admin_js
    assert "attempt-thumb-btn" in detail_js
    assert "ai_disagree_reason" in detail_js
    assert "decision-matrix-grid" in charts_js

    # 2026-12-04: 删图反馈按钮、顺序锁定、终答回改、图片自动重试、两阶段入口与基线表
    assert "feedback-unclear" not in quiz_html
    assert "feedback-incorrect" not in quiz_html
    assert "图片不清晰" not in quiz_html
    assert "图片有误" not in quiz_html
    assert "image-mark-unclear-btn" not in quiz_html
    assert "maxReachableIndex" in quiz_js
    assert "canReviseFinal" in quiz_js
    assert "IMAGE_RETRY_DELAYS_MS" in quiz_js
    assert "probeImageAuthStatus" in quiz_js

    home_html = (web / "teach_home.html").read_text(encoding="utf-8")
    home_js = (web / "js" / "teach_home.js").read_text(encoding="utf-8")
    baseline_html = (web / "teach_baseline.html").read_text(encoding="utf-8")
    baseline_js = (web / "js" / "teach_baseline.js").read_text(encoding="utf-8")
    assert "测试一" in home_js
    assert "测试二" in home_js
    assert "/teach/baseline" in home_js
    assert "hasAnyAiBatch" in home_js
    assert "renderProtocol" in home_js
    assert "首答锁定与 AI 辅助" not in home_html
    assert "受试者知情同意与基线信息表" in baseline_html
    assert "AI_ATTITUDE_DIMENSIONS" in baseline_js
    assert "CFQ_ITEMS" in baseline_js


def _sample_baseline_payload(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "consent": {
            "voluntary": True,
            "randomization": True,
            "independent": True,
        },
        "name": "张同学",
        "school": "XX医科大学",
        "gender": "女",
        "age": 21,
        "hukou": "城镇",
        "grade": "大三",
        "major": "临床医学",
        "major_other": None,
        "class_name": "2023级临床医学2班",
        "pathology_status": "已修完",
        "pathology_score": "85 分及以上",
        "imaging_status": "在修",
        "thyroid_learning": "学过部分章节",
        "stats_ebm_status": "已修完",
        "ai_usage_freq": "每周 3 次及以上",
        "used_medical_imaging_ai": "无",
        "ai_main_purpose": "学习查资料",
        # 1..6 = 4, 7..8 = 2 (反向后为 4), 9..10 = 5
        "ai_attitude": [4, 4, 4, 4, 4, 4, 2, 2, 5, 5],
        "academic_rank": "11%–30%",
        "thyroid_fna_slides_viewed": "1–9 张",
        "ptc_features_familiarity": "能辨认出部分",
        "microscope_experience": "实验课看过",
        "research_experience": "参加过 1 项",
        "eye_condition": "近视或散光",
        # 前 7 项全为 1 (躯体=7)，后 4 项全为 2 (心理=8)，总分=15，二元分=4
        "cfq_fatigue": [1, 1, 1, 1, 1, 1, 1, 2, 2, 2, 2],
    }
    base.update(overrides)
    return base


def test_guide_unavailable_on_research_site(client: TestClient) -> None:
    assert client.get("/teach/guide").status_code == 404
    assert client.get("/api/teach/guide/images/1").status_code == 404


def test_guide_requires_baseline_and_only_serves_ten_images(
    client: TestClient, teaching: None, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    route = "/api/teach/guide/images/"
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "storage")
    folder = tmp_path / "reading-guide-v1"
    folder.mkdir()
    assert client.get("/teach/guide", follow_redirects=False).headers["location"] == "/login"
    assert client.get(route + "1").status_code == 401
    doc = _doctor(client, "guide_student", "g1_ai0")
    page = doc.get("/teach/guide", follow_redirects=False)
    assert page.headers["location"] == "/teach/baseline"
    assert doc.get(route + "1").status_code == 403
    assert doc.post("/api/teach/baseline", json=_sample_baseline_payload()).status_code == 201
    assert "teach_guide.js" in doc.get("/teach/guide").text
    assert "/teach/guide" in doc.get("/").text
    assert "review-guide" in doc.get("/teach/quiz/1").text
    assert doc.get(route + "1").status_code == 404
    for i in range(1, 11):
        ext = "png" if i == 9 else "jpeg"
        (folder / f"image{i}.{ext}").write_bytes(bytes([i]))
        image = doc.get(route + str(i))
        assert image.content == bytes([i])
        assert image.headers["content-type"] == f"image/{ext}"
        assert "private" in image.headers["cache-control"]
    (folder / "image11.jpeg").write_bytes(b"outside")
    assert doc.get(route + "11").status_code == 404
    assert doc.get(route + "0").status_code == 404


def test_baseline_submission_validation_and_csv_scoring(
    client: TestClient, teaching: None
) -> None:
    import csv
    import io

    doc = _doctor(client, "base_stu", "g2_ai100")
    baseline_page = doc.get("/teach/baseline")
    assert baseline_page.status_code == 200
    # 2026-12-05 删除第 14 题“是否获得过校级及以上奖学金或保研资格”
    assert "scholarship_or_baoyan" not in baseline_page.text
    assert doc.get("/api/me").json()["baseline_completed"] is False
    assert doc.get("/api/teach/baseline").json()["completed"] is False

    # 未勾选全部同意条款被拒绝
    bad_consent = _sample_baseline_payload(
        consent={"voluntary": True, "randomization": True, "independent": False}
    )
    assert doc.post("/api/teach/baseline", json=bad_consent).status_code == 422

    # 选“其他”专业不填说明被拒绝
    assert doc.post(
        "/api/teach/baseline", json=_sample_baseline_payload(major="其他", major_other="")
    ).status_code == 422

    # 病理学已修完但漏填成绩档被拒绝
    assert doc.post(
        "/api/teach/baseline",
        json=_sample_baseline_payload(pathology_status="已修完", pathology_score=None),
    ).status_code == 422

    # 正常提交成功并标记 baseline_completed
    ok = doc.post("/api/teach/baseline", json=_sample_baseline_payload())
    assert ok.status_code == 201, ok.text
    assert ok.json()["completed"] is True
    assert doc.get("/api/me").json()["baseline_completed"] is True

    # 管理员导出基线 CSV 并验证量表自动计分（含第 7、8 题反向计分与 CFQ-11 四项得分）
    admin = TestClient(client.app)
    _make_user(admin, "base_admin", ROLE_ADMIN)
    _login(admin, "base_admin")
    assert doc.get("/api/teach/baseline/export.csv").status_code == 403

    csv_text = admin.get("/api/teach/baseline/export.csv").text.lstrip("\ufeff")
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 1
    row = rows[0]
    assert row["username"] == "base_stu"
    assert row["trial_arm"] == "g2_ai100"
    assert row["allocation_method"] == "legacy"
    assert row["trial_stratum"] == row["allocated_at"] == ""
    assert "scholarship_or_baoyan" not in row
    assert row["ai_att_dim1_usage_mean"] == "4.000"
    assert row["ai_att_dim2_trust_mean"] == "4.000"
    assert row["ai_att_dim3_critical_rev_mean"] == "4.000"
    assert row["ai_att_dim4_ethics_mean"] == "5.000"
    assert row["ai_att_total_mean"] == "4.200"
    assert row["cfq_physical_score"] == "7"
    assert row["cfq_mental_score"] == "8"
    assert row["cfq_total_score"] == "15"
    assert row["cfq_binary_score"] == "4"


def test_storage_supports_head_for_image_recovery(client: TestClient, teaching: None) -> None:
    _, questions = _setup(client)
    attempt = _start(client)
    image_url = attempt["questions"][0]["image_url"]
    head_resp = client.head(image_url)
    assert head_resp.status_code == 200
    assert int(head_resp.headers["content-length"]) > 0
    assert head_resp.headers.get("x-content-type-options") == "nosniff"
    anon = TestClient(client.app)
    assert anon.head(image_url).status_code == 401


def test_teaching_minimal_registration_and_baseline_profile_sync(
    client: TestClient, teaching: None
) -> None:
    reg_html = client.get("/register").text
    assert "teach-register-form" in reg_html
    assert "work_hospital" not in reg_html

    resp = client.post(
        "/api/auth/register",
        json={"username": "stu_fast", "password": "secret123"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["profile_complete"] is True
    assert body["baseline_completed"] is False
    assert _arm_of("stu_fast") is None
    assert body["post_training_completed"] is False

    # 提交基线表后，真实姓名与院校自动同步到用户表
    ok = client.post(
        "/api/teach/baseline",
        json=_sample_baseline_payload(name="李同学", school="中山大学医学院"),
    )
    assert ok.status_code == 201, ok.text
    me = client.get("/api/me").json()
    assert me["display_name"] == "李同学"
    assert me["work_hospital"] == "中山大学医学院"
    assert me["baseline_completed"] is True
    assert _arm_of("stu_fast") is not None


def test_research_site_still_requires_full_registration_fields(client: TestClient) -> None:
    assert "work_hospital" in client.get("/register").text
    resp = client.post(
        "/api/auth/register",
        json={"username": "doc_missing", "password": "secret123"},
    )
    assert resp.status_code == 422


def test_telemetry_zoom_split_times_and_qc_summary_export(
    client: TestClient, teaching: None
) -> None:
    import csv
    import io

    _, questions = _setup(client)
    attempt = _start(client)
    aid = attempt["id"]
    base = f"/api/teach/attempts/{aid}/questions"

    # 按展示顺序作答 3 题：前两题同选“恶性”（连串=2），第 1 题秒答未放大，第 2 题 AI 后放大
    ordered_qids = [q["id"] for q in attempt["questions"]]
    payloads = [
        (ordered_qids[0], "恶性", 1, 1, 0, 0, 0, 0),
        (ordered_qids[1], "恶性", 12, 5, 7, 2, 1, 1),
        (ordered_qids[2], "良性", 8, 4, 4, 1, 1, 0),
    ]
    for qid, final_ans, total_t, pre_t, post_t, z_tot, z_pre, z_post in payloads:
        r = client.put(
            f"/api/attempts/{aid}/answers/{qid}",
            json={
                "answer_text": "良性",
                "time_spent_seconds": pre_t,
                "pre_ai_time_seconds": pre_t,
                "zoom_count": z_pre,
                "pre_ai_zoom_count": z_pre,
            },
        )
        assert r.status_code == 200, r.text
        client.post(f"{base}/{qid}/ai")
        r2 = client.put(
            f"/api/attempts/{aid}/answers/{qid}",
            json={
                "answer_text": "良性",
                "time_spent_seconds": total_t,
                "pre_ai_time_seconds": pre_t,
                "post_ai_time_seconds": post_t,
                "zoom_count": z_tot,
                "pre_ai_zoom_count": z_pre,
                "post_ai_zoom_count": z_post,
            },
        )
        assert r2.status_code == 200
        assert r2.json()["post_ai_zoom_count"] == z_post
        client.post(f"{base}/{qid}/final", json={"answer_text": final_ans})

    admin = TestClient(client.app)
    _make_user(admin, "qc_boss", ROLE_ADMIN)
    _login(admin, "qc_boss")

    ans_rows = list(
        csv.DictReader(io.StringIO(admin.get("/api/teach/export.csv").text.lstrip("\ufeff")))
    )
    by_qid = {int(r["question_id"]): r for r in ans_rows}
    assert by_qid[ordered_qids[0]]["is_fast_response"] == "1"
    assert by_qid[ordered_qids[0]]["zoomed"] == "0"
    assert by_qid[ordered_qids[1]]["pre_ai_time_seconds"] == "5"
    assert by_qid[ordered_qids[1]]["post_ai_time_seconds"] == "7"
    assert by_qid[ordered_qids[1]]["pre_ai_zoom_count"] == "1"
    assert by_qid[ordered_qids[1]]["post_ai_zoom_count"] == "1"

    qc_rows = list(
        csv.DictReader(io.StringIO(admin.get("/api/teach/qc-summary.csv").text.lstrip("\ufeff")))
    )
    qc = next(r for r in qc_rows if r["username"] == "doc1")
    assert qc["total_answered"] == "3"
    assert qc["fast_response_count"] == "1"
    assert qc["zoomed_questions"] == "2"
    assert qc["post_ai_zoomed_questions"] == "1"
    assert qc["total_zoom_opens"] == "3"
    assert qc["max_same_option_streak"] == "2"
    assert qc["max_same_option_label"] == "恶性"


def test_post_training_survey_pre_post_delta_and_admin_columns(
    client: TestClient, teaching: None
) -> None:
    import csv
    import io
    from pathlib import Path

    doc = _doctor(client, "post_stu", "g3_ai300")
    assert doc.get("/teach/post-training").status_code == 200
    assert doc.post("/api/teach/baseline", json=_sample_baseline_payload()).status_code == 201

    # 后测把 AI 态度全部提高/变化：dim1=5, dim2=3, dim3 原始=1(反向=5), dim4=4 -> total=4.2
    post_payload = {
        "ai_attitude": [5, 5, 5, 3, 3, 3, 1, 1, 4, 4],
        "fatigue_nrs": 7,
        "eye_fatigue": 4,
        "focus_level": 3,
        "fatigue_change": "略有加重",
        "perceived_gain": 4,
        "test_confidence": 4,
        "most_helpful": "AI 给出的特征提示与解析",
        "perceived_difficulty": "适中",
        "feedback_text": "核沟特征更清楚了",
    }
    res = doc.post("/api/teach/post-training", json=post_payload)
    assert res.status_code == 201, res.text
    assert res.json()["completed"] is True
    assert doc.get("/api/me").json()["post_training_completed"] is True

    admin = TestClient(client.app)
    _make_user(admin, "post_admin", ROLE_ADMIN)
    _login(admin, "post_admin")
    users = admin.get("/api/admin/users").json()
    stu_row = next(u for u in users if u["username"] == "post_stu")
    assert stu_row["baseline_completed"] is True
    assert stu_row["post_training_completed"] is True

    post_rows = list(
        csv.DictReader(
            io.StringIO(admin.get("/api/teach/post-training/export.csv").text.lstrip("\ufeff"))
        )
    )
    assert len(post_rows) == 1
    row = post_rows[0]
    assert row["username"] == "post_stu"
    assert row["delta_ai_att_dim1_usage"] == "1.000"
    assert row["delta_ai_att_dim2_trust"] == "-1.000"
    assert row["delta_ai_att_dim3_critical_rev"] == "1.000"
    assert row["delta_ai_att_dim4_ethics"] == "-1.000"
    assert row["delta_ai_att_total"] == "0.000"
    assert row["fatigue_nrs"] == "7"
    assert row["most_helpful"] == "AI 给出的特征提示与解析"

    # 校验后台页面已修复四组筛选且展示基线表状态列
    web = Path(__file__).parents[1] / "web"
    admin_html = (web / "admin.html").read_text(encoding="utf-8")
    admin_js = (web / "js" / "admin.js").read_text(encoding="utf-8")
    assert 'value="g1_ai0"' in admin_html
    assert 'value="full_100"' not in admin_html
    assert "renderUserSurveyCell" in admin_js
    assert "基线表 / 后测" in admin_js


def test_post_training_survey_hides_ai_section_for_no_ai_arm(
    client: TestClient, teaching: None
) -> None:
    import csv
    import io

    # 1. 有 AI 组（g2_ai100）：include_ai_section=True 且 ai_attitude 必填
    ai_doc = _doctor(client, "ai_stu", "g2_ai100")
    assert ai_doc.get("/api/teach/post-training").json()["include_ai_section"] is True
    missing_ai = ai_doc.post(
        "/api/teach/post-training",
        json={
            "ai_attitude": None,
            "fatigue_nrs": 5,
            "eye_fatigue": 3,
            "focus_level": 3,
            "fatigue_change": "基本不变",
            "perceived_gain": 3,
            "test_confidence": 3,
            "most_helpful": "逐题判断后的思路复盘",
            "perceived_difficulty": "适中",
        },
    )
    assert missing_ai.status_code == 422

    # 2. 无 AI 对照组（g1_ai0）：隐藏 AI 10 题与 AI 选项，保留疲劳感 + 主观收获
    ctrl = _doctor(client, "ctrl_stu", "g1_ai0")
    assert ctrl.post("/api/teach/baseline", json=_sample_baseline_payload()).status_code == 201
    status_view = ctrl.get("/api/teach/post-training")
    assert status_view.status_code == 200
    assert status_view.json()["include_ai_section"] is False

    # 无 AI 组不可提交 AI 相关选项
    bad_choice = ctrl.post(
        "/api/teach/post-training",
        json={
            "ai_attitude": None,
            "fatigue_nrs": 6,
            "eye_fatigue": 3,
            "focus_level": 4,
            "fatigue_change": "略有加重",
            "perceived_gain": 3,
            "test_confidence": 4,
            "most_helpful": "AI 给出的特征提示与解析",
            "perceived_difficulty": "适中",
        },
    )
    assert bad_choice.status_code == 422

    ok = ctrl.post(
        "/api/teach/post-training",
        json={
            "ai_attitude": None,
            "fatigue_nrs": 6,
            "eye_fatigue": 3,
            "focus_level": 4,
            "fatigue_change": "略有加重",
            "perceived_gain": 3,
            "test_confidence": 4,
            "most_helpful": "大量阅片积累的形态直觉",
            "perceived_difficulty": "适中",
            "feedback_text": "纯阅片后半段略累",
        },
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["completed"] is True
    assert ok.json()["include_ai_section"] is False
    assert ok.json()["payload"]["ai_attitude"] is None

    admin = TestClient(client.app)
    _make_user(admin, "ctrl_admin", ROLE_ADMIN)
    _login(admin, "ctrl_admin")
    rows = list(
        csv.DictReader(
            io.StringIO(admin.get("/api/teach/post-training/export.csv").text.lstrip("\ufeff"))
        )
    )
    row = next(r for r in rows if r["username"] == "ctrl_stu")
    assert row["trial_arm"] == "g1_ai0"
    assert row["post_ai_att_1"] == ""
    assert row["post_ai_att_total_mean"] == ""
    assert row["delta_ai_att_total"] == ""
    assert row["fatigue_nrs"] == "6"
    assert row["perceived_gain"] == "3"
    assert row["most_helpful"] == "大量阅片积累的形态直觉"


def test_anti_cheat_blur_away_device_logs_and_image_protection(
    client: TestClient, teaching: None
) -> None:
    import csv
    import io
    from pathlib import Path

    # 建一个包含训练批(0)和测试批(5)的任务，测试切屏/离焦与同设备多号无感记录（绝不拦截登录）
    _setup(client)
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Question, Task

    with SessionLocal() as db:
        task = db.scalar(select(Task).where(Task.code == "t1"))
        assert task is not None
        qs = list(
            db.scalars(
                select(Question).where(Question.task_id == task.id).order_by(Question.id.asc())
            ).all()
        )
        # 第 1 题留训练批 0，后 2 题放测试批 5（测试二）
        qs[1].batch_index = 5
        qs[2].batch_index = 5
        db.commit()

    # 两名学员共用同一台设备（shared_device）且在基线表填了相同姓名+院校（dup_baseline_name）
    shared_dev = "device-shared-001"
    stu_a = TestClient(client.app)
    r_a = stu_a.post(
        "/api/auth/register",
        json={"username": "stu_a", "password": "secret123"},
        headers={"X-Device-Id": shared_dev},
    )
    assert r_a.status_code == 201
    assert stu_a.post("/api/teach/baseline", json=_sample_baseline_payload()).status_code == 201
    # stu_a 换第二台设备再登录：必须放行不拦截，但 distinct_devices 应记为 2
    r_a2 = stu_a.post(
        "/api/auth/login",
        json={"username": "stu_a", "password": "secret123"},
        headers={"X-Device-Id": "device-second-002"},
    )
    assert r_a2.status_code == 200

    stu_b = TestClient(client.app)
    r_b = stu_b.post(
        "/api/auth/register",
        json={"username": "stu_b", "password": "secret123"},
        headers={"X-Device-Id": shared_dev},
    )
    assert r_b.status_code == 201
    assert stu_b.post("/api/teach/baseline", json=_sample_baseline_payload()).status_code == 201

    # 把 stu_a 设为 g1_ai0，完成训练批(0)并提交，再在测试批(5)记录切屏与离焦时长
    with SessionLocal() as db:
        from app.models import User

        ua = db.scalar(select(User).where(User.username == "stu_a"))
        assert ua is not None
        ua.trial_arm = "g1_ai0"
        db.commit()

    att0 = stu_a.post(
        "/api/teach/attempts",
        json={"task_code": "t1", "batch_index": 0, "mode": "independent"},
    ).json()
    for q in att0["questions"]:
        stu_a.put(
            f"/api/attempts/{att0['id']}/answers/{q['id']}",
            json={
                "answer_text": "良性",
                "time_spent_seconds": 5,
                "blur_count": 0,
                "away_seconds": 0,
            },
        )
        lock_res = stu_a.post(
            f"/api/teach/attempts/{att0['id']}/questions/{q['id']}/lock",
            json={"answer_text": "良性"},
        )
        assert lock_res.status_code == 200, lock_res.text
    assert stu_a.post(f"/api/attempts/{att0['id']}/submit").status_code == 200

    att5 = stu_a.post(
        "/api/teach/attempts",
        json={"task_code": "t1", "batch_index": 5, "mode": "independent"},
    ).json()
    q5_0 = att5["questions"][0]["id"]
    q5_1 = att5["questions"][1]["id"]
    put_res = stu_a.put(
        f"/api/attempts/{att5['id']}/answers/{q5_0}",
        json={
            "answer_text": "恶性",
            "time_spent_seconds": 10,
            "blur_count": 3,
            "away_seconds": 42,
        },
    )
    assert put_res.status_code == 200
    assert put_res.json()["blur_count"] == 3
    assert put_res.json()["away_seconds"] == 42
    stu_a.put(
        f"/api/attempts/{att5['id']}/answers/{q5_1}",
        json={
            "answer_text": "良性",
            "time_spent_seconds": 6,
            "blur_count": 0,
            "away_seconds": 0,
        },
    )

    admin = TestClient(client.app)
    _make_user(admin, "ac_admin", ROLE_ADMIN)
    _login(admin, "ac_admin")

    ans_rows = list(
        csv.DictReader(io.StringIO(admin.get("/api/teach/export.csv").text.lstrip("\ufeff")))
    )
    q5_row = next(r for r in ans_rows if r["username"] == "stu_a" and int(r["question_id"]) == q5_0)
    assert q5_row["blur_count"] == "3"
    assert q5_row["away_seconds"] == "42"

    qc_rows = list(
        csv.DictReader(io.StringIO(admin.get("/api/teach/qc-summary.csv").text.lstrip("\ufeff")))
    )
    qc_a = next(r for r in qc_rows if r["username"] == "stu_a")
    assert qc_a["blurred_questions"] == "1"
    assert qc_a["total_blur_count"] == "3"
    assert qc_a["total_away_seconds"] == "42"
    assert qc_a["test_blurred_questions"] == "1"
    assert qc_a["test_blur_rate"] == "0.5000"
    assert qc_a["test_total_away_seconds"] == "42"
    assert qc_a["distinct_devices"] == "2"
    assert qc_a["shared_device_with_users"] == "stu_b"
    assert qc_a["duplicate_baseline_name_users"] == "stu_b"
    assert "shared_device" in qc_a["device_flag"]
    assert "multi_device" in qc_a["device_flag"]
    assert "dup_baseline_name" in qc_a["device_flag"]

    # 前端防存图与无感设备头静态校验
    web = Path(__file__).parents[1] / "web"
    assert "X-Device-Id" in (web / "js" / "api.js").read_text(encoding="utf-8")
    assert "beginAway" in (web / "js" / "quiz.js").read_text(encoding="utf-8")
    assert "contextmenu" in (web / "js" / "lightbox.js").read_text(encoding="utf-8")
    assert "-webkit-touch-callout: none" in (web / "teach.css").read_text(encoding="utf-8")
    assert 'draggable="false"' in (web / "teach_quiz.html").read_text(encoding="utf-8")
