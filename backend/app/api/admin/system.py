from __future__ import annotations
from app.api.admin.common import audit_dict, page_result, paginate
from app.api.admin.schemas import AdminCreate, AdminStatusUpdate, AdminUpdate, ExportRecord
from app.api.dependencies import current_admin, require_permission
from app.database import get_db
from app.models import AdminUser, AuditLog, Role, BusinessLine, BusinessLeader
from app.api.admin.business import assignment
from app.security import hash_password
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from typing import Annotated

admin_router = APIRouter()

@admin_router.get("/roles")
def list_roles(_: Annotated[AdminUser, Depends(require_permission("admin:write"))], db: Annotated[Session, Depends(get_db)]):
    items = db.scalars(select(Role).order_by(Role.id)).all()
    return {"items": [{"id": x.id, "code": x.code, "name": x.name, "permissions": x.permissions} for x in items]}


@admin_router.get("/admins")
def list_admins(_: Annotated[AdminUser, Depends(require_permission("admin:write"))], db: Annotated[Session, Depends(get_db)]):
    items = db.scalars(select(AdminUser).order_by(AdminUser.id)).all()
    lines = {x.id: x.name for x in db.scalars(select(BusinessLine))}
    leaders = {x.id: x.name for x in db.scalars(select(BusinessLeader))}
    return {"items": [{"business_line_id": x.business_line_id, "business_leader_id": x.business_leader_id, "business_line_name": lines.get(x.business_line_id), "business_leader_name": leaders.get(x.business_leader_id), "id": x.id, "username": x.username, "role": x.role.code, "role_name": x.role.name, "is_active": x.is_active, "created_at": x.created_at} for x in items]}


@admin_router.post("/admins")
def create_admin_user(body: AdminCreate, actor: Annotated[AdminUser, Depends(require_permission("admin:write"))], db: Annotated[Session, Depends(get_db)]):
    role = db.scalar(select(Role).where(Role.code == body.role_code))
    if not role:
        raise HTTPException(400, detail="unknown role")
    if db.scalar(select(AdminUser).where(AdminUser.username == body.username)):
        raise HTTPException(409, detail="username already exists")
    assignment(db, body.business_line_id, body.business_leader_id)
    item = AdminUser(business_line_id=body.business_line_id, business_leader_id=body.business_leader_id, username=body.username, password_hash=hash_password(body.password), role_id=role.id)
    db.add(item); db.flush()
    db.add(AuditLog(actor_type="ADMIN", actor_id=actor.id, action="ADMIN_CREATED", target_type="admin_user", target_id=str(item.id), details={"role": role.code, "business_line_id": item.business_line_id, "business_leader_id": item.business_leader_id}))
    db.commit()
    return {"id": item.id, "username": item.username, "role": role.code}


@admin_router.patch("/admins/{admin_id}")
def edit_admin_user(admin_id: int, body: AdminUpdate, actor: Annotated[AdminUser, Depends(require_permission("admin:write"))], db: Annotated[Session, Depends(get_db)]):
    item = db.scalar(select(AdminUser).where(AdminUser.id == admin_id).with_for_update().execution_options(populate_existing=True))
    if not item:
        raise HTTPException(404, detail="用户不存在")
    role = db.scalar(select(Role).where(Role.code == body.role_code))
    if not role:
        raise HTTPException(400, detail="角色不存在")
    if item.id == actor.id and role.id != item.role_id:
        raise HTTPException(409, detail="不能修改当前登录用户的角色")
    if db.scalar(select(AdminUser.id).where(AdminUser.username == body.username, AdminUser.id != admin_id)):
        raise HTTPException(409, detail="登录名已存在")
    before = {"username": item.username, "role_id": item.role_id, "business_line_id": item.business_line_id, "business_leader_id": item.business_leader_id}
    line_id = body.business_line_id if "business_line_id" in body.model_fields_set else item.business_line_id
    leader_id = body.business_leader_id if "business_leader_id" in body.model_fields_set else (item.business_leader_id if line_id == item.business_line_id else None)
    assignment(db, line_id, leader_id)
    item.business_line_id, item.business_leader_id = line_id, leader_id
    item.username = body.username
    item.role_id = role.id
    if body.password:
        item.password_hash = hash_password(body.password)
    item.session_version += 1
    db.add(AuditLog(actor_type="ADMIN", actor_id=actor.id, action="ADMIN_UPDATED", target_type="admin_user", target_id=str(item.id), details={"before": before, "after": {"username": item.username, "role": role.code, "business_line_id": item.business_line_id, "business_leader_id": item.business_leader_id}, "password_changed": body.password is not None}))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail="登录名已存在")
    return {"id": item.id, "username": item.username, "role": role.code}


@admin_router.patch("/admins/{admin_id}/status")
def update_admin_status(admin_id: int, body: AdminStatusUpdate, actor: Annotated[AdminUser, Depends(require_permission("admin:write"))], db: Annotated[Session, Depends(get_db)]):
    item = db.scalar(select(AdminUser).where(AdminUser.id == admin_id).with_for_update().execution_options(populate_existing=True))
    if not item:
        raise HTTPException(404, detail="admin not found")
    if item.id == actor.id and not body.is_active:
        raise HTTPException(409, detail="cannot disable current admin")
    item.is_active = body.is_active
    item.session_version += 1
    db.add(AuditLog(actor_type="ADMIN", actor_id=actor.id, action="ADMIN_STATUS_CHANGED", target_type="admin_user", target_id=str(item.id), details={"is_active": body.is_active}))
    db.commit()
    return {"id": item.id, "is_active": item.is_active}


@admin_router.post("/exports")
def record_export(body: ExportRecord, admin: Annotated[AdminUser, Depends(current_admin)], db: Annotated[Session, Depends(get_db)]):
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="DATA_EXPORTED", target_type="export", target_id=body.name, details={"name": body.name, "rows": body.rows}))
    db.commit()
    return {"ok": True}


@admin_router.get("/audit-logs")
def audit_logs(
    _: Annotated[AdminUser, Depends(require_permission("audit:read"))],
    db: Annotated[Session, Depends(get_db)],
    action: str | None = None,
    actor_type: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
):
    stmt = select(AuditLog).order_by(AuditLog.id.desc())
    if action:
        stmt = stmt.where(AuditLog.action.like(f"%{action.strip().upper()}%"))
    if actor_type:
        stmt = stmt.where(AuditLog.actor_type == actor_type)
    rows, total = paginate(db, stmt, page, page_size)
    admin_names = dict(db.execute(select(AdminUser.id, AdminUser.username)).all())
    return page_result([
        audit_dict(row[0]) | {"actor_name": admin_names.get(row[0].actor_id) if row[0].actor_type == "ADMIN" else None}
        for row in rows
    ], total, page, page_size)
