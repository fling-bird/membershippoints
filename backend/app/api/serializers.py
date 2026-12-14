from __future__ import annotations
from app.domain import preview_next_task, utcnow
from app.models import LoginAccount, PlanStatus, PointsAccount, PointsCycle, PointsPlan, Redemption, TaskOrder, TaskSettings, TaskStatus
from app.pool import order_dict, sample_orders
from datetime import datetime
from sqlalchemy import func, select
from sqlalchemy.orm import Session



def task_dict(task: TaskOrder, now: datetime | None = None) -> dict:
    now = now or utcnow()
    elapsed = max(0, int((now - task.claimed_at).total_seconds())) if task.claimed_at else 0
    progress = min(1, elapsed / task.duration_seconds) if task.claimed_at else 0
    if task.status == TaskStatus.COMPLETED:
        progress = 1
    return {
        "market_slot": task.market_slot,
        "pool_order_id": task.pool_order_id,
        "unit_points": task.rule_snapshot.get("unit_points"),
        "ip_line": task.rule_snapshot.get("ip_line"),
        "task_type": task.rule_snapshot.get("task_type"),
        "progress_percent": round(progress * 100, 2),
        "remaining_seconds": max(0, task.duration_seconds - elapsed),
        "settlement_pending": task.status == TaskStatus.CLAIMED and bool(task.due_at and task.due_at <= now),
        "id": task.id,
        "cycle_id": task.cycle_id,
        "sequence": task.sequence,
        "duration_seconds": task.duration_seconds,
        "status": task.status.value,
        "claimed_at": task.claimed_at,
        "due_at": task.due_at,
        "completed_at": task.completed_at,
        "points": task.points,
        "issued_points": task.issued_points,
        "completion_attempts": task.completion_attempts,
        "next_completion_retry_at": task.next_completion_retry_at,
        "last_completion_error": task.last_completion_error,
    }


def redemption_dict(item: Redemption) -> dict:
    return {
        "id": item.id,
        "account_id": item.account_id,
        "product_id": item.product_id,
        "product_name": item.product_name,
        "points": item.points,
        "status": item.status.value,
        "reference_no": item.reference_no,
        "review_note": item.review_note,
        "created_at": item.created_at,
        "reviewed_at": item.reviewed_at,
        "completed_at": item.completed_at,
    }


def points_summary(wallet: PointsAccount) -> dict:
    return {
        "total_points": wallet.total_points,
        "issued_points": wallet.issued_points,
        "unissued_points": None,
        "points_limit": None,
        "available_points": wallet.available_points,
        "frozen_points": wallet.frozen_points,
        "redeemed_points": wallet.redeemed_points,
    }


def plan_dict(plan: PointsPlan) -> dict:
    return {
        "id": plan.id,
        "name": plan.name,
        "version": plan.version,
        "mode": plan.mode.value,
        "monthly_ratio_bps": plan.monthly_ratio_bps,
        "duration_months": plan.duration_months,
        "tasks_per_cycle": plan.tasks_per_cycle,
        "task_hours": plan.task_hours,
        "task_points": plan.task_points,
        "cycle_hours": plan.cycle_hours,
        "stages": plan.stages,
        "status": plan.status.value,
        "published_at": plan.published_at,
    }


def cycle_progress(db: Session, cycle: PointsCycle) -> dict:
    next_task = preview_next_task(db, cycle)
    remaining_tasks = next_task["remaining_tasks"] if next_task else 0
    return {
        "index": cycle.cycle_index,
        "starts_at": cycle.starts_at,
        "ends_at": cycle.ends_at,
        "mode": cycle.mode,
        "quota_points": cycle.quota_points,
        "issued_points": cycle.issued_points,
        "task_quota": cycle.task_quota,
        "remaining_tasks": remaining_tasks,
        "remaining_points": max(0, cycle.quota_points - cycle.issued_points),
        "target_seconds": cycle.target_seconds,
        "credited_seconds": cycle.credited_seconds,
        "next_task": ({"duration_seconds": next_task["duration_seconds"], "points": next_task["points"]} if next_task else None),
    }


def task_capacity(db: Session, account: LoginAccount, now: datetime) -> dict:
    running = db.scalars(select(TaskOrder).where(
        TaskOrder.account_id == account.id, TaskOrder.status == TaskStatus.CLAIMED,
        TaskOrder.due_at > now,
    ).order_by(TaskOrder.due_at, TaskOrder.id)).all()
    pending = db.scalar(select(func.count()).select_from(TaskOrder).where(
        TaskOrder.account_id == account.id, TaskOrder.status == TaskStatus.CLAIMED,
        TaskOrder.due_at <= now,
    ))
    return {"active_tasks": [task_dict(task, now) for task in running], "active_count": len(running),
            "pending_settlement_count": pending, "max_active_tasks": account.max_active_tasks,
            "available_slots": max(0, account.max_active_tasks - len(running))}


def task_config_data(db: Session, include_preview: bool = True) -> dict:
    settings = db.get(TaskSettings, 1)
    plan = db.get(PointsPlan, settings.plan_id) if settings and settings.plan_id else None
    configured = bool(plan and plan.task_points and plan.status == PlanStatus.PUBLISHED)
    ranges = {key: getattr(settings, key) if settings else None for key in
              ("min_task_hours", "max_task_hours", "min_unit_points", "max_unit_points")}
    return {"market_size": settings.market_size if settings else 100, "revision": settings.revision if settings else 1,
            "ip_lines": (settings.ip_lines or []) if settings else [],
            "task_types": (settings.task_types or []) if settings else [],
            "configured": configured, "task_hours": plan.task_hours if configured else None,
            "task_points": plan.task_points if configured else None, **ranges,
            "preview": [order_dict(order) for order in sample_orders(db, min(settings.market_size, 12))] if settings and include_preview else []}
