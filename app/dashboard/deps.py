from datetime import datetime

from fastapi import Depends, HTTPException, Request, status
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.configs.settings import get_settings
from app.database.models import Admin, DeviceFingerprint, LogEntry
from app.database.session import get_session
from app.services.rbac import admin_has_permission
from app.utils.security import constant_time_equal, decode_access_token, fingerprint_hash


async def enforce_admin_ip(request: Request) -> None:
    settings = get_settings()
    if not settings.admin_ips:
        return
    client_ip = request.client.host if request.client else ""
    if client_ip not in settings.admin_ips:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Dashboard access denied")


async def current_admin(
    request: Request,
    session: AsyncSession = Depends(get_session),
    _ip: None = Depends(enforce_admin_ip),
) -> Admin:
    token = request.cookies.get("admin_access_token")
    if not token:
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"})
    try:
        claims = decode_access_token(token)
    except JWTError as exc:
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"}) from exc
    admin = await session.scalar(select(Admin).where(Admin.id == int(claims["sub"]), Admin.is_active.is_(True)))
    if not admin:
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"})
    return admin


async def audit_dashboard_action(
    session: AsyncSession,
    request: Request,
    admin: Admin,
    event_type: str,
    message: str,
    payload: dict | None = None,
) -> None:
    client_ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    fp_hash = fingerprint_hash(client_ip, ua, request.headers.get("accept-language"))
    session.add(
        DeviceFingerprint(
            admin_id=admin.id,
            fingerprint_hash=fp_hash,
            ip_address=client_ip,
            user_agent=ua,
            timezone=request.headers.get("x-timezone"),
            metadata_json={"path": str(request.url.path)},
        )
    )
    session.add(LogEntry(event_type=event_type, admin_id=admin.id, message=message, payload=payload or {}))
    await session.commit()


def require_permission(permission_code: str):
    async def dependency(admin: Admin = Depends(current_admin), session: AsyncSession = Depends(get_session)) -> Admin:
        if not await admin_has_permission(session, admin, permission_code):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied")
        return admin

    return dependency


async def require_csrf(request: Request) -> None:
    cookie_token = request.cookies.get("csrf_token")
    form = await request.form()
    form_token = form.get("csrf_token")
    if not constant_time_equal(cookie_token, str(form_token) if form_token else None):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid CSRF token")
