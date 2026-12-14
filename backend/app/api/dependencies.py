from __future__ import annotations
from app.database import get_db
from app.models import AccountStatus, AdminUser, LoginAccount
from app.permissions import has_permission
from app.security import create_token, decode_token
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from typing import Annotated
import jwt

bearer = HTTPBearer(auto_error=False)

def token_pair(kind: str, actor_id: int, session_version: int = 1) -> dict:
    subject = f"{kind}:{actor_id}"
    extra = {"kind": kind, "sv": session_version}
    return {
        "access_token": create_token(subject, "access", extra),
        "refresh_token": create_token(subject, "refresh", extra),
        "token_type": "bearer",
    }


def _payload(credentials: HTTPAuthorizationCredentials | None) -> dict:
    if not credentials:
        raise HTTPException(401, detail={"code": "AUTH_REQUIRED", "message": "请先登录"})
    try:
        return decode_token(credentials.credentials)
    except jwt.PyJWTError:
        raise HTTPException(401, detail={"code": "TOKEN_INVALID", "message": "登录已失效"})


def current_account(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> LoginAccount:
    payload = _payload(credentials)
    if payload.get("kind") != "client":
        raise HTTPException(403, detail="client token required")
    account = db.get(LoginAccount, int(payload["sub"].split(":")[1]))
    if not account or account.status != AccountStatus.ACTIVE or account.session_version != payload.get("sv"):
        raise HTTPException(401, detail="account unavailable")
    return account


def current_admin(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminUser:
    payload = _payload(credentials)
    if payload.get("kind") != "admin":
        raise HTTPException(403, detail="admin token required")
    admin = db.get(AdminUser, int(payload["sub"].split(":")[1]))
    if not admin or not admin.is_active or admin.session_version != payload.get("sv"):
        raise HTTPException(401, detail="admin unavailable")
    return admin


def require_permission(permission: str):
    def checker(admin: Annotated[AdminUser, Depends(current_admin)]) -> AdminUser:
        if not has_permission(admin.role.permissions, permission):
            raise HTTPException(403, detail={"code": "FORBIDDEN", "message": "权限不足"})
        return admin
    return checker


def refresh_session(refresh_token: str, expected_kind: str, db: Session) -> dict:
    try:
        payload = decode_token(refresh_token, "refresh")
        kind, actor_id = payload["sub"].split(":", 1)
        if kind != expected_kind or payload.get("kind") != expected_kind:
            raise HTTPException(403, detail={"code": "TOKEN_SCOPE", "message": "登录凭据不属于此入口"})
        actor = db.get(LoginAccount if kind == "client" else AdminUser, int(actor_id))
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401, detail={"code": "TOKEN_INVALID", "message": "登录已失效，请重新登录"})
    enabled = actor and (actor.status == AccountStatus.ACTIVE if kind == "client" else actor.is_active)
    if not enabled or actor.session_version != payload.get("sv"):
        raise HTTPException(401, detail={"code": "SESSION_EXPIRED", "message": "登录已失效，请重新登录"})
    return token_pair(kind, actor.id, actor.session_version)
