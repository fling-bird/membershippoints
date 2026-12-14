from __future__ import annotations
from app.api.admin.common import account_filter, page_result, paginate
from app.api.admin.schemas import TaskCancel, TaskConfigUpdate, TaskAttributesUpdate
from app.api.dependencies import current_admin, require_permission
from app.api.serializers import task_config_data, task_dict
from app.database import get_db
from app.domain import utcnow
from app.models import AdminUser, AuditLog, Customer, LoginAccount, PlanMode, PlanStatus, PointsPlan, TaskOrder, TaskSettings, TaskStatus
from app.permissions import has_permission
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typing import Annotated

admin_router = APIRouter()

@admin_router.get("/task-config")
def get_task_config(admin: Annotated[AdminUser, Depends(current_admin)], db: Annotated[Session, Depends(get_db)]):
    if not any(has_permission(admin.role.permissions, permission) for permission in ("rule:read", "account:write", "task:read")):
        raise HTTPException(403, detail="permission denied")
    return task_config_data(db)


@admin_router.patch("/task-config/attributes")
def update_task_attributes(body: TaskAttributesUpdate, admin: Annotated[AdminUser, Depends(require_permission("rule:write"))], db: Annotated[Session, Depends(get_db)]):
    settings = db.scalar(select(TaskSettings).where(TaskSettings.id == 1).with_for_update().execution_options(populate_existing=True))
    if not settings:
        raise HTTPException(409, detail="请先执行数据库迁移")
    changes = {key: getattr(body, key) for key in ("ip_lines", "task_types") if getattr(body, key) is not None}
    before = {key: getattr(settings, key) or [] for key in changes}
    if any(before[key] != value for key, value in changes.items()):
        for key, value in changes.items():
            setattr(settings, key, value)
        settings.revision += 1
        db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="TASK_CONFIG_UPDATED",
            target_type="task_settings", target_id="1",
            details={"before": before, "after": changes, "effective": "new_inventory_only"}))
    db.commit()
    return task_config_data(db, include_preview=False)


@admin_router.put("/task-config")
def update_task_config(body: TaskConfigUpdate, admin: Annotated[AdminUser, Depends(require_permission("rule:write"))], db: Annotated[Session, Depends(get_db)]):
    settings = db.scalar(select(TaskSettings).where(TaskSettings.id == 1).with_for_update().execution_options(populate_existing=True))
    if not settings:
        raise HTTPException(409, detail="请先执行数据库迁移")
    if settings.plan_id:
        db.scalar(select(PointsPlan).where(PointsPlan.id == settings.plan_id).with_for_update().execution_options(populate_existing=True))
    before = task_config_data(db)
    before.pop("preview", None)
    market_size = body.market_size if body.market_size is not None else settings.market_size
    range_keys = ("min_task_hours", "max_task_hours", "min_unit_points", "max_unit_points")
    ranges = {key: getattr(body, key) for key in range_keys}
    options = {key: getattr(body, key) if getattr(body, key) is not None else (getattr(settings, key) or []) for key in ("ip_lines", "task_types")}
    ranges.update(options)
    hours = body.min_task_hours if body.min_task_hours is not None else body.task_hours
    points = hours * body.min_unit_points if body.min_unit_points is not None else body.task_points
    if ((before["task_hours"], before["task_points"], before["market_size"]) != (hours, points, market_size)
            or any(before[key] != value for key, value in ranges.items())):
        settings.revision += 1
    settings.market_size = market_size
    for key, value in ranges.items():
        setattr(settings, key, value)
    # Retain the historical plan FK internally, without per-account selection.
    # Existing task snapshots are immutable and are never changed here.
    plan = db.get(PointsPlan, settings.plan_id) if settings.plan_id else None
    if not plan:
        version = (db.scalar(select(func.max(PointsPlan.version))) or 0) + 1
        plan = PointsPlan(name="统一任务配置", version=version, mode=PlanMode.REGULAR,
                          monthly_ratio_bps=1, tasks_per_cycle=1, task_hours=hours,
                          task_points=points, status=PlanStatus.PUBLISHED, published_at=utcnow())
        db.add(plan)
        db.flush()
        settings.plan_id = plan.id
    else:
        plan.task_hours = hours
        plan.task_points = points
        plan.status = PlanStatus.PUBLISHED
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="TASK_CONFIG_UPDATED",
                   target_type="task_settings", target_id="1",
                   details={"before": before, "after": {**ranges, "task_hours": hours, "task_points": points, "market_size": settings.market_size, "revision": settings.revision}, "effective": "new_inventory_only"}))
    db.commit()
    return task_config_data(db)


@admin_router.get("/tasks")
def admin_tasks(
    _: Annotated[AdminUser, Depends(require_permission("task:read"))],
    db: Annotated[Session, Depends(get_db)],
    account_id: int | None = None,
    status: TaskStatus | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
):
    stmt = (
        select(TaskOrder, LoginAccount.username, Customer.name)
        .join(LoginAccount, LoginAccount.id == TaskOrder.account_id)
        .join(Customer, Customer.id == LoginAccount.customer_id)
        .where(*account_filter(q))
        .order_by(TaskOrder.id.desc())
    )
    if account_id:
        stmt = stmt.where(TaskOrder.account_id == account_id)
    if status:
        stmt = stmt.where(TaskOrder.status == status)
    rows, total = paginate(db, stmt, page, page_size)
    count_stmt = (select(TaskOrder.status, func.count()).join(LoginAccount, LoginAccount.id == TaskOrder.account_id)
                  .join(Customer, Customer.id == LoginAccount.customer_id).where(*account_filter(q)))
    if account_id:
        count_stmt = count_stmt.where(TaskOrder.account_id == account_id)
    counts = dict(db.execute(count_stmt.group_by(TaskOrder.status)).all())
    return page_result(
        [task_dict(task) | {"account_id": task.account_id, "username": username, "customer_name": name} for task, username, name in rows],
        total, page, page_size, status_counts={key.value: value for key, value in counts.items()},
    )


@admin_router.post("/tasks/{task_id}/cancel")
def cancel_task(task_id: int, body: TaskCancel, admin: Annotated[AdminUser, Depends(require_permission("task:write"))], db: Annotated[Session, Depends(get_db)]):
    task_snapshot = db.get(TaskOrder, task_id)
    if not task_snapshot:
        raise HTTPException(404, detail="task not found")
    db.scalar(select(LoginAccount).where(LoginAccount.id == task_snapshot.account_id).with_for_update())
    task = db.scalar(select(TaskOrder).where(TaskOrder.id == task_id).with_for_update().execution_options(populate_existing=True))
    if task.status == TaskStatus.CANCELLED:
        return task_dict(task)
    if task.status not in {TaskStatus.AVAILABLE, TaskStatus.CLAIMED}:
        raise HTTPException(409, detail={"code": "TASK_CANNOT_CANCEL", "message": "当前任务状态不能取消"})
    from app.member_services import notify
    notify(db,task.account_id,f'task:{task.id}:cancelled','任务已取消',body.reason,task_id=task.id)
    task.status = TaskStatus.CANCELLED
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="TASK_CANCELLED", target_type="task_order", target_id=str(task.id), details={"reason": body.reason}))
    db.commit()
    return task_dict(task)
