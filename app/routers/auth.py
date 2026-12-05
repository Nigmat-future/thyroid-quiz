"""鉴权 API：注册 / 登录 / 登出 / 当前用户。"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import settings
from app.db import get_db
from app.models import CAREER_GRADUATE, CAREER_OTHER, ROLE_DOCTOR, User
from app.schemas import (
    HospitalList,
    PasswordResetRequest,
    UserCreate,
    UserLogin,
    UserProfileFields,
    UserProfileUpdate,
    UserPublic,
)
from app.security import hash_password, verify_password
from app.services.device_log import record_device_event
from app.services.password_reset import (
    RESET_ADMIN_BLOCKED,
    RESET_MISMATCH,
    RESET_RATE_LIMIT,
    clear_reset_failures,
    identities_match,
    is_admin_account,
    record_reset_failure,
    too_many_reset_failures,
)

# 用户名只允许字母数字下划线，3-32 位
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")


auth_router = APIRouter(prefix="/api/auth", tags=["auth"])
me_router = APIRouter(prefix="/api", tags=["auth"])


@auth_router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, request: Request, db: Session = Depends(get_db)) -> User:
    if not USERNAME_RE.match(payload.username):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "用户名仅允许 3-32 位字母数字下划线"
        )

    if settings.is_teaching_site:
        display_name = payload.display_name or payload.username
        work_hospital = payload.work_hospital or "待基线表填写"
        career_stage = payload.career_stage or CAREER_GRADUATE
        career_stage_other = payload.career_stage_other if career_stage == CAREER_OTHER else None
        license_years = payload.license_years if payload.license_years is not None else 0
        physician_title = payload.physician_title or "医学生"
    else:
        try:
            validated = UserProfileFields.model_validate(
                {
                    "display_name": payload.display_name,
                    "work_hospital": payload.work_hospital,
                    "physician_title": payload.physician_title,
                    "career_stage": payload.career_stage,
                    "career_stage_other": payload.career_stage_other,
                    "license_years": payload.license_years,
                }
            )
        except ValidationError as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                exc.errors(include_url=False, include_input=False),
            ) from exc
        display_name = validated.display_name
        work_hospital = validated.work_hospital
        career_stage = validated.career_stage
        career_stage_other = validated.career_stage_other
        license_years = validated.license_years
        physician_title = validated.physician_title

    exists = db.scalar(select(User).where(User.username == payload.username))
    if exists is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "用户名已被占用")

    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        display_name=display_name,
        work_hospital=work_hospital,
        career_stage=career_stage,
        career_stage_other=career_stage_other,
        license_years=license_years,
        physician_title=physician_title,
        role=ROLE_DOCTOR,
        is_active=1,
    )
    db.add(user)
    try:
        if settings.is_teaching_site:
            # 教学站：注册即随机入组（只在尚有名额的组之间抽取）
            from app.services.trial_arms import assign_trial_arm

            db.flush()
            assign_trial_arm(db, user)
        db.commit()
    except IntegrityError:
        db.rollback()
        # 以数据库唯一约束为最终防线，兜住并发注册同名用户的竞争窗口。
        exists_after_commit = db.scalar(select(User.id).where(User.username == payload.username))
        if exists_after_commit is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "用户名已被占用") from None
        raise
    db.refresh(user)

    # 注册成功即自动登录
    request.session.clear()
    request.session["user_id"] = user.id
    record_device_event(db, user_id=user.id, request=request, event_type="register")
    return user


@auth_router.post("/login", response_model=UserPublic)
def login(payload: UserLogin, request: Request, db: Session = Depends(get_db)) -> User:
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户名或密码错误")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "账号已被禁用")

    request.session.clear()
    request.session["user_id"] = user.id
    record_device_event(db, user_id=user.id, request=request, event_type="login")
    return user


@auth_router.post("/logout")
def logout(request: Request) -> dict[str, bool]:
    request.session.clear()
    return {"ok": True}


@auth_router.post("/password-reset", response_model=UserPublic)
def reset_password(
    payload: PasswordResetRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    if too_many_reset_failures(payload.username):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, RESET_RATE_LIMIT)

    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or not identities_match(user, payload.display_name, payload.work_hospital):
        record_reset_failure(payload.username)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, RESET_MISMATCH)
    if is_admin_account(user):
        record_reset_failure(payload.username)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, RESET_ADMIN_BLOCKED)
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "账号已被禁用")

    user.password_hash = hash_password(payload.new_password)
    db.commit()
    db.refresh(user)
    clear_reset_failures(payload.username)

    request.session.clear()
    request.session["user_id"] = user.id
    return user


@auth_router.get("/hospitals", response_model=HospitalList)
def list_hospitals(db: Session = Depends(get_db)) -> HospitalList:
    """注册/补资料时的医院建议；公开只返回已有医院全称。"""
    rows = db.scalars(
        select(User.work_hospital)
        .where(User.work_hospital.is_not(None), User.work_hospital != "")
        .distinct()
        .order_by(User.work_hospital)
    ).all()
    names: list[str] = []
    seen: set[str] = set()
    for raw in rows:
        name = " ".join(str(raw).split())
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        names.append(name)
    names.sort(key=lambda value: (value.casefold(), value))
    return HospitalList(hospitals=names)


@me_router.get("/me", response_model=UserPublic)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@me_router.patch("/me", response_model=UserPublic)
def update_me(
    payload: UserProfileUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    if not any(
        value is not None
        for value in (
            payload.display_name,
            payload.work_hospital,
            payload.physician_title,
            payload.career_stage,
            payload.career_stage_other,
            payload.license_years,
        )
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "请至少填写一项资料")

    if payload.display_name is not None:
        user.display_name = payload.display_name
    if payload.work_hospital is not None:
        user.work_hospital = payload.work_hospital
    if payload.physician_title is not None:
        user.physician_title = payload.physician_title
    if payload.career_stage is not None:
        user.career_stage = payload.career_stage
        if payload.career_stage != CAREER_OTHER:
            user.career_stage_other = None
    if payload.career_stage_other is not None:
        user.career_stage_other = payload.career_stage_other

    if user.career_stage == CAREER_OTHER and not (
        user.career_stage_other and user.career_stage_other.strip()
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "选择「其他」时请填写身份说明")

    if payload.license_years is not None:
        user.license_years = payload.license_years

    db.commit()
    db.refresh(user)
    return user
