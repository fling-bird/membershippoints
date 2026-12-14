from __future__ import annotations
from app.api.admin.common import account_dict, audit_dict, clean_tags, customer_dict, customer_stats_subquery, ensure_prefix_available, paginate
from app.api.admin.schemas import AccountBatchCreate, CustomerCreate, CustomerUpdate
from app.api.dependencies import require_permission
from app.database import get_db
from app.domain import check_account_prefix, ensure_default_plan, open_prefixed_accounts, utcnow, idempotent_response
from app.models import AdminUser, AuditLog, Customer, LoginAccount, PlanStatus
from app.security import decrypt_pii, encrypt_pii, pii_hash
from datetime import timezone
import json
from fastapi import APIRouter, Depends, HTTPException, Query, Header
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import Annotated, Literal

STAT_KEYS = ("account_count", "active_account_count", "total_points", "issued_points", "available_points", "redeemed_points")

admin_router = APIRouter()

@admin_router.get("/customers/prefix-check")
def prefix_check(
    _: Annotated[AdminUser, Depends(require_permission("customer:read"))],
    db: Annotated[Session, Depends(get_db)],
    prefix: str = Query(min_length=1, max_length=32),
    exclude_id: int | None = None,
):
    return check_account_prefix(db, prefix, exclude_id)


@admin_router.post("/customers")
def create_customer(body: CustomerCreate, admin: Annotated[AdminUser, Depends(require_permission("customer:write"))], db: Annotated[Session, Depends(get_db)]):
    if db.scalar(select(Customer.id).where(Customer.id_number_hash == pii_hash(body.id_number))):
        raise HTTPException(409, detail={"code": "CUSTOMER_EXISTS", "message": "该身份证号已存在客户档案"})
    ensure_prefix_available(db, body.account_prefix)
    customer = Customer(
        name=body.name,
        phone_encrypted=encrypt_pii(body.phone), phone_hash=pii_hash(body.phone),
        id_number_encrypted=encrypt_pii(body.id_number), id_number_hash=pii_hash(body.id_number),
        province=(body.province or "").strip() or None,
        city=(body.city or "").strip() or None,
        notes=body.notes,
        tags=clean_tags(body.tags),
        account_prefix=body.account_prefix,
        account_seq=0,
    )
    db.add(customer)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, detail={"code": "PREFIX_UNAVAILABLE", "message": "该前缀刚被其他会员占用，请换一个"}) from exc
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="CUSTOMER_CREATED", target_type="customer", target_id=str(customer.id), details={"account_prefix": customer.account_prefix}))
    db.commit()
    return customer_dict(customer)


