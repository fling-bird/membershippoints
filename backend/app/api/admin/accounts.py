from __future__ import annotations
from app.api.admin.common import account_dict, paginate
from app.api.admin.schemas import AccountBatchAction, AccountPlanUpdate, AccountStatusUpdate, PasswordReset, TaskLimitUpdate
from app.api.dependencies import bearer, current_admin, require_permission
from app.api.serializers import points_summary
from app.database import get_db
from app.domain import make_password, utcnow
from datetime import timedelta
from app.models import AccountStatus, AdminUser, AuditLog, Customer, LoginAccount, PointsAccount, PointsCycle
from app.permissions import has_permission
from app.security import hash_password, encrypt_account_password, decrypt_account_password, verify_password
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from typing import Annotated, Literal

admin_router = APIRouter()

@admin_router.patch("/accounts/{account_id}/task-limit")
def update_task_limit(account_id: int, body: TaskLimitUpdate, db: Annotated[Session, Depends(get_db)], credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)]):
    admin = current_admin(credentials, db)
    if not has_permission(admin.role.permissions, "account:write"):
        raise HTTPException(403, detail="permission denied")
    account = db.scalar(select(LoginAccount).where(LoginAccount.id == account_id).with_for_update())
    if not account:
        raise HTTPException(404, detail="account not found")
    previous = account.max_active_tasks
    account.max_active_tasks = body.max_active_tasks
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="ACCOUNT_TASK_LIMIT_CHANGED", target_type="login_account", target_id=str(account.id), details={"before": previous, "after": body.max_active_tasks}))
    db.commit()
    return {"max_active_tasks": account.max_active_tasks}


@admin_router.get("/accounts")
def list_accounts(
    _: Annotated[AdminUser, Depends(require_permission("account:read"))],
    db: Annotated[Session, Depends(get_db)],
    customer_id: int | None = None,
    plan_id: int | None = None,
    status: AccountStatus | None = None,
    device: Literal["bound", "unbound"] | None = None,
    expiry: Literal["expired", "soon"] | None = None,
    q: str | None = None,
    sort: Literal["username", "-created_at", "-issued_points", "-total_points", "-available_points"] = "username",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
):
    filters = []
    if expiry:
        now = utcnow()
        filters.append(LoginAccount.expires_at <= now if expiry == "expired"
                       else LoginAccount.expires_at.between(now, now + timedelta(days=3)))
    if customer_id:
        filters.append(LoginAccount.customer_id == customer_id)
    if plan_id:
        filters.append(LoginAccount.plan_id == plan_id)
    if status:
        filters.append(LoginAccount.status == status)
    if device == "bound":
        filters.append(LoginAccount.device_id.is_not(None))
    elif device == "unbound":
        filters.append(LoginAccount.device_id.is_(None))
    if q:
        filters.append(or_(LoginAccount.username.like(f"%{q.strip()}%"), Customer.name.like(f"%{q.strip()}%")))
    base = (
        select(LoginAccount)
        .join(Customer, Customer.id == LoginAccount.customer_id)
        .join(PointsAccount, PointsAccount.account_id == LoginAccount.id)
        .where(*filters)
    )
    order = {
        "username": (Customer.id.desc(), LoginAccount.id.asc()),
        "-created_at": (LoginAccount.id.desc(),),
        "-issued_points": (PointsAccount.issued_points.desc(), LoginAccount.id),
        "-total_points": (PointsAccount.total_points.desc(), LoginAccount.id),
        "-available_points": (PointsAccount.available_points.desc(), LoginAccount.id),
    }[sort]
    rows, total = paginate(db, base.order_by(*order), page, page_size)
    summary = db.execute(
        select(
            func.coalesce(func.sum(PointsAccount.total_points), 0),
            func.coalesce(func.sum(PointsAccount.issued_points), 0),
            func.coalesce(func.sum(PointsAccount.available_points), 0),
            func.coalesce(func.sum(PointsAccount.frozen_points), 0),
            func.count(func.distinct(LoginAccount.customer_id)),
        )
        .select_from(LoginAccount)
        .join(Customer, Customer.id == LoginAccount.customer_id)
        .join(PointsAccount, PointsAccount.account_id == LoginAccount.id)
        .where(*filters)
    ).one()
    return {
        "items": [account_dict(row[0]) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": {
            "total_points": int(summary[0]), "issued_points": int(summary[1]),
            "available_points": int(summary[2]), "frozen_points": int(summary[3]), "customer_count": int(summary[4]),
        },
    }


@admin_router.post("/accounts/batch")
def batch_account_action(body: AccountBatchAction, admin: Annotated[AdminUser, Depends(require_permission("account:write"))], db: Annotated[Session, Depends(get_db)]):
    accounts = db.scalars(select(LoginAccount).where(LoginAccount.id.in_(body.ids)).order_by(LoginAccount.id).with_for_update().execution_options(populate_existing=True)).all()
    if len(accounts) != len(set(body.ids)):
        raise HTTPException(404, detail={"code": "ACCOUNT_NOT_FOUND", "message": "部分账号不存在"})
    credentials = []
    if body.action in {"enable", "disable"}:
        target = AccountStatus.ACTIVE if body.action == "enable" else AccountStatus.DISABLED
        for account in accounts:
            if account.status != target:
                account.status = target
                account.session_version += 1
    elif body.action == "switch_plan":
        raise HTTPException(410, detail="已取消方案切换，所有账号使用统一任务配置")
    else:
        for account in accounts:
            password = make_password()
            account.password_hash = hash_password(password)
            account.password_encrypted = encrypt_account_password(password)
            account.session_version += 1
            credentials.append({"account_id": account.id, "username": account.username, "initial_password": password})
    db.add(AuditLog(
        actor_type="ADMIN", actor_id=admin.id, action="ACCOUNTS_BATCH_" + body.action.upper(), target_type="login_account",
        target_id=",".join(str(x.id) for x in accounts)[:64], details={"ids": [x.id for x in accounts], "plan_id": body.plan_id},
    ))
    db.commit()
    return {"updated": len(accounts), "credentials": credentials}


