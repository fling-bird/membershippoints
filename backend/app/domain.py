from __future__ import annotations

import calendar
import hashlib
import json
import re
import secrets
import string
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import (
    AdjustmentStatus,
    AuditLog,
    Customer,
    IdempotencyRecord,
    LedgerType,
    LoginAccount,
    OutboxEvent,
    PlanStatus,
    PointsAccount,
    PointsAdjustment,
    PointsCycle,
    PointsLedger,
    PointsPlan,
    Redemption,
    RedemptionStatus,
    TaskOrder,
    TaskSettings,
    MarketOrder,
    TaskStatus,
)
from .security import hash_password, encrypt_account_password


SHANGHAI = ZoneInfo("Asia/Shanghai")


class DomainError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def utcnow() -> datetime:
    return datetime.utcnow()


def aware_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def add_anchor_months(start_at: datetime, months: int) -> datetime:
    local = aware_utc(start_at).astimezone(SHANGHAI)
    month_index = local.year * 12 + local.month - 1 + months
    year, month0 = divmod(month_index, 12)
    month = month0 + 1
    day = min(local.day, calendar.monthrange(year, month)[1])
    boundary = local.replace(year=year, month=month, day=day)
    return boundary.astimezone(timezone.utc).replace(tzinfo=None)


def cycle_bounds(start_at: datetime, cycle_index: int) -> tuple[datetime, datetime]:
    return add_anchor_months(start_at, cycle_index - 1), add_anchor_months(start_at, cycle_index)


def cycle_index_at(start_at: datetime, moment: datetime) -> int:
    if moment < start_at:
        return 1
    index = max(1, (moment.year - start_at.year) * 12 + moment.month - start_at.month + 1)
    while moment >= add_anchor_months(start_at, index):
        index += 1
    while index > 1 and moment < add_anchor_months(start_at, index - 1):
        index -= 1
    return index


def plan_snapshot(plan: PointsPlan) -> dict:
    return {
        "plan_id": plan.id,
        "plan_version": plan.version,
        "name": plan.name,
        "mode": plan.mode.value,
        "monthly_ratio_bps": plan.monthly_ratio_bps,
        "duration_months": plan.duration_months,
        "tasks_per_cycle": plan.tasks_per_cycle,
        "task_hours": plan.task_hours,
        "cycle_hours": plan.cycle_hours,
        "stages": None,
        "task_points": plan.task_points,
    }


def ensure_default_plan(db: Session) -> PointsPlan:
    settings = db.scalar(select(TaskSettings).where(TaskSettings.id == 1).with_for_update(read=True).execution_options(populate_existing=True))
    plan = db.scalar(select(PointsPlan).where(PointsPlan.id == settings.plan_id).with_for_update(read=True).execution_options(populate_existing=True)) if settings and settings.plan_id else None
    if plan and plan.task_points and plan.status == PlanStatus.PUBLISHED:
        return plan
    raise DomainError("TASK_CONFIG_REQUIRED", "请先在后台设置统一任务时长和积分", 409)


def expire_old_available_tasks(db: Session, account_id: int, now: datetime) -> int:
    tasks = db.scalars(
        select(TaskOrder).join(PointsCycle, PointsCycle.id == TaskOrder.cycle_id).where(
            TaskOrder.account_id == account_id,
            TaskOrder.status == TaskStatus.AVAILABLE,
            PointsCycle.ends_at <= now,
        ).with_for_update()
    ).all()
    for task in tasks:
        task.status = TaskStatus.EXPIRED
    return len(tasks)


