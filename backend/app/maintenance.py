from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import or_, select

from .database import SessionLocal
from .domain import complete_task, ensure_current_cycle, utcnow
from .models import LoginAccount, TaskOrder, TaskStatus


logger = logging.getLogger(__name__)


def complete_due_tasks_once(
    batch_size: int = 200,
    now: datetime | None = None,
    session_factory=SessionLocal,
) -> dict[str, int]:
    """Complete due tasks independently so one poison record cannot block the queue."""
    now = now or utcnow()
    with session_factory() as db:
        ids = list(db.scalars(
            select(TaskOrder.id).where(
                TaskOrder.status == TaskStatus.CLAIMED,
                TaskOrder.due_at <= now,
                or_(
                    TaskOrder.next_completion_retry_at.is_(None),
                    TaskOrder.next_completion_retry_at <= now,
                ),
            ).order_by(TaskOrder.due_at, TaskOrder.id).limit(batch_size).with_for_update(skip_locked=True)
        ).all())
        db.rollback()

    completed = 0
    failed = 0
    for task_id in ids:
        try:
            with session_factory.begin() as db:
                complete_task(db, task_id, now)
            completed += 1
        except Exception as exc:  # The queue must continue after a poison task.
            failed += 1
            logger.exception("Failed to complete task %s", task_id)
            try:
                with session_factory.begin() as db:
                    task = db.scalar(
                        select(TaskOrder).where(TaskOrder.id == task_id).with_for_update()
                    )
                    if task and task.status == TaskStatus.CLAIMED:
                        task.completion_attempts += 1
                        delay = min(3600, 2 ** min(task.completion_attempts, 11))
                        task.next_completion_retry_at = utcnow() + timedelta(seconds=delay)
                        task.last_completion_error = f"{type(exc).__name__}: {exc}"[:2000]
            except Exception:
                logger.exception("Failed to record completion failure for task %s", task_id)
    result={"selected": len(ids), "completed": completed, "failed": failed}
    from .member_services import heartbeat
    heartbeat(session_factory,"settlement",result)
    return result


def maintain_cycles_once(batch_size: int = 500, session_factory=SessionLocal) -> int:
    count = 0
    last_id = 0
    while True:
        with session_factory() as db:
            ids = list(db.scalars(
                select(LoginAccount.id)
                .where(LoginAccount.id > last_id)
                .order_by(LoginAccount.id)
                .limit(batch_size)
            ).all())
        if not ids:
            break
        for account_id in ids:
            try:
                with session_factory.begin() as db:
                    account = db.get(LoginAccount, account_id)
                    if account:
                        ensure_current_cycle(db, account)
                        count += 1
            except Exception:
                logger.exception("Failed to maintain cycle for account %s", account_id)
        last_id = ids[-1]
    return count


def replenish_pool_once(session_factory=SessionLocal):
    from .pool import replenish_pool
    from .models import TaskSettings
    try:
        with session_factory.begin() as db:
            count=replenish_pool(db)
        from .member_services import heartbeat
        heartbeat(session_factory,"generation",{"generated":count})
        return count
    except Exception as exc:
        logger.exception("Pool replenishment failed")
        with session_factory.begin() as db:
            settings = db.get(TaskSettings, 1)
            if settings:
                settings.pool_last_run = utcnow()
                settings.pool_last_error = f"{type(exc).__name__}: {exc}"[:1000]
        return 0


def monitor_operations_once(session_factory=SessionLocal):
    from .operations import scan_alerts
    with session_factory.begin() as db:
        return scan_alerts(db)


def reconcile_accounts_once(batch_size=100, session_factory=SessionLocal):
    """Bounded rotating audit; each wallet lock is released before the next account."""
    from .models import AuditLog, OperationalAlert, PlatformSettings
    from .operations import reconcile_account, platform_settings
    from fastapi.encoders import jsonable_encoder
    with session_factory() as db:
        previous=db.scalar(select(AuditLog).where(AuditLog.action=='AUTO_POINTS_RECONCILED').order_by(AuditLog.id.desc()))
        cursor=(previous.details or {}).get('next_after_id',0) if previous else 0
        ids=list(db.scalars(select(LoginAccount.id).where(LoginAccount.id>(cursor or 0)).order_by(LoginAccount.id).limit(batch_size)))
    reports=[]
    for account_id in ids:
        try:
            with session_factory.begin() as db:
                report=reconcile_account(db,account_id)
            reports.append(report)
            with session_factory.begin() as db:
                platform_settings(db)
                db.scalar(select(PlatformSettings).where(PlatformSettings.id==1).with_for_update())
                code=f'POINTS_MISMATCH:{account_id}'
                alert=db.scalar(select(OperationalAlert).where(OperationalAlert.code==code,OperationalAlert.resolved_at.is_(None)))
                if report['ok'] and alert:alert.resolved_at=utcnow()
                elif not report['ok'] and not alert:db.add(OperationalAlert(code=code,message=f'账号 #{account_id} 积分对账存在差异，请查看对账记录。'))
        except Exception:
            logger.exception('Reconciliation failed for account %s',account_id)
            reports.append({'account_id':account_id,'ok':False,'mismatches':[{'field':'check_failed','message':'检查失败，请查看服务日志'}]})
    with session_factory.begin() as db:
        db.add(AuditLog(actor_type='SYSTEM',action='AUTO_POINTS_RECONCILED',target_type='operations',target_id=str(ids[-1] if ids else 0),details=jsonable_encoder({'checked':len(ids),'next_after_id':ids[-1] if len(ids)==batch_size else None,'differences':[x for x in reports if not x['ok']]})))
    return len(ids)


def archive_internal_events_once(session_factory=SessionLocal, batch_size=500):
    """Archive extension events without claiming an external delivery occurred.

    Member notifications are already written in the domain transaction. These
    three event types have no external consumer in inline deployment.
    """
    from sqlalchemy import delete
    from .models import OutboxEvent, LoginRateCounter
    now = utcnow()
    with session_factory.begin() as db:
        events = db.scalars(select(OutboxEvent).where(
            OutboxEvent.status == 'PENDING',
            OutboxEvent.event_type.in_(['cycle.created', 'task.claimed', 'task.completed']),
        ).order_by(OutboxEvent.id).limit(batch_size).with_for_update(skip_locked=True)).all()
        for event in events:
            event.status = 'ARCHIVED'
            event.processed_at = now
        # Bounded retention for non-financial extension events only.
        old_ids = list(db.scalars(select(OutboxEvent.id).where(
            OutboxEvent.status == 'ARCHIVED', OutboxEvent.processed_at < now - timedelta(days=30),
        ).limit(batch_size).with_for_update(skip_locked=True)))
        if old_ids:
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(old_ids)))
        expired = list(db.scalars(select(LoginRateCounter.key).where(LoginRateCounter.expires_at < now).limit(batch_size).with_for_update(skip_locked=True)))
        if expired:
            db.execute(delete(LoginRateCounter).where(LoginRateCounter.key.in_(expired)))
        return len(events)