@admin_router.post("/accounts/{account_id}/unbind-device")
def unbind_device(account_id: int, admin: Annotated[AdminUser, Depends(require_permission("account:write"))], db: Annotated[Session, Depends(get_db)]):
    account = db.scalar(select(LoginAccount).where(LoginAccount.id == account_id).with_for_update().execution_options(populate_existing=True))
    if not account:
        raise HTTPException(404, detail="account not found")
    account.device_id = None
    account.session_version += 1
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="DEVICE_UNBOUND", target_type="login_account", target_id=str(account_id)))
    db.commit()
    return {"ok": True}


@admin_router.post("/accounts/{account_id}/reset-password")
def reset_account_password(account_id: int, body: PasswordReset, admin: Annotated[AdminUser, Depends(require_permission("account:write"))], db: Annotated[Session, Depends(get_db)]):
    account = db.scalar(select(LoginAccount).where(LoginAccount.id == account_id).with_for_update().execution_options(populate_existing=True))
    if not account:
        raise HTTPException(404, detail="account not found")
    password = body.password or make_password()
    account.password_hash = hash_password(password)
    account.password_encrypted = encrypt_account_password(password)
    account.session_version += 1
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="ACCOUNT_PASSWORD_RESET", target_type="login_account", target_id=str(account_id)))
    db.commit()
    return {"account_id": account.id, "temporary_password": password, "warning": "新密码已生效，可在账号密码列授权查看"}


@admin_router.patch("/accounts/{account_id}/status")
def update_account_status(account_id: int, body: AccountStatusUpdate, admin: Annotated[AdminUser, Depends(require_permission("account:write"))], db: Annotated[Session, Depends(get_db)]):
    account = db.scalar(select(LoginAccount).where(LoginAccount.id == account_id).with_for_update().execution_options(populate_existing=True))
    if not account:
        raise HTTPException(404, detail="account not found")
    account.status = body.status
    account.session_version += 1
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="ACCOUNT_STATUS_CHANGED", target_type="login_account", target_id=str(account_id), details={"status": body.status.value}))
    db.commit()
    return {"id": account.id, "status": account.status.value}


@admin_router.post("/accounts/{account_id}/plan")
def change_account_plan(account_id: int, body: AccountPlanUpdate, admin: Annotated[AdminUser, Depends(require_permission("account:write"))], db: Annotated[Session, Depends(get_db)]):
    raise HTTPException(410, detail="已取消方案切换，所有账号使用统一任务配置")


@admin_router.get("/accounts/{account_id}/explain")
def explain_account(account_id: int, _: Annotated[AdminUser, Depends(require_permission("account:read"))], db: Annotated[Session, Depends(get_db)]):
    account = db.get(LoginAccount, account_id)
    if not account:
        raise HTTPException(404, detail="account not found")
    cycles = db.scalars(select(PointsCycle).where(PointsCycle.account_id == account_id).order_by(PointsCycle.cycle_index)).all()
    return {
        "account": {"id": account.id, "username": account.username, "start_at": account.start_at, "plan_id": account.plan_id, "plan_name": account.plan.name, "plan_mode": account.plan.mode.value, "expires_at": account.expires_at},
        "points": points_summary(account.points_account),
        "cycles": [{"index": x.cycle_index, "starts_at": x.starts_at, "ends_at": x.ends_at, "mode": x.mode, "quota_points": x.quota_points, "issued_points": x.issued_points, "task_quota": x.task_quota, "target_seconds": x.target_seconds, "credited_seconds": x.credited_seconds} for x in cycles],
    }


@admin_router.post('/accounts/{account_id}/password/reveal')
def reveal_account_password(account_id: int, admin: Annotated[AdminUser, Depends(require_permission('password:read'))], db: Annotated[Session, Depends(get_db)]):
    from cryptography.fernet import InvalidToken
    account = db.get(LoginAccount, account_id)
    if not account:
        raise HTTPException(404, detail='账号不存在')
    if not account.password_encrypted:
        raise HTTPException(409, detail={'code':'PASSWORD_NOT_RECORDED','message':'旧密码不可还原，请重置密码后查看'})
    try:
        password = decrypt_account_password(account.password_encrypted)
    except (InvalidToken, ValueError):
        raise HTTPException(503, detail='密码暂时无法解密，请检查服务端加密密钥配置')
    if not verify_password(password, account.password_hash):
        raise HTTPException(409, detail={'code':'PASSWORD_NOT_RECORDED','message':'密码记录已失效，请重置密码后查看'})
    db.add(AuditLog(actor_type='ADMIN',actor_id=admin.id,action='ACCOUNT_PASSWORD_VIEWED',target_type='login_account',target_id=str(account.id)))
    db.commit()
    return {'account_id':account.id,'password':password}