def ensure_cycle_and_tasks(db: Session, account: LoginAccount, cycle_index: int) -> PointsCycle:
    cycle = db.scalar(select(PointsCycle).where(PointsCycle.account_id == account.id, PointsCycle.cycle_index == cycle_index))
    if cycle:
        return cycle
    plan = account.plan or db.get(PointsPlan, account.plan_id)
    wallet = db.get(PointsAccount, account.id)
    starts_at, ends_at = cycle_bounds(account.start_at, cycle_index)
    quota_points, task_quota = 0, 0  # historical grouping only; no monthly limits
    snapshot = plan_snapshot(plan)
    cycle = PointsCycle(
        account_id=account.id,
        cycle_index=cycle_index,
        starts_at=starts_at,
        ends_at=ends_at,
        target_seconds=int((ends_at - starts_at).total_seconds()),
        mode=plan.mode.value,
        quota_points=quota_points,
        task_quota=task_quota,
        issued_points=0,
        plan_snapshot=snapshot,
    )
    db.add(cycle)
    db.flush()
    db.add(OutboxEvent(
        event_id=str(uuid.uuid4()), event_type="cycle.created", aggregate_id=str(cycle.id),
        payload={"account_id": account.id, "cycle_index": cycle_index, "quota_points": quota_points, "task_quota": task_quota},
    ))
    return cycle


def ensure_current_cycle(db: Session, account: LoginAccount, now: datetime | None = None) -> PointsCycle:
    now = now or utcnow()
    account = db.scalar(select(LoginAccount).where(LoginAccount.id == account.id).with_for_update())
    expire_old_available_tasks(db, account.id, now)
    index = cycle_index_at(account.start_at, now)
    return ensure_cycle_and_tasks(db, account, index)


def make_username() -> str:
    return "MP" + datetime.utcnow().strftime("%y%m%d") + "".join(secrets.choice(string.digits) for _ in range(8))


def make_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(12))


def create_login_account(
    db: Session,
    customer_id: int,
    total_points: int,
    start_at: datetime,
    username: str | None = None,
    password: str | None = None,
    plan: PointsPlan | None = None,
    max_active_tasks: int = 70,
) -> tuple[LoginAccount, str]:
    username = username or make_username()
    password = password or make_password()
    plan = plan or ensure_default_plan(db)
    if plan.status != PlanStatus.PUBLISHED or not plan.task_points:
        raise DomainError("PLAN_NOT_PUBLISHED", "请选择已发布的固定积分任务方案")
    if not 1 <= max_active_tasks <= 1000:
        raise DomainError("INVALID_TASK_LIMIT", "同时接单上限需为 1 到 1000")
    from .membership import initial_expiry
    account = LoginAccount(
        expires_at=initial_expiry(db, utcnow()),
        customer_id=customer_id,
        plan_id=plan.id,
        username=username,
        password_hash=hash_password(password),
        password_encrypted=encrypt_account_password(password),
        start_at=start_at,
        max_active_tasks=max_active_tasks,
    )
    db.add(account)
    db.flush()
    account.plan = plan
    db.add(PointsAccount(account_id=account.id, total_points=total_points))
    db.flush()
    ensure_cycle_and_tasks(db, account, 1)
    db.add(AuditLog(
        actor_type="ADMIN", actor_id=None, action="ACCOUNT_CREATED", target_type="login_account",
        target_id=str(account.id), details={"total_points": total_points, "plan_id": plan.id, "plan_mode": plan.mode.value},
    ))
    return account, password


PREFIX_PATTERN = re.compile(r"^[a-z][a-z0-9]{1,11}$")


def check_account_prefix(db: Session, prefix: str, exclude_customer_id: int | None = None) -> dict:
    if not PREFIX_PATTERN.fullmatch(prefix or ""):
        return {"prefix": prefix, "available": False, "reason": "前缀需 2-12 位，小写字母开头，只含小写字母和数字"}
    stmt = select(Customer).where(Customer.account_prefix == prefix)
    if exclude_customer_id:
        stmt = stmt.where(Customer.id != exclude_customer_id)
    owner = db.scalar(stmt)
    if owner:
        return {"prefix": prefix, "available": False, "reason": f"已被会员「{owner.name}」使用"}
    return {"prefix": prefix, "available": True, "reason": None}