@admin_router.get("/customers")
def list_customers(
    _: Annotated[AdminUser, Depends(require_permission("customer:read"))],
    db: Annotated[Session, Depends(get_db)],
    q: str | None = None,
    tag: str | None = None,
    sort: Literal["-created_at", "created_at", "-total_points", "-account_count", "name"] = "-created_at",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
):
    stats = customer_stats_subquery()
    stmt = select(Customer, *[stats.c[key] for key in STAT_KEYS]).outerjoin(stats, stats.c.customer_id == Customer.id)
    if q:
        keyword = q.strip()
        stmt = stmt.where(or_(
            Customer.name.like(f"%{keyword}%"),
            Customer.account_prefix.like(f"%{keyword.lower()}%"),
            Customer.phone_hash == pii_hash(keyword),
        ))
    order = {
        "-created_at": Customer.id.desc(),
        "created_at": Customer.id.asc(),
        "-total_points": func.coalesce(stats.c.total_points, 0).desc(),
        "-account_count": func.coalesce(stats.c.account_count, 0).desc(),
        "name": Customer.name.asc(),
    }[sort]
    stmt = stmt.order_by(order, Customer.id.desc())
    if tag:
        if db.bind.dialect.name == "mysql":
            stmt = stmt.where(func.json_contains(Customer.tags, func.json_quote(tag)))
        else:
            each = func.json_each(Customer.tags).table_valued("value")
            stmt = stmt.where(select(each.c.value).where(each.c.value == tag).exists())
    rows, total = paginate(db, stmt, page, page_size)
    return {
        "items": [customer_dict(row[0], dict(zip(STAT_KEYS, row[1:]))) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@admin_router.get("/customers/{customer_id}")
def customer_detail(customer_id: int, _: Annotated[AdminUser, Depends(require_permission("customer:read"))], db: Annotated[Session, Depends(get_db)]):
    customer = db.get(Customer, customer_id)
    if not customer:
        raise HTTPException(404, detail="customer not found")
    stats = customer_stats_subquery()
    row = db.execute(select(*[stats.c[key] for key in STAT_KEYS]).where(stats.c.customer_id == customer_id)).first()
    accounts = db.scalars(select(LoginAccount).where(LoginAccount.customer_id == customer_id).order_by(LoginAccount.id)).all()
    account_ids = [item.id for item in accounts]
    logs = db.scalars(
        select(AuditLog).where(or_(
            (AuditLog.target_type == "customer") & (AuditLog.target_id == str(customer_id)),
            (AuditLog.target_type == "login_account") & (AuditLog.target_id.in_([str(x) for x in account_ids] or ["-"])),
        )).order_by(AuditLog.id.desc()).limit(50)
    ).all()
    return customer_dict(customer, dict(zip(STAT_KEYS, row)) if row else None) | {
        "accounts": [account_dict(item) for item in accounts],
        "audit_logs": [audit_dict(item) for item in logs],
    }


@admin_router.put("/customers/{customer_id}")
def update_customer(customer_id: int, body: CustomerUpdate, admin: Annotated[AdminUser, Depends(require_permission("customer:write"))], db: Annotated[Session, Depends(get_db)]):
    customer = db.get(Customer, customer_id)
    if not customer:
        raise HTTPException(404, detail="customer not found")
    changed = []
    if body.id_number is not None:
        duplicate = db.scalar(select(Customer.id).where(Customer.id_number_hash == pii_hash(body.id_number), Customer.id != customer_id))
        if duplicate:
            raise HTTPException(409, detail={"code": "CUSTOMER_EXISTS", "message": "该身份证号已存在其他客户档案"})
        customer.id_number_encrypted = encrypt_pii(body.id_number)
        customer.id_number_hash = pii_hash(body.id_number)
        changed.append("id_number")
    if body.phone is not None:
        customer.phone_encrypted = encrypt_pii(body.phone)
        customer.phone_hash = pii_hash(body.phone)
        changed.append("phone")
    if body.account_prefix is not None and body.account_prefix != customer.account_prefix:
        if customer.account_prefix:
            raise HTTPException(409, detail={"code": "PREFIX_LOCKED", "message": "账号前缀设置后不能修改"})
        ensure_prefix_available(db, body.account_prefix, customer_id)
        customer.account_prefix = body.account_prefix
        changed.append("account_prefix")
    if body.name is not None:
        customer.name = body.name
        changed.append("name")
    for field in ("province", "city"):
        if field in body.model_fields_set:
            setattr(customer, field, (getattr(body, field) or "").strip() or None)
            changed.append(field)
    if "notes" in body.model_fields_set:
        customer.notes = body.notes
        changed.append("notes")
    if body.tags is not None:
        customer.tags = clean_tags(body.tags)
        changed.append("tags")
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="CUSTOMER_UPDATED", target_type="customer", target_id=str(customer.id), details={"fields": changed}))
    db.commit()
    return customer_dict(customer)


@admin_router.get("/customers/{customer_id}/sensitive")
def reveal_customer_pii(customer_id: int, admin: Annotated[AdminUser, Depends(require_permission("pii:read"))], db: Annotated[Session, Depends(get_db)]):
    customer = db.get(Customer, customer_id)
    if not customer:
        raise HTTPException(404, detail="customer not found")
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="CUSTOMER_PII_VIEWED", target_type="customer", target_id=str(customer.id)))
    db.commit()
    return {"id": customer.id, "name": customer.name, "phone": decrypt_pii(customer.phone_encrypted), "id_number": decrypt_pii(customer.id_number_encrypted)}


@admin_router.post("/customers/{customer_id}/accounts/batch")
def batch_accounts(
    customer_id: int,
    body: AccountBatchCreate,
    admin: Annotated[AdminUser, Depends(require_permission("account:write"))],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
):
    customer = db.get(Customer, customer_id)
    if not customer:
        raise HTTPException(404, detail="customer not found")
    if body.plan_id is not None:
        raise HTTPException(410, detail="账号不再选择积分方案，请使用统一任务配置")
    def produce():
        plan = ensure_default_plan(db)
        if not plan or plan.status == PlanStatus.DRAFT:
            raise HTTPException(409, detail="published plan required")
        start_at = body.start_at or utcnow()
        if start_at.tzinfo is not None:
            start_at = start_at.astimezone(timezone.utc).replace(tzinfo=None)
        created = open_prefixed_accounts(db, customer_id, body.count, body.total_points, start_at, plan, max_active_tasks=body.max_active_tasks)
        credentials = [{"account_id": account.id, "username": account.username, "initial_password": password} for account, password in created]
        db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="BATCH_ACCOUNTS_CREATED", target_type="customer", target_id=str(customer_id), details={"count": body.count, "max_active_tasks": body.max_active_tasks, "plan_id": plan.id, "usernames": [item["username"] for item in credentials]}))
        # Credentials are encrypted at rest even in the replay record.
        return {"encrypted": encrypt_pii(json.dumps({"items": credentials, "warning": "请保存本次开户凭据；当前密码可在账号管理中授权查看"}, ensure_ascii=False))}
    result = idempotent_response(db, f"open-accounts:{admin.id}:{customer_id}", idempotency_key, body.model_dump(mode='json'), produce)
    db.commit()
    return json.loads(decrypt_pii(result['encrypted']))
