"""Member communication, policy and operational health services."""
from datetime import timedelta
from sqlalchemy import select, or_, func
from .models import (Announcement, MemberMessage, ServicePolicy, SchedulerHeartbeat, RedemptionProduct,
                     AuditLog, PointsLedger, LedgerType, ClientRelease)
from .domain import utcnow


def as_dict(item):
    return {c.name: getattr(item, c.name) for c in item.__table__.columns}


def audit(db, admin, action, target, details):
    from fastapi.encoders import jsonable_encoder
    db.add(AuditLog(actor_type='ADMIN', actor_id=admin.id, action=action,
                    target_type='member_services', target_id=str(target), details=jsonable_encoder(details)))


def notify(db, account_id, key, title, content='', points=0, task_id=None, redemption_id=None, at=None):
    db.add(MemberMessage(account_id=account_id, event_key=key, title=title, content=content,
                         points=points, task_id=task_id, redemption_id=redemption_id, created_at=at or utcnow()))


def active_announcements():
    now=utcnow()
    return select(Announcement).where(Announcement.status=='PUBLISHED',
        or_(Announcement.starts_at.is_(None),Announcement.starts_at<=now),
        or_(Announcement.ends_at.is_(None),Announcement.ends_at>now))


def policy(db):
    item=db.get(ServicePolicy,1)
    result=as_dict(item) if item else dict(id=1,redemption_enabled=False,redemption_description='',redemption_delivery='',redemption_hours=72,
        support_text='请联系为您开户的运营人员核验身份并处理密码重置或设备解绑。',reminders_enabled=True,reminder_interval_seconds=60,revision=0)
    result['products']=[as_dict(product) for product in db.scalars(select(RedemptionProduct).where(
        RedemptionProduct.is_enabled.is_(True)).order_by(RedemptionProduct.sort_order,RedemptionProduct.id))]
    return result


def heartbeat(session_factory, name, details):
    from sqlalchemy.dialects.mysql import insert as mysql_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
    with session_factory.begin() as db:
        values=dict(name=name,succeeded_at=utcnow(),details=details)
        if db.bind.dialect.name=='mysql':
            stmt=mysql_insert(SchedulerHeartbeat).values(**values)
            db.execute(stmt.on_duplicate_key_update(succeeded_at=stmt.inserted.succeeded_at,details=stmt.inserted.details))
        else:
            stmt=sqlite_insert(SchedulerHeartbeat).values(**values)
            db.execute(stmt.on_conflict_do_update(index_elements=['name'],set_=values))


def scheduler_stale_seconds(configured=60):
    from .config import settings
    return max(configured, settings.inline_scheduler_interval_seconds * 3) if settings.inline_scheduler_enabled else configured


def scheduler_health(db, stale_seconds=60):
    stale_seconds = scheduler_stale_seconds(stale_seconds)
    records={x.name:x for x in db.scalars(select(SchedulerHeartbeat))}
    now=utcnow()
    return {name:{'healthy':bool(records.get(name) and records[name].succeeded_at>=now-timedelta(seconds=stale_seconds)),
        'last_success':records[name].succeeded_at if name in records else None,
        'details':records[name].details if name in records else {}} for name in ['settlement','generation']}


def earnings(db, account_id):
    rows=dict(db.execute(select(PointsLedger.entry_type,func.coalesce(func.sum(PointsLedger.points),0))
        .where(PointsLedger.account_id==account_id).group_by(PointsLedger.entry_type)).all())
    additions=db.scalar(select(func.coalesce(func.sum(PointsLedger.points),0)).where(PointsLedger.account_id==account_id,
        PointsLedger.entry_type==LedgerType.ADJUSTMENT,PointsLedger.points>0))
    deductions=db.scalar(select(func.coalesce(func.sum(PointsLedger.points),0)).where(PointsLedger.account_id==account_id,
        PointsLedger.entry_type==LedgerType.ADJUSTMENT,PointsLedger.points<0))
    return dict(task_earned_points=rows.get(LedgerType.CHECKIN_ISSUE,0),adjustment_added_points=additions,adjustment_deducted_points=-deductions,
        signin_earned_points=rows.get(LedgerType.DAILY_SIGNIN,0),renewal_spent_points=-rows.get(LedgerType.RENEWAL_FEE,0))


def latest_release(db):
    rows=db.scalars(select(ClientRelease).where(ClientRelease.status=='PUBLISHED',ClientRelease.channel=='STABLE')).all()
    return max(rows,key=lambda r:tuple(map(int,r.version.split('.')))) if rows else None