def format_account_username(prefix: str, seq: int) -> str:
    return f"{prefix}_{seq:02d}"


def open_prefixed_accounts(
    db: Session,
    customer_id: int,
    count: int,
    total_points: int,
    start_at: datetime,
    plan: PointsPlan,
    max_active_tasks: int = 70,
) -> list[tuple[LoginAccount, str]]:
    customer = db.scalar(select(Customer).where(Customer.id == customer_id).with_for_update())
    if not customer:
        raise DomainError("CUSTOMER_NOT_FOUND", "会员不存在", 404)
    if not customer.account_prefix:
        raise DomainError("PREFIX_REQUIRED", "请先为该会员设置账号前缀", 409)
    created = []
    for _ in range(count):
        customer.account_seq += 1
        username = format_account_username(customer.account_prefix, customer.account_seq)
        created.append(create_login_account(db, customer.id, total_points, start_at, username=username, plan=plan, max_active_tasks=max_active_tasks))
    return created


def apply_points_adjustment(db: Session, account_id: int, delta_points: int, reason: str, admin_id: int) -> PointsAdjustment:
    if delta_points == 0:
        raise DomainError("ADJUSTMENT_ZERO", "调整积分不能为 0")
    account = db.scalar(select(LoginAccount).where(LoginAccount.id == account_id).with_for_update())
    if not account:
        raise DomainError("ACCOUNT_NOT_FOUND", "账号不存在", 404)
    wallet = db.scalar(select(PointsAccount).where(PointsAccount.account_id == account_id).with_for_update())
    if delta_points < 0 and wallet.available_points < -delta_points:
        raise DomainError("ADJUSTMENT_INSUFFICIENT", "可用积分不足，无法扣减", 409)
    before = wallet.available_points
    wallet.issued_points += delta_points
    wallet.available_points += delta_points
    now = utcnow()
    item = PointsAdjustment(
        account_id=account_id, delta_points=delta_points, reason=reason, status=AdjustmentStatus.APPROVED,
        requested_by=admin_id, reviewed_by=admin_id, reviewed_at=now,
    )
    db.add(item)
    db.flush()
    db.add(PointsLedger(
        account_id=account_id, entry_type=LedgerType.ADJUSTMENT, points=delta_points,
        available_delta=delta_points, business_key=f"adjustment:{item.id}", note=reason,
    ))
    db.add(AuditLog(
        actor_type="ADMIN", actor_id=admin_id, action="POINTS_ADJUSTED", target_type="login_account", target_id=str(account_id),
        details={"adjustment_id": item.id, "username": account.username, "delta_points": delta_points, "available_before": before, "available_after": wallet.available_points, "reason": reason},
    ))
    from .member_services import notify
    notify(db,account_id,f'adjustment:{item.id}','积分已调整',reason,delta_points)
    return item


def preview_next_task(db: Session, cycle: PointsCycle) -> dict | None:
    try:
        plan = ensure_default_plan(db)
    except DomainError:
        return None
    offer = market_offer(db.get(TaskSettings, 1), plan, 1)
    return {"duration_seconds": offer["duration_seconds"], "points": offer["points"], "remaining_tasks": None}


def market_offer(settings: TaskSettings, plan: PointsPlan, slot: int) -> dict:
    # Stable pseudo-random draws for a published configuration: browsing and
    # claiming must agree, even across API instances or browser refreshes.
    def draw(label: str, low: int, high: int) -> int:
        digest = hashlib.sha256(f"{settings.revision}:{slot}:{label}".encode()).digest()
        return low + int.from_bytes(digest, "big") % (high - low + 1)
    if settings.min_task_hours is not None:
        hours = draw("hours", settings.min_task_hours, settings.max_task_hours)
        unit_points = draw("unit_points", settings.min_unit_points, settings.max_unit_points)
        points = hours * unit_points
    else:
        hours, unit_points, points = plan.task_hours, None, plan.task_points
    return {"id": slot, "title": f"签到任务 {slot:03d}", "duration_seconds": hours * 3600,
            "unit_points": unit_points, "points": points}


