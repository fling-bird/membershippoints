"""Shared order inventory. No inventory is reserved by browsing."""
import secrets
from datetime import timedelta, timezone
from sqlalchemy import func, select, text
from .domain import DomainError, SHANGHAI, ensure_default_plan, utcnow
from .models import MarketOrder, TaskOrder, TaskSettings, TaskStatus, GenerationBatch


def order_dict(order):
    return {'id': order.id, 'batch_id': order.batch_id, 'title': f'订单 #{order.id}', 'duration_seconds': order.duration_seconds,
            'ip_line': order.ip_line, 'task_type': order.task_type, 'unit_points': order.unit_points, 'points': order.points, 'config_revision': order.config_revision,
            'status': order.status, 'created_at': order.created_at, 'claimed_at': order.claimed_at,
            'claimed_by': order.claimed_by}


def sample_orders(db, limit):
    pivot = secrets.randbelow(2**63 - 1)
    base = select(MarketOrder).where(MarketOrder.status == 'AVAILABLE')
    items = list(db.scalars(base.where(MarketOrder.sample_key >= pivot).order_by(MarketOrder.sample_key).limit(limit)))
    if len(items) < limit:
        items += list(db.scalars(base.where(MarketOrder.sample_key < pivot).order_by(MarketOrder.sample_key).limit(limit - len(items))))
    secrets.SystemRandom().shuffle(items)
    return items


def replenish_pool(db, force=False):
    # All producers serialize on the singleton. Locking count is a current read
    # on MySQL, even when authentication previously established an RR snapshot.
    settings = db.scalar(select(TaskSettings).where(TaskSettings.id == 1).with_for_update().execution_options(populate_existing=True))
    if not settings:
        raise DomainError('TASK_CONFIG_REQUIRED', '请先完成数据库迁移', 409)
    if not force and not settings.pool_auto:
        return 0
    available = db.scalar(select(func.count(MarketOrder.id)).where(MarketOrder.status == 'AVAILABLE').with_for_update())
    settings.pool_last_run = utcnow()
    settings.pool_last_error = None
    if available >= settings.pool_target:
        settings.pool_refilling = False
        return 0
    if not force and not settings.pool_refilling and available > settings.pool_low:
        return 0
    ip_lines = [value.strip() for value in (settings.ip_lines or []) if isinstance(value, str) and value.strip()]
    task_types = [value.strip() for value in (settings.task_types or []) if isinstance(value, str) and value.strip()]
    if not ip_lines or not task_types:
        settings.pool_refilling = False
        settings.pool_last_error = '自动补货未执行：请先配置至少一条 IP 线路和一种任务类型'
        return 0
    plan = ensure_default_plan(db)
    settings.pool_last_run = utcnow()
    settings.pool_last_error = None
    settings.pool_refilling = True
    count = min(settings.pool_batch, settings.pool_target - available)
    now = utcnow()
    batch = GenerationBatch(replenishment_method='MANUAL' if force else 'AUTO', config_revision=settings.revision, generated=count, config_snapshot={
        'min_task_hours': settings.min_task_hours, 'max_task_hours': settings.max_task_hours,
        'min_unit_points': settings.min_unit_points, 'max_unit_points': settings.max_unit_points,
        'task_hours': plan.task_hours, 'task_points': plan.task_points,
        'ip_lines': ip_lines, 'task_types': task_types})
    db.add(batch); db.flush()
    rows = []
    for _ in range(count):
        if settings.min_task_hours is not None:
            hours = settings.min_task_hours + secrets.randbelow(settings.max_task_hours - settings.min_task_hours + 1)
            unit = settings.min_unit_points + secrets.randbelow(settings.max_unit_points - settings.min_unit_points + 1)
            points = hours * unit
        else:
            hours, unit, points = plan.task_hours, None, plan.task_points
        rows.append(MarketOrder(batch_id=batch.id, status='AVAILABLE', sample_key=secrets.randbelow(2**63 - 1),
            ip_line=secrets.choice(ip_lines),
            task_type=secrets.choice(task_types),
            duration_seconds=hours * 3600, unit_points=unit, points=points,
            config_revision=settings.revision, created_at=now))
    db.add_all(rows)
    settings.pool_refilling = available + count < settings.pool_target
    db.flush()
    return count


def pool_stats(db, now=None):
    now = now or utcnow()
    local_now = now.replace(tzinfo=timezone.utc).astimezone(SHANGHAI)
    today = local_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).replace(tzinfo=None)
    counts = dict(db.execute(select(MarketOrder.status, func.count()).group_by(MarketOrder.status)).all())
    def claimed_since(start):
        return db.scalar(select(func.count()).select_from(MarketOrder).where(MarketOrder.claimed_at >= start, MarketOrder.claimed_at <= now))
    last_hour = claimed_since(now - timedelta(hours=1))
    local_time = func.datetime(MarketOrder.claimed_at, '+8 hours') if db.bind.dialect.name == 'sqlite' else func.timestampadd(text('HOUR'), 8, MarketOrder.claimed_at)
    def trend(kind, length):
        end = local_now.replace(minute=0, second=0, microsecond=0) if kind == 'hour' else local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        step = timedelta(hours=1) if kind == 'hour' else timedelta(days=1)
        start = end - step * (length - 1)
        pattern = '%Y-%m-%d %H:00' if kind == 'hour' else '%Y-%m-%d'
        bucket = func.strftime(pattern, local_time) if db.bind.dialect.name == 'sqlite' else func.date_format(local_time, pattern)
        values = dict(db.execute(select(bucket, func.count()).where(
            MarketOrder.claimed_at >= start.astimezone(timezone.utc).replace(tzinfo=None),
            MarketOrder.claimed_at <= now).group_by(bucket)).all())
        return [{'bucket': (start + step * i).strftime(pattern), 'count': values.get((start + step * i).strftime(pattern), 0)} for i in range(length)]
    states = dict(db.execute(select(TaskOrder.status, func.count()).where(TaskOrder.pool_order_id.is_not(None)).group_by(TaskOrder.status)).all())
    return {'available': counts.get('AVAILABLE', 0), 'claimed_total': counts.get('CLAIMED', 0), 'removed': counts.get('REMOVED', 0),
            'running': db.scalar(select(func.count()).select_from(TaskOrder).where(TaskOrder.pool_order_id.is_not(None), TaskOrder.status == TaskStatus.CLAIMED, TaskOrder.due_at > now)),
            'pending_settlement': db.scalar(select(func.count()).select_from(TaskOrder).where(TaskOrder.pool_order_id.is_not(None), TaskOrder.status == TaskStatus.CLAIMED, TaskOrder.due_at <= now)),
            'completed': states.get(TaskStatus.COMPLETED, 0), 'cancelled': states.get(TaskStatus.CANCELLED, 0),
            'last_hour_claims': last_hour, 'today_claims': claimed_since(today),
            'today_generated': db.scalar(select(func.count()).select_from(MarketOrder).where(MarketOrder.created_at >= today, MarketOrder.created_at <= now)),
            'estimated_hours_remaining': round(counts.get('AVAILABLE', 0) / last_hour, 2) if last_hour else None,
            'hourly': trend('hour', 24), 'daily': trend('day', 30), 'timezone': 'Asia/Shanghai'}
