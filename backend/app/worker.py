from __future__ import annotations

from datetime import timedelta

from celery import Celery
from sqlalchemy import select

from .config import settings
from .database import SessionLocal
from .domain import utcnow
from .maintenance import complete_due_tasks_once, maintain_cycles_once, replenish_pool_once
from .models import OutboxEvent


celery_app = Celery("membershippoints", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.beat_schedule = {
    "replenish-pool": {"task": "tasks.replenish_pool", "schedule": 10.0},
    "complete-due-tasks": {"task": "tasks.complete_due", "schedule": 10.0},
    "maintain-cycles": {"task": "tasks.maintain_cycles", "schedule": 60.0},
    "publish-outbox": {"task": "tasks.publish_outbox", "schedule": 5.0},
}
celery_app.conf.timezone = "UTC"


@celery_app.task(name="tasks.complete_due")
def complete_due_tasks(batch_size: int = 200) -> int:
    return complete_due_tasks_once(batch_size)["completed"]


@celery_app.task(name="tasks.maintain_cycles")
def maintain_cycles(batch_size: int = 500) -> int:
    return maintain_cycles_once(batch_size)


@celery_app.task(name="domain.event")
def consume_domain_event(event_type: str, payload: dict) -> dict:
    # Extension point for notifications and analytics. Transactional state has
    # already been committed; consumers must remain idempotent by event_id.
    return {"event_type": event_type, "accepted": True, "payload": payload}


@celery_app.task(name="tasks.publish_outbox")
def publish_outbox(batch_size: int = 200) -> int:
    published = 0
    now = utcnow()
    with SessionLocal() as db:
        event_ids = list(db.scalars(
            select(OutboxEvent.id).where(
                OutboxEvent.status == "PENDING",
                OutboxEvent.next_retry_at <= now,
            ).order_by(OutboxEvent.id).limit(batch_size).with_for_update(skip_locked=True)
        ).all())
        db.rollback()
    for event_id in event_ids:
        with SessionLocal() as db:
            event = db.scalar(select(OutboxEvent).where(OutboxEvent.id == event_id).with_for_update())
            if not event or event.status != "PENDING":
                continue
            try:
                consume_domain_event.delay(event.event_type, {"event_id": event.event_id, **event.payload})
                event.status = "PUBLISHED"
                event.processed_at = utcnow()
                event.last_error = None
                published += 1
            except Exception as exc:
                event.attempts += 1
                event.last_error = str(exc)[:2000]
                event.next_retry_at = utcnow() + timedelta(seconds=min(300, 2 ** min(event.attempts, 8)))
            db.commit()
    return published


@celery_app.task(name="tasks.replenish_pool")
def replenish_order_pool():
    return replenish_pool_once()


@celery_app.task(name='tasks.monitor_operations')
def monitor_operations():
    from .maintenance import monitor_operations_once
    return monitor_operations_once()

celery_app.conf.beat_schedule['monitor-operations'] = {'task':'tasks.monitor_operations','schedule':30.0}


@celery_app.task(name='tasks.reconcile_accounts')
def reconcile_accounts():
    from .maintenance import reconcile_accounts_once
    return reconcile_accounts_once()

celery_app.conf.beat_schedule['reconcile-accounts'] = {'task':'tasks.reconcile_accounts','schedule':60.0}
