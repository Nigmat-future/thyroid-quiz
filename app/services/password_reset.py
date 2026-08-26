"""公开重置密码：用注册时的真名和医院核对身份。"""

from __future__ import annotations

import time

from app.models import ROLE_ADMIN, User

RESET_MISMATCH = "用户名、真名或医院不匹配，请核对后重试。若仍无法重置，请联系课题管理员。"
RESET_ADMIN_BLOCKED = "管理员账号不能在此重置，请由其他管理员在后台处理。"
RESET_RATE_LIMIT = "尝试次数过多，请 15 分钟后再试，或联系课题管理员。"
FAIL_WINDOW_SECONDS = 15 * 60
MAX_FAILURES = 5

_failures: dict[str, list[float]] = {}


def normalize_identity(value: str | None) -> str:
    return " ".join(str(value or "").split()).casefold()


def identities_match(user: User, display_name: str, work_hospital: str) -> bool:
    if not user.display_name or not user.work_hospital:
        return False
    return (
        normalize_identity(user.display_name) == normalize_identity(display_name)
        and normalize_identity(user.work_hospital) == normalize_identity(work_hospital)
    )


def is_admin_account(user: User) -> bool:
    return user.role == ROLE_ADMIN


def reset_attempts_key(username: str) -> str:
    return username.strip().casefold()


def too_many_reset_failures(username: str) -> bool:
    now = time.time()
    key = reset_attempts_key(username)
    recent = [stamp for stamp in _failures.get(key, []) if now - stamp < FAIL_WINDOW_SECONDS]
    _failures[key] = recent
    return len(recent) >= MAX_FAILURES


def record_reset_failure(username: str) -> None:
    key = reset_attempts_key(username)
    _failures.setdefault(key, []).append(time.time())


def clear_reset_failures(username: str) -> None:
    _failures.pop(reset_attempts_key(username), None)


def clear_all_reset_failures() -> None:
    _failures.clear()
