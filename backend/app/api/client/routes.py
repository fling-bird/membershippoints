from __future__ import annotations
from app.api.client.schemas import MarketClaim
from pydantic import BaseModel, Field
from app.api.dependencies import current_account, refresh_session, token_pair
from app.api.schemas import LoginRequest, RefreshRequest
from app.api.serializers import points_summary, redemption_dict, task_capacity, task_config_data, task_dict
from app.database import get_db
from app.domain import claim_task, idempotent_response, request_redemption, utcnow, DomainError
from app.operations import record_observation
from app.models import AccountStatus, AdminUser, AuditLog, LoginAccount, PointsAccount, PointsLedger, Redemption, TaskOrder, TaskStatus
from app.pool import order_dict, sample_orders
from app.ratelimit import check_login_allowed, record_login_failure, reset_login_failures
from app.security import decode_token, verify_password
from fastapi import APIRouter, Depends, HTTPException, Header, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import Annotated
import jwt

router = APIRouter()

@router.post("/auth/login")
def client_login(body: LoginRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    ip = check_login_allowed(request, "client", body.username)
    if not body.device_id:
        raise HTTPException(400, detail={"code": "DEVICE_REQUIRED", "message": "缺少设备标识"})
    # Row lock: two devices logging in at once on an unbound account must not both bind.
    account = db.scalar(select(LoginAccount).where(LoginAccount.username == body.username).with_for_update())
    if not account or not verify_password(body.password, account.password_hash):
        record_login_failure("client", body.username)
        raise HTTPException(401, detail={"code": "BAD_CREDENTIALS", "message": "账号或密码错误"})
    reset_login_failures("client", body.username)
    if account.status != AccountStatus.ACTIVE:
        raise HTTPException(403, detail={"code": "ACCOUNT_DISABLED", "message": "账号已停用"})
    if account.device_id and account.device_id != body.device_id:
        raise HTTPException(409, detail={"code": "DEVICE_MISMATCH", "message": "该账号已绑定其他设备，请联系运营解绑"})
    if not account.device_id:
        account.device_id = body.device_id
    account.session_version += 1
    db.add(AuditLog(actor_type="ACCOUNT", actor_id=account.id, action="CLIENT_LOGIN", target_type="device", target_id=body.device_id, details={"ip": ip}))
    db.commit()
    return token_pair("client", account.id, account.session_version)


@router.post("/auth/refresh")
def refresh(body: RefreshRequest, db: Annotated[Session, Depends(get_db)]):
    return refresh_session(body.refresh_token, "client", db)


@router.get("/account/overview")
def overview(account: Annotated[LoginAccount, Depends(current_account)], db: Annotated[Session, Depends(get_db)]):
    from app.member_services import earnings
    from app.membership import membership_status
    now = utcnow()
    wallet = db.get(PointsAccount, account.id)
    return {
        **earnings(db,account.id),
        "username": account.username,
        **points_summary(wallet),
        **task_capacity(db, account, now),
        "task_config": task_config_data(db, include_preview=False),
        "membership": membership_status(db, account, wallet, now),
        "server_time": now,
    }


@router.post("/account/signin")
def signin(account: Annotated[LoginAccount, Depends(current_account)], db: Annotated[Session, Depends(get_db)]):
    from app.membership import daily_signin
    result = daily_signin(db, account.id)
    db.commit()
    return result


@router.post("/account/renewals")
def renew(
    account: Annotated[LoginAccount, Depends(current_account)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
):
    from app.membership import renew_account
    result = idempotent_response(db, f"renewal:{account.id}", idempotency_key, {}, lambda: renew_account(db, account.id))
    db.commit()
    return result


@router.get("/check-ins")
def available_tasks(account: Annotated[LoginAccount, Depends(current_account)], db: Annotated[Session, Depends(get_db)]):
    market = task_market(account, db)
    offer = next((item for item in market["items"] if item["claimable"]), None)
    return {
        **task_capacity(db, account, utcnow()),
        "next_task": {"duration_seconds": offer["duration_seconds"], "points": offer["points"]} if offer else None,
        "plan_paused": not market["configured"],
    }


@router.post("/check-ins/claim")
def claim_next(
    account: Annotated[LoginAccount, Depends(current_account)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
):
    def producer():
        return task_dict(claim_task(db, account.id))
    result = idempotent_response(db, f"claim:{account.id}", idempotency_key, {}, producer)
    db.commit()
    return result


@router.get("/task-market")
def task_market(account: Annotated[LoginAccount, Depends(current_account)], db: Annotated[Session, Depends(get_db)]):
    config = task_config_data(db, include_preview=False)
    now = utcnow()
    capacity = task_capacity(db, account, now)
    items = [{**order_dict(order), "active": False, "claimable": capacity["available_slots"] > 0}
             for order in sample_orders(db, config["market_size"])]
    if not items:
        record_observation(db,"EMPTY_MARKET"); db.commit()
    return {"items": items, "market_size": config["market_size"],
            "configured": config["configured"], "available_slots": capacity["available_slots"], "server_time": now}


@router.post("/task-market/{slot}/claim")
def claim_market_task(slot: int, body: MarketClaim, account: Annotated[LoginAccount, Depends(current_account)],
                      db: Annotated[Session, Depends(get_db)],
                      idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)]):
    payload = {"market_slot": slot, "config_revision": body.config_revision}
    def produce():
        task=claim_task(db, account.id, market_slot=slot, config_revision=body.config_revision)
        record_observation(db, 'CLAIM_SUCCESS')
        return task_dict(task)
    try:
        result = idempotent_response(db, f"market-claim:{account.id}", idempotency_key, payload, produce)
        db.commit()
    except DomainError as exc:
        db.rollback()
        record_observation(db,'CLAIM_CONFLICT' if exc.code=='ORDER_UNAVAILABLE' else 'CLAIM_FAILED')
        db.commit()
        raise

    return result


@router.post("/check-ins/{task_id}/claim")
def claim(
    task_id: int,
    account: Annotated[LoginAccount, Depends(current_account)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
):
    key = idempotency_key
    def producer():
        task = claim_task(db, account.id, task_id)
        return task_dict(task)
    result = idempotent_response(db, f"claim:{account.id}", key, {"task_id": task_id}, producer)
    db.commit()
    return result


@router.get("/check-ins/active")
def active_task(account: Annotated[LoginAccount, Depends(current_account)], db: Annotated[Session, Depends(get_db)]):
    now = utcnow()
    capacity = task_capacity(db, account, now)
    return {"items": capacity["active_tasks"], **capacity, "server_time": now}


@router.get("/check-ins/history")
def task_history(account: Annotated[LoginAccount, Depends(current_account)], db: Annotated[Session, Depends(get_db)], limit: int = Query(50, ge=1, le=200)):
    tasks = db.scalars(select(TaskOrder).where(TaskOrder.account_id == account.id, TaskOrder.status.in_([TaskStatus.COMPLETED, TaskStatus.EXPIRED, TaskStatus.CANCELLED])).order_by(TaskOrder.id.desc()).limit(limit)).all()
    return {"items": [task_dict(t) for t in tasks]}


@router.get("/points/ledger")
def ledger(account: Annotated[LoginAccount, Depends(current_account)], db: Annotated[Session, Depends(get_db)], limit: int = Query(100, ge=1, le=500)):
    items = db.scalars(select(PointsLedger).where(PointsLedger.account_id == account.id).order_by(PointsLedger.id.desc()).limit(limit)).all()
    return {"items": [{"id": x.id, "type": x.entry_type.value, "points": x.points, "available_delta": x.available_delta, "frozen_delta": x.frozen_delta, "created_at": x.created_at} for x in items]}


class RedemptionCreate(BaseModel):
    product_id: int = Field(gt=0)


@router.post("/points/redemptions")
def create_redemption(
    body: RedemptionCreate,
    account: Annotated[LoginAccount, Depends(current_account)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
):
    def producer():
        return redemption_dict(request_redemption(db, account.id, body.product_id))
    result = idempotent_response(db, f"redemption:{account.id}", idempotency_key, body.model_dump(), producer)
    db.commit()
    return result


@router.get("/points/redemptions")
def list_redemptions(account: Annotated[LoginAccount, Depends(current_account)], db: Annotated[Session, Depends(get_db)]):
    items = db.scalars(select(Redemption).where(Redemption.account_id == account.id).order_by(Redemption.id.desc())).all()
    return {"items": [redemption_dict(x) for x in items]}
