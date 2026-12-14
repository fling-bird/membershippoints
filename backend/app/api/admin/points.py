from __future__ import annotations
from app.api.admin.common import account_filter, adjustment_dict, page_result, paginate
from app.api.admin.schemas import AdjustmentCreate, RedemptionReview
from app.api.dependencies import require_permission
from app.api.serializers import redemption_dict
from app.database import get_db
from app.domain import apply_points_adjustment, review_redemption, idempotent_response
from app.models import AdjustmentStatus, AdminUser, Customer, LedgerType, LoginAccount, PointsAdjustment, PointsLedger, Redemption, RedemptionStatus
from fastapi import APIRouter, Depends, HTTPException, Query, Header
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import Annotated

admin_router = APIRouter()

@admin_router.get("/ledger")
def admin_ledger(
    _: Annotated[AdminUser, Depends(require_permission("ledger:read"))],
    db: Annotated[Session, Depends(get_db)],
    account_id: int | None = None,
    entry_type: LedgerType | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
):
    stmt = (
        select(PointsLedger, LoginAccount.username, Customer.name)
        .join(LoginAccount, LoginAccount.id == PointsLedger.account_id)
        .join(Customer, Customer.id == LoginAccount.customer_id)
        .where(*account_filter(q))
        .order_by(PointsLedger.id.desc())
    )
    if account_id:
        stmt = stmt.where(PointsLedger.account_id == account_id)
    if entry_type:
        stmt = stmt.where(PointsLedger.entry_type == entry_type)
    rows, total = paginate(db, stmt, page, page_size)
    return page_result([{
        "id": x.id, "account_id": x.account_id, "username": username, "customer_name": name,
        "type": x.entry_type.value, "points": x.points,
        "available_delta": x.available_delta, "frozen_delta": x.frozen_delta,
        "business_key": x.business_key, "note": x.note, "created_at": x.created_at,
    } for x, username, name in rows], total, page, page_size)


@admin_router.get("/points/redemptions")
def admin_redemptions(
    _: Annotated[AdminUser, Depends(require_permission("redemption:read"))],
    db: Annotated[Session, Depends(get_db)],
    status: RedemptionStatus | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
):
    stmt = (
        select(Redemption, LoginAccount.username, Customer.name)
        .join(LoginAccount, LoginAccount.id == Redemption.account_id)
        .join(Customer, Customer.id == LoginAccount.customer_id)
        .where(*account_filter(q))
        .order_by(Redemption.id.desc())
    )
    if status:
        stmt = stmt.where(Redemption.status == status)
    rows, total = paginate(db, stmt, page, page_size)
    counts = dict(db.execute(select(Redemption.status, func.count()).group_by(Redemption.status)).all())
    return page_result(
        [redemption_dict(x) | {"username": username, "customer_name": name} for x, username, name in rows],
        total, page, page_size, status_counts={key.value: value for key, value in counts.items()},
    )


@admin_router.post("/points/redemptions/{redemption_id}/review")
def admin_review_redemption(redemption_id: int, body: RedemptionReview, admin: Annotated[AdminUser, Depends(require_permission("redemption:read"))], db: Annotated[Session, Depends(get_db)]):
    from app.permissions import has_permission
    required="redemption:complete" if body.action=="complete" else "redemption:write"
    if not has_permission(admin.role.permissions,required):
        raise HTTPException(403,detail="没有执行此兑换操作的权限")
    try:
        item = review_redemption(db, redemption_id, admin.id, body.action, body.note, body.reference_no)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if body.action == "complete":
            raise HTTPException(409, detail={"code": "REFERENCE_NO_EXISTS", "message": "该兑换单号已被使用"}) from exc
        raise
    return redemption_dict(item)


@admin_router.get("/adjustments")
def list_adjustments(
    _: Annotated[AdminUser, Depends(require_permission("adjustment:read"))],
    db: Annotated[Session, Depends(get_db)],
    status: AdjustmentStatus | None = None,
    account_id: int | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
):
    stmt = select(PointsAdjustment).order_by(PointsAdjustment.id.desc())
    if status:
        stmt = stmt.where(PointsAdjustment.status == status)
    if account_id:
        stmt = stmt.where(PointsAdjustment.account_id == account_id)
    rows, total = paginate(db, stmt, page, page_size)
    names = dict(db.execute(select(AdminUser.id, AdminUser.username)).all())
    counts = dict(db.execute(select(PointsAdjustment.status, func.count()).group_by(PointsAdjustment.status)).all())
    return page_result([adjustment_dict(row[0], names) for row in rows], total, page, page_size, status_counts={key.value: value for key, value in counts.items()})


@admin_router.post("/adjustments")
def create_adjustment(body: AdjustmentCreate, admin: Annotated[AdminUser, Depends(require_permission("adjustment:write"))], db: Annotated[Session, Depends(get_db)], key: Annotated[str, Header(alias="Idempotency-Key",min_length=8,max_length=128)]):
    def produce():
        item = apply_points_adjustment(db, body.account_id, body.delta_points, body.reason, admin.id)
        return adjustment_dict(item, {admin.id: admin.username})
    result=idempotent_response(db,f"adjustment:{admin.id}",key,body.model_dump(),produce)
    db.commit()
    return result
