"""无感设备与登录轨迹记录（只记录、不拦登录，供事后质控核查）。"""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import UserDeviceLog

VISIT_DEDUP_WINDOW = timedelta(minutes=30)


def extract_client_ip(request: Request) -> str:
    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first[:64]
    if request.client and request.client.host:
        return str(request.client.host)[:64]
    return ""


def extract_device_id(request: Request) -> str:
    raw = (request.headers.get("x-device-id") or "").strip()
    return raw[:64]


def record_device_event(
    db: Session,
    *,
    user_id: int,
    request: Request,
    event_type: str = "visit",
) -> None:
    """无感写入设备/IP/UA 记录；异常吞掉绝不影响正常业务。"""
    try:
        device_id = extract_device_id(request)
        ip = extract_client_ip(request)
        ua = (request.headers.get("user-agent") or "").strip()[:256]
        if not device_id and not ip:
            return
        now = datetime.utcnow()
        if event_type == "visit":
            recent = db.scalar(
                select(UserDeviceLog.id)
                .where(
                    UserDeviceLog.user_id == user_id,
                    UserDeviceLog.device_id == device_id,
                    UserDeviceLog.ip_address == ip,
                    UserDeviceLog.created_at >= now - VISIT_DEDUP_WINDOW,
                )
                .limit(1)
            )
            if recent is not None:
                return
        db.add(
            UserDeviceLog(
                user_id=user_id,
                device_id=device_id,
                ip_address=ip,
                user_agent=ua,
                event_type=event_type[:24],
                created_at=now,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