def generate_next_task(db: Session, account: LoginAccount, cycle: PointsCycle, market_slot: int = 1) -> TaskOrder:
    plan = ensure_default_plan(db)
    offer = market_offer(db.get(TaskSettings, 1), plan, market_slot)
    sequence = db.scalar(select(func.max(TaskOrder.sequence)).where(TaskOrder.cycle_id == cycle.id)) or 0
    task = TaskOrder(
        account_id=account.id, cycle_id=cycle.id, sequence=sequence + 1,
        duration_seconds=offer["duration_seconds"], points=offer["points"],
        rule_snapshot={**plan_snapshot(plan), "task_hours": offer["duration_seconds"] // 3600,
                       "unit_points": offer["unit_points"], "task_points": offer["points"]},
    )
    db.add(task)
    db.flush()
    return task


def claim_task(db: Session, account_id: int, task_id: int | None = None, now: datetime | None = None, *, market_slot: int | None = None, config_revision: int | None = None) -> TaskOrder:
    now = now or utcnow()
    from .models import PlatformSettings
    platform = db.get(PlatformSettings, 1)
    if platform and platform.claim_paused:
        raise DomainError('CLAIM_PAUSED', platform.pause_message, 409)
    account = db.scalar(select(LoginAccount).where(LoginAccount.id == account_id).with_for_update().execution_options(populate_existing=True))
    if not account or account.status.value != "ACTIVE":
        raise DomainError("ACCOUNT_DISABLED", "账号不可用", 403)
    from .membership import ensure_active_period
    ensure_active_period(db, account, now)
    db.scalar(select(PointsAccount).where(PointsAccount.account_id == account_id).with_for_update())
    ensure_current_cycle(db, account, now)
    # Account row lock serializes claims. Due tasks release their slot even
    # when settlement is queued; rewards are settled independently and once.
    active_tasks = db.scalars(select(TaskOrder).where(
        TaskOrder.account_id == account_id, TaskOrder.status == TaskStatus.CLAIMED,
        TaskOrder.due_at > now,
    ).with_for_update().execution_options(populate_existing=True)).all()
    if len(active_tasks) >= account.max_active_tasks:
        raise DomainError("ACTIVE_TASK_LIMIT", "已达到同时接单上限，请等待任务到期", 409)
    if task_id is not None:
        raise DomainError("LEGACY_OFFER_UNAVAILABLE", "请从订单市场选择订单", 409)
    query = select(MarketOrder)
    if market_slot is None:
        query = query.where(MarketOrder.status == "AVAILABLE").order_by(MarketOrder.id).limit(1).with_for_update(skip_locked=True)
    else:
        query = query.where(MarketOrder.id == market_slot).with_for_update()
    order = db.scalar(query.execution_options(populate_existing=True))
    if not order or order.status != "AVAILABLE":
        raise DomainError("ORDER_UNAVAILABLE", "该订单已被领取或下架，请刷新选择其他订单", 409)
    if config_revision is not None and config_revision != order.config_revision:
        raise DomainError("MARKET_CHANGED", "订单信息不一致，请刷新后重试", 409)
    cycle = db.scalar(select(PointsCycle).where(PointsCycle.account_id == account_id).order_by(PointsCycle.cycle_index.desc()).with_for_update())
    sequence = db.scalar(select(func.max(TaskOrder.sequence)).where(TaskOrder.cycle_id == cycle.id)) or 0
    task = TaskOrder(account_id=account.id, cycle_id=cycle.id, sequence=sequence + 1,
        pool_order_id=order.id, duration_seconds=order.duration_seconds, points=order.points,
        rule_snapshot={"ip_line": order.ip_line, "task_type": order.task_type, "pool_order_id": order.id, "config_revision": order.config_revision,
                       "task_hours": order.duration_seconds // 3600, "unit_points": order.unit_points, "task_points": order.points})
    db.add(task)
    order.status = "CLAIMED"
    order.claimed_by = account.id
    order.claimed_at = now
    task.status = TaskStatus.CLAIMED
    task.claimed_at = now
    task.due_at = now + timedelta(seconds=task.duration_seconds)
    db.flush()
    db.add(OutboxEvent(
        event_id=str(uuid.uuid4()), event_type="task.claimed", aggregate_id=str(task.id),
        payload={"account_id": account_id, "due_at": task.due_at.isoformat(), "points": task.points},
    ))
    return task


def complete_task(db: Session, task_id: int, now: datetime | None = None) -> TaskOrder:
    now = now or utcnow()
    task_snapshot = db.get(TaskOrder, task_id)
    if not task_snapshot:
        raise DomainError("TASK_NOT_FOUND", "任务不存在", 404)
    account = db.scalar(
        select(LoginAccount).where(LoginAccount.id == task_snapshot.account_id).with_for_update()
    )
    points_account = db.scalar(select(PointsAccount).where(PointsAccount.account_id == account.id).with_for_update())
    cycle = db.scalar(select(PointsCycle).where(PointsCycle.id == task_snapshot.cycle_id).with_for_update())
    task = db.scalar(
        select(TaskOrder).where(TaskOrder.id == task_id).with_for_update().execution_options(populate_existing=True)
    )
    if task.status == TaskStatus.COMPLETED:
        return task
    if task.status != TaskStatus.CLAIMED or not task.due_at or now < task.due_at:
        raise DomainError("TASK_NOT_DUE", "任务尚未到期", 409)
    delta = max(0, task.points)
    remaining_seconds = max(0, cycle.target_seconds - cycle.credited_seconds)
    cycle.credited_seconds += min(task.duration_seconds, remaining_seconds)
    cycle.issued_points += delta
    points_account.issued_points += delta
    points_account.available_points += delta
    task.status = TaskStatus.COMPLETED
    task.completed_at = now
    task.issued_points = delta
    task.next_completion_retry_at = None
    task.last_completion_error = None
    if delta:
        db.add(PointsLedger(
            account_id=task.account_id,
            entry_type=LedgerType.CHECKIN_ISSUE,
            points=delta,
            available_delta=delta,
            task_id=task.id,
            business_key=f"task:{task.id}:issue",
        ))
    db.add(OutboxEvent(
        event_id=str(uuid.uuid4()), event_type="task.completed", aggregate_id=str(task.id),
        payload={"account_id": task.account_id, "points": delta},
    ))
    from .member_services import notify
    notify(db,task.account_id,f'task:{task.id}:completed','任务已完成',f'任务 #{task.id} 已入账，接单名额已释放。',delta,task_id=task.id,at=now)
    return task


def _as_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def shanghai_local(now: datetime | None = None) -> datetime:
    return aware_utc(now or utcnow()).astimezone(SHANGHAI)


def shanghai_month_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    local = shanghai_local(now)
    start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if local.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return _as_utc_naive(start), _as_utc_naive(end)


def _shift_month(local: datetime, months: int) -> datetime:
    index = local.year * 12 + local.month - 1 + months
    year, month0 = divmod(index, 12)
    return local.replace(year=year, month=month0 + 1, day=1, hour=0, minute=0, second=0, microsecond=0)


def stats_overview(db: Session, now: datetime | None = None) -> dict:
    now = now or utcnow()
    wallets = db.execute(select(
        func.coalesce(func.sum(PointsAccount.issued_points), 0),
        func.coalesce(func.sum(PointsAccount.available_points), 0),
        func.coalesce(func.sum(PointsAccount.frozen_points), 0),
        func.coalesce(func.sum(PointsAccount.redeemed_points), 0),
    )).one()
    issued, available, frozen, redeemed = map(int, wallets)
    day = _as_utc_naive(shanghai_local(now).replace(hour=0, minute=0, second=0, microsecond=0))
    month = _as_utc_naive(shanghai_local(now).replace(day=1, hour=0, minute=0, second=0, microsecond=0))
    return {
        "issued_points": issued, "available_points": available, "frozen_points": frozen,
        "redeemed_points": redeemed, "pending_redeem_points": available + frozen,
        "month_issued_points": int(db.scalar(select(func.coalesce(func.sum(PointsLedger.points), 0)).where(PointsLedger.entry_type == LedgerType.CHECKIN_ISSUE, PointsLedger.created_at >= month)) or 0),
        "active_accounts_7d": db.scalar(select(func.count(func.distinct(TaskOrder.account_id))).where(TaskOrder.completed_at >= now - timedelta(days=7))),
        "today_completed_tasks": db.scalar(select(func.count(TaskOrder.id)).where(TaskOrder.completed_at >= day)),
        "active_tasks": db.scalar(select(func.count(TaskOrder.id)).where(TaskOrder.status == TaskStatus.CLAIMED, TaskOrder.due_at > now)),
        "pending_settlement_tasks": db.scalar(select(func.count(TaskOrder.id)).where(TaskOrder.status == TaskStatus.CLAIMED, TaskOrder.due_at <= now)),
        "pending_redemptions": db.scalar(select(func.count(Redemption.id)).where(Redemption.status.in_([RedemptionStatus.SUBMITTED, RedemptionStatus.APPROVED]))),
        "paused_plans": db.scalar(select(func.count(PointsPlan.id)).where(PointsPlan.status == PlanStatus.PAUSED)),
        "customers": db.scalar(select(func.count(Customer.id))),
        "accounts": db.scalar(select(func.count(LoginAccount.id))),
    }


def stats_trend(db: Session, granularity: str = "day", span: int = 30, now: datetime | None = None) -> dict:
    if granularity not in {"day", "month"}:
        raise DomainError("INVALID_GRANULARITY", "granularity 仅支持 day 或 month")
    span = max(1, min(span, 366 if granularity == "day" else 60))
    now = now or utcnow()
    local = shanghai_local(now)
    if granularity == "day":
        start_local = local.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=span - 1)
        buckets = [(start_local + timedelta(days=index)).strftime("%Y-%m-%d") for index in range(span)]
    else:
        start_local = _shift_month(local.replace(day=1, hour=0, minute=0, second=0, microsecond=0), 1 - span)
        buckets = [_shift_month(start_local, index).strftime("%Y-%m") for index in range(span)]
    start_utc = _as_utc_naive(start_local)
    issued = {key: 0 for key in buckets}
    redeemed = {key: 0 for key in buckets}
    entries = db.scalars(select(PointsLedger).where(
        PointsLedger.entry_type.in_([LedgerType.CHECKIN_ISSUE, LedgerType.REDEEM_COMPLETE]),
        PointsLedger.created_at >= start_utc,
    )).all()
    for entry in entries:
        local_created = aware_utc(entry.created_at).astimezone(SHANGHAI)
        key = local_created.strftime("%Y-%m-%d" if granularity == "day" else "%Y-%m")
        if key not in issued:
            continue
        if entry.entry_type == LedgerType.CHECKIN_ISSUE:
            issued[key] += entry.points
        else:
            redeemed[key] += entry.points
    return {
        "granularity": granularity,
        "span": span,
        "items": [{"bucket": key, "issued_points": issued[key], "redeemed_points": redeemed[key]} for key in buckets],
    }


def request_redemption(db: Session, account_id: int, product_id: int | None = None) -> Redemption:
    from .member_services import policy
    from .models import RedemptionProduct, ServicePolicy
    policy_item=db.scalar(select(ServicePolicy).where(ServicePolicy.id==1).with_for_update())
    cfg=policy(db)
    if not policy_item or not cfg.get('redemption_enabled'):
        raise DomainError('REDEMPTION_CLOSED','积分商城暂未开放兑换。',409)
    product=db.scalar(select(RedemptionProduct).where(RedemptionProduct.id==product_id,RedemptionProduct.is_enabled.is_(True))) if product_id else None
    if not product:
        raise DomainError('REDEMPTION_PRODUCT_UNAVAILABLE','该商品暂不可兑换，请刷新后重试。',409)
    wallet = db.scalar(select(PointsAccount).where(PointsAccount.account_id == account_id).with_for_update())
    pending = db.scalar(select(Redemption).where(
        Redemption.account_id == account_id,
        Redemption.status.in_([RedemptionStatus.SUBMITTED, RedemptionStatus.APPROVED]),
    ).with_for_update())
    if pending:
        raise DomainError('REDEMPTION_PENDING','已有兑换申请正在处理，请完成或退回后再兑换。',409)
    if not wallet or wallet.available_points <= 0:
        raise DomainError("NO_AVAILABLE_POINTS", "暂无可兑换积分", 409)
    points = product.points
    if wallet.available_points < points:
        raise DomainError('INSUFFICIENT_POINTS','可用积分不足，无法兑换该商品。',409)
    redemption = Redemption(account_id=account_id, product_id=product.id, product_name=product.name,
                            points=points, status=RedemptionStatus.SUBMITTED)
    db.add(redemption)
    db.flush()
    wallet.available_points -= points
    wallet.frozen_points += points
    db.add(PointsLedger(
        account_id=account_id, entry_type=LedgerType.REDEEM_FREEZE, points=points,
        available_delta=-points, frozen_delta=points,
        redemption_id=redemption.id, business_key=f"redemption:{redemption.id}:freeze",
    ))
    return redemption


REDEMPTION_AUDIT_ACTIONS = {"approve": "REDEMPTION_APPROVED", "reject": "REDEMPTION_REJECTED", "complete": "REDEMPTION_COMPLETED"}


def review_redemption(db: Session, redemption_id: int, reviewer_id: int, action: str, note: str | None = None, reference_no: str | None = None) -> Redemption:
    account_id = db.scalar(select(Redemption.account_id).where(Redemption.id == redemption_id))
    if account_id is None:
        raise DomainError("REDEMPTION_NOT_FOUND", "积分兑换申请不存在", 404)
    # Match request_redemption: wallet first, then redemption, to avoid deadlocks.
    wallet = db.scalar(select(PointsAccount).where(PointsAccount.account_id == account_id).with_for_update().execution_options(populate_existing=True))
    redemption = db.scalar(select(Redemption).where(Redemption.id == redemption_id).with_for_update().execution_options(populate_existing=True))
    now = utcnow()
    if action == "approve":
        if redemption.status == RedemptionStatus.APPROVED:
            return redemption
        if redemption.status != RedemptionStatus.SUBMITTED:
            raise DomainError("INVALID_REDEMPTION_STATUS", "当前状态不能批准", 409)
        redemption.status = RedemptionStatus.APPROVED
        redemption.reviewer_id = reviewer_id
        redemption.reviewed_at = now
    elif action == "reject":
        if redemption.status == RedemptionStatus.REJECTED:
            return redemption
        if redemption.status not in (RedemptionStatus.SUBMITTED, RedemptionStatus.APPROVED):
            raise DomainError("INVALID_REDEMPTION_STATUS", "仅待审核或已批准申请可退回", 409)
        redemption.status = RedemptionStatus.REJECTED
        redemption.reviewer_id = reviewer_id
        redemption.reviewed_at = now
        wallet.frozen_points -= redemption.points
        wallet.available_points += redemption.points
        db.add(PointsLedger(
            account_id=redemption.account_id, entry_type=LedgerType.REDEEM_RETURN,
            points=redemption.points, available_delta=redemption.points,
            frozen_delta=-redemption.points, redemption_id=redemption.id,
            business_key=f"redemption:{redemption.id}:return",
        ))
    elif action == "complete":
        if redemption.status == RedemptionStatus.COMPLETED:
            return redemption
        if redemption.status != RedemptionStatus.APPROVED:
            raise DomainError("INVALID_REDEMPTION_STATUS", "仅已批准申请可登记兑换完成", 409)
        reference_no = (reference_no or "").strip()
        if not reference_no:
            raise DomainError("REFERENCE_NO_REQUIRED", "请填写兑换单号")
        duplicate = db.scalar(select(Redemption.id).where(
            Redemption.reference_no == reference_no,
            Redemption.id != redemption.id,
        ))
        if duplicate:
            raise DomainError("REFERENCE_NO_EXISTS", "该兑换单号已被使用", 409)
        redemption.status = RedemptionStatus.COMPLETED
        redemption.completed_at = now
        redemption.reference_no = reference_no
        wallet.frozen_points -= redemption.points
        wallet.redeemed_points += redemption.points
        db.add(PointsLedger(
            account_id=redemption.account_id, entry_type=LedgerType.REDEEM_COMPLETE,
            points=redemption.points, frozen_delta=-redemption.points,
            redemption_id=redemption.id, business_key=f"redemption:{redemption.id}:complete",
        ))
    else:
        raise DomainError("INVALID_ACTION", "未知审核动作")
    redemption.review_note = note
    db.add(AuditLog(
        actor_type="ADMIN", actor_id=reviewer_id, action=REDEMPTION_AUDIT_ACTIONS[action],
        target_type="points_redemption", target_id=str(redemption.id), details={"points": redemption.points,"note":note,"reference_no":reference_no},
    ))
    from .member_services import notify
    notify(db,redemption.account_id,f'redemption:{redemption.id}:{action}',{'approve':'兑换审核通过','reject':'兑换申请已退回','complete':'兑换已完成'}[action],note or '',redemption.points,redemption_id=redemption.id)
    return redemption


def idempotent_response(db: Session, scope: str, key: str, payload: dict, producer):
    request_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()
    record = db.scalar(select(IdempotencyRecord).where(
        IdempotencyRecord.scope == scope,
        IdempotencyRecord.idempotency_key == key,
    ).with_for_update())
    if record:
        if record.request_hash != request_hash:
            raise DomainError("IDEMPOTENCY_CONFLICT", "同一幂等键对应了不同请求", 409)
        if record.status != "COMPLETED" or record.response_json is None:
            raise DomainError("REQUEST_IN_PROGRESS", "相同请求正在处理中，请稍后重试", 409)
        return record.response_json
    record = IdempotencyRecord(
        scope=scope,
        idempotency_key=key,
        request_hash=request_hash,
        status="PROCESSING",
        response_json=None,
    )
    try:
        with db.begin_nested():
            db.add(record)
            db.flush()
    except IntegrityError:
        existing = db.scalar(select(IdempotencyRecord).where(
            IdempotencyRecord.scope == scope,
            IdempotencyRecord.idempotency_key == key,
        ).with_for_update())
        if not existing or existing.request_hash != request_hash:
            raise DomainError("IDEMPOTENCY_CONFLICT", "同一幂等键对应了不同请求", 409)
        if existing.status != "COMPLETED" or existing.response_json is None:
            raise DomainError("REQUEST_IN_PROGRESS", "相同请求正在处理中，请稍后重试", 409)
        return existing.response_json
    def json_default(value):
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value)
        if hasattr(value, "value"):
            return value.value
        raise TypeError(f"Unsupported idempotency response type: {type(value)!r}")

    result = json.loads(json.dumps(producer(), ensure_ascii=False, default=json_default))
    record.status = "COMPLETED"
    record.response_json = result
    return result
