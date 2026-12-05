"""创建初始 admin 账号（以及可选 EXTRA_ADMINS 协管账号）。

使用：
    python -m scripts.init_admin

读取 .env / 环境变量中：
    INIT_ADMIN_USERNAME / INIT_ADMIN_PASSWORD / INIT_ADMIN_DISPLAY_NAME
    EXTRA_ADMINS（可选 JSON 数组：[{"username": "...", "password": "...", "display_name": "..."}]）

如果该用户名已存在：
    - 已是 admin → 不做任何修改
    - 不是 admin → 升级为 admin（不重置密码）
"""

from __future__ import annotations

import json
import os
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import CAREER_OTHER, ROLE_ADMIN, User
from app.security import hash_password

DEFAULT_INIT_ADMIN_PASSWORD = "admin123456"


def _is_insecure_default_admin(password: str) -> bool:
    """生产环境是否在用默认管理员密码（会被公开接管）。"""
    return settings.is_production and password == DEFAULT_INIT_ADMIN_PASSWORD


def _ensure_admin(
    db: Session,
    username: str,
    password: str,
    display: str | None,
    *,
    fill_profile: bool = False,
) -> None:
    existing = db.scalar(select(User).where(User.username == username))
    if existing is not None:
        # 已存在的账号不动密码，因此默认密码的限制对它无意义 —— 直接放行。
        if existing.role == ROLE_ADMIN:
            print(f"[init_admin] '{username}' 已存在且是 admin，未做修改。")
            return
        existing.role = ROLE_ADMIN
        existing.is_active = 1
        db.commit()
        print(f"[init_admin] '{username}' 已升级为 admin（密码未改）。")
        return

    # 只有在「新建」管理员时才需要拦默认密码。
    # 关键：跳过不安全的创建，但不要让启动链 (&&) 断掉、服务崩溃循环。
    if _is_insecure_default_admin(password):
        print(
            "[init_admin] 生产环境拒绝用默认 INIT_ADMIN_PASSWORD=admin123456 创建管理员；"
            "已跳过创建。请在部署平台设置强密码后重新部署。",
            file=sys.stderr,
        )
        return

    extra_fields: dict[str, object] = {}
    if fill_profile:
        extra_fields = {
            "work_hospital": "平台协管",
            "physician_title": "管理员",
            "career_stage": CAREER_OTHER,
            "career_stage_other": "研究协管",
            "license_years": 0,
        }
    user = User(
        username=username,
        password_hash=hash_password(password),
        display_name=display,
        role=ROLE_ADMIN,
        is_active=1,
        **extra_fields,
    )
    db.add(user)
    db.commit()
    print(f"[init_admin] 已创建 admin 账号 '{username}'。请登录后立即修改密码。")


def _extra_admins_from_env() -> list[tuple[str, str, str | None]]:
    raw = os.environ.get("EXTRA_ADMINS", "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        print(f"[init_admin] EXTRA_ADMINS JSON 解析失败，已忽略：{exc}", file=sys.stderr)
        return []
    if not isinstance(parsed, list):
        print("[init_admin] EXTRA_ADMINS 须为 JSON 数组，已忽略。", file=sys.stderr)
        return []
    items: list[tuple[str, str, str | None]] = []
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        uname = str(entry.get("username") or "").strip()
        pwd = str(entry.get("password") or "")
        disp = str(entry.get("display_name") or "").strip() or None
        if uname and len(pwd) >= 6:
            items.append((uname, pwd, disp))
    return items


def main() -> int:
    username = settings.init_admin_username.strip()
    password = settings.init_admin_password
    display = settings.init_admin_display_name.strip() or None

    if not username or not password:
        print("[init_admin] 用户名或密码为空，已跳过。", file=sys.stderr)
        return 1

    with SessionLocal() as db:
        _ensure_admin(db, username, password, display)
        for extra_user, extra_pwd, extra_disp in _extra_admins_from_env():
            _ensure_admin(db, extra_user, extra_pwd, extra_disp, fill_profile=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
