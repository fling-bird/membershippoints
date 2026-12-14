from __future__ import annotations
from app.api.dependencies import current_admin, refresh_session, token_pair
from app.api.schemas import LoginRequest, RefreshRequest
from app.database import get_db
from app.models import AdminUser, AuditLog
from app.ratelimit import check_login_allowed, record_login_failure, reset_login_failures
from app.security import verify_password
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import Annotated

admin_router = APIRouter()

@admin_router.post("/auth/login")
def admin_login(body: LoginRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    ip = check_login_allowed(request, "admin", body.username)
    admin = db.scalar(select(AdminUser).where(AdminUser.username == body.username))
    if not admin or not verify_password(body.password, admin.password_hash) or not admin.is_active:
        record_login_failure("admin", body.username)
        raise HTTPException(401, detail={"code": "BAD_CREDENTIALS", "message": "账号或密码错误"})
    reset_login_failures("admin", body.username)
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="ADMIN_LOGIN", target_type="admin_user", target_id=str(admin.id), details={"ip": ip}))
    db.commit()
    return token_pair("admin", admin.id, admin.session_version) | {
        "user": {"id": admin.id, "username": admin.username, "role": admin.role.code, "role_name": admin.role.name, "permissions": admin.role.permissions}
    }


@admin_router.get("/me")
def admin_me(admin: Annotated[AdminUser, Depends(current_admin)]):
    return {"id": admin.id, "username": admin.username, "role": admin.role.code, "role_name": admin.role.name, "permissions": admin.role.permissions}


@admin_router.post("/auth/refresh")
def admin_refresh(body: RefreshRequest, db: Annotated[Session, Depends(get_db)]):
    return refresh_session(body.refresh_token, "admin", db)
