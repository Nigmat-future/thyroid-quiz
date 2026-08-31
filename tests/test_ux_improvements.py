from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).parents[1]


def read_web_file(name: str) -> str:
    return (ROOT / "web" / name).read_text(encoding="utf-8")


def test_home_exposes_overall_task_progress_and_next_action() -> None:
    source = read_web_file("js/home.js")

    assert "整体进度" in source
    assert "继续当前批次" in source
    assert "progress_percent" in source


def test_quiz_exposes_save_timestamp_and_network_recovery() -> None:
    html = read_web_file("quiz.html")
    source = read_web_file("js/quiz.js")
    store = read_web_file("js/attempt_store.js")

    assert "save-last-saved" in html
    assert "待同步" in html
    assert "offline" in source
    assert "addEventListener(\"online\"" in source
    assert "flushAllDirty" in source
    assert "localStorage" in store
    assert "pagehide" in source
    assert "apiKeepalive" in source
    assert "resumeIndex" in source
    assert "scheduleAutoAdvance" in source
    assert "intro-modal" in html
    assert "session-modal" in html
    assert "image-retry-btn" in html
    assert "登录已过期" in html
    assert "image-loading" in html
    assert "双指缩放" in html
    assert "preloadUpcomingQuestionImages" in source
    assert "lightbox.js" in source
    assert "lightboxDragStart.y" not in source
    assert "v=20260901a" in html


def test_result_uses_shared_lightbox() -> None:
    html = read_web_file("result.html")
    source = read_web_file("js/result.js")

    assert "lightbox.js" in source
    assert "lightboxDragStart.y" not in source
    assert "v=20260901a" in html


def test_quiz_navigation_does_not_wait_on_the_network() -> None:
    """翻页曾同步 await 保存，把每次网络往返（生产实测 ~0.4s）变成点击卡顿。

    渲染必须先发生、保存进队列后台跑；失败也不再锁死翻页。
    """
    source = read_web_file("js/quiz.js")

    assert 'from "./save_queue.js"' in source
    assert "function goTo(idx)" in source
    assert "async function goTo" not in source
    assert "无法切换题目" not in source

    body = source.split("function goTo(idx)", 1)[1].split("\nfunction ", 1)[0]
    assert "await" not in body, "goTo must not block on any promise"
    assert "renderQuestion(idx)" in body


def test_quiz_answers_carry_a_revision_guard() -> None:
    """回执只能清掉 rev 未变的答案，否则在途期间的改动会被误标为已保存。"""
    source = read_web_file("js/quiz.js")

    assert "function markDirty(" in source
    assert ".dirty = true" not in source.split("function markDirty(", 1)[1].split("}", 1)[1]
    assert "batch.revs.get(saved.question_id)" in source


def test_result_explains_success_and_privacy_boundary() -> None:
    html = read_web_file("result.html")
    source = read_web_file("js/result.js")

    assert "本批判读已成功提交" in html
    assert "研究结果由管理员统一统计" in html
    assert "返回任务总览" in html
    assert "下一批" in source
    assert "本批累计用时" in html
    assert "图片不清晰" in html
    assert "image_feedback" in source
    assert "remaining-batches" in html


def test_login_and_register_help_remote_doctors() -> None:
    login = read_web_file("login.html")
    register = read_web_file("register.html")
    forgot = read_web_file("forgot.html")
    auth = read_web_file("js/auth.js")

    assert "忘记密码" in login
    assert "/forgot" in login
    assert "医院全称" in register
    assert "bindHospitalSuggest" in auth
    assert "forgot-form" in forgot
    assert "password-reset" in auth
    assert "bindForgot" in auth


def test_admin_has_management_and_research_views() -> None:
    html = read_web_file("admin.html")
    source = read_web_file("js/admin.js")

    assert "管理视图" in html
    assert "研究视图" in html
    assert "admin-view-toggle" in source
    assert "research-view" in source
