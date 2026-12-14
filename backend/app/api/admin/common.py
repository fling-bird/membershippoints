from __future__ import annotations
from app.api.serializers import points_summary
from app.domain import check_account_prefix
from app.models import AccountStatus, AuditLog, Customer, LoginAccount, PointsAccount, PointsAdjustment
from app.security import decrypt_pii, mask_id_number, mask_phone
from fastapi import HTTPException
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session



def paginate(db: Session, stmt, page: int, page_size: int):
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.execute(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return rows, total


def clean_tags(tags: list[str] | None) -> list[str]:
    return list(dict.fromkeys(tag.strip() for tag in (tags or []) if tag.strip()))[:10]


def customer_dict(customer: Customer, stats: dict | None = None) -> dict:
    stats = stats or {}
    return {
        "id": customer.id,
        "name": customer.name,
        "phone": mask_phone(decrypt_pii(customer.phone_encrypted)),
        "id_number": mask_id_number(decrypt_pii(customer.id_number_encrypted)),
        "province": customer.province, "city": customer.city,
        "notes": customer.notes,
        "tags": customer.tags or [],
        "account_prefix": customer.account_prefix,
        "account_seq": customer.account_seq,
        "created_at": customer.created_at,
        "updated_at": customer.updated_at,
        "account_count": int(stats.get("account_count") or 0),
        "active_account_count": int(stats.get("active_account_count") or 0),
        "total_points": int(stats.get("total_points") or 0),
        "issued_points": int(stats.get("issued_points") or 0),
        "available_points": int(stats.get("available_points") or 0),
        "redeemed_points": int(stats.get("redeemed_points") or 0),
    }


def customer_stats_subquery():
    return (
        select(
            LoginAccount.customer_id.label("customer_id"),
            func.count(LoginAccount.id).label("account_count"),
            func.sum(case((LoginAccount.status == AccountStatus.ACTIVE, 1), else_=0)).label("active_account_count"),
            func.sum(PointsAccount.total_points).label("total_points"),
            func.sum(PointsAccount.issued_points).label("issued_points"),
            func.sum(PointsAccount.available_points).label("available_points"),
            func.sum(PointsAccount.redeemed_points).label("redeemed_points"),
        )
        .join(PointsAccount, PointsAccount.account_id == LoginAccount.id)
        .group_by(LoginAccount.customer_id)
        .subquery()
    )


def ensure_prefix_available(db: Session, prefix: str, exclude_customer_id: int | None = None) -> None:
    result = check_account_prefix(db, prefix, exclude_customer_id)
    if not result["available"]:
        raise HTTPException(409, detail={"code": "PREFIX_UNAVAILABLE", "message": result["reason"]})


def account_dict(x: LoginAccount) -> dict:
    return {
        "id": x.id, "customer_id": x.customer_id, "customer_name": x.customer.name, "username": x.username,
        "start_at": x.start_at, "created_at": x.created_at, "status": x.status.value, "device_bound": bool(x.device_id),
        "max_active_tasks": x.max_active_tasks,
        "password_recorded": bool(x.password_encrypted),
        "plan_id": x.plan_id, "plan_name": x.plan.name, "plan_mode": x.plan.mode.value,
        "expires_at": x.expires_at,
        **points_summary(x.points_account),
    }


def audit_dict(x: AuditLog) -> dict:
    return {"id": x.id, "actor_type": x.actor_type, "actor_id": x.actor_id, "action": x.action, "target_type": x.target_type, "target_id": x.target_id, "details": x.details, "created_at": x.created_at}


def account_filter(q: str | None):
    if not q:
        return []
    return [or_(LoginAccount.username.like(f"%{q.strip()}%"), Customer.name.like(f"%{q.strip()}%"))]


def page_result(items: list, total: int, page: int, page_size: int, **extra) -> dict:
    return {"items": items, "total": total, "page": page, "page_size": page_size} | extra


def adjustment_dict(item: PointsAdjustment, names: dict) -> dict:
    return {
        "id": item.id, "account_id": item.account_id, "username": item.account.username, "customer_name": item.account.customer.name,
        "delta_points": item.delta_points, "reason": item.reason, "status": item.status.value,
        "requested_by": item.requested_by, "requested_by_name": names.get(item.requested_by),
        "reviewed_by": item.reviewed_by, "reviewed_by_name": names.get(item.reviewed_by),
        "review_note": item.review_note, "created_at": item.created_at, "reviewed_at": item.reviewed_at,
        "available_points": item.account.points_account.available_points,
    }


def pool_config_data(settings):
    return {key: getattr(settings, key) for key in ('pool_target', 'pool_low', 'pool_batch', 'pool_auto',
            'pool_refilling', 'pool_last_run', 'pool_last_error')}
