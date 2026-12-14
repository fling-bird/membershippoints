"""Product queries and operational checks shared by both API surfaces."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from sqlalchemy import select, func, case
from .models import (PlatformSettings, TaskSettings, OperationalAlert, MarketObservation,
                     MarketOrder, TaskOrder, TaskStatus, PointsLedger, PointsAccount,
                     LedgerType, Redemption, RedemptionStatus)
from .domain import utcnow, DomainError


def platform_settings(db):
    item = db.get(PlatformSettings, 1)
    if not item:
        item = PlatformSettings(id=1)
        db.add(item); db.flush()
    return item


def record_observation(db, kind):
    db.add(MarketObservation(kind=kind))


def page(db, query, number=1, size=20):
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    return {'items': list(db.scalars(query.offset((number-1)*size).limit(size))), 'total': total, 'page': number, 'page_size': size}


def date_filters(column, start=None, end=None):
    def boundary(value):
        return datetime.combine(value, time.min, ZoneInfo('Asia/Shanghai')).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
    if start and end and start > end:
        raise DomainError('INVALID_DATE_RANGE', '开始日期不能晚于结束日期', 422)
    return ([column >= boundary(start)] if start else []) + ([column < boundary(end+timedelta(days=1))] if end else [])


def ledger_query(account_id):
    # Compute running balances before filtering/pagination; no page-local totals.
    return select(PointsLedger.id, PointsLedger.account_id, PointsLedger.entry_type.label('type'),
        PointsLedger.points, PointsLedger.available_delta, PointsLedger.frozen_delta,
        PointsLedger.task_id, PointsLedger.redemption_id, PointsLedger.note, PointsLedger.created_at,
        func.sum(PointsLedger.available_delta).over(order_by=PointsLedger.id).label('available_after'),
        func.sum(PointsLedger.frozen_delta).over(order_by=PointsLedger.id).label('frozen_after')
    ).where(PointsLedger.account_id == account_id).subquery()


def supply_metrics(db):
    now = utcnow(); since = now-timedelta(hours=1)
    counts = dict(db.execute(select(MarketObservation.kind,func.count()).where(MarketObservation.created_at>=since).group_by(MarketObservation.kind)).all())
    generated = db.scalar(select(func.count()).select_from(MarketOrder).where(MarketOrder.created_at>=since)) or 0
    consumed = db.scalar(select(func.count()).select_from(MarketOrder).where(MarketOrder.claimed_at>=since)) or 0
    available = db.scalar(select(func.count()).select_from(MarketOrder).where(MarketOrder.status=='AVAILABLE')) or 0
    oldest = db.scalar(select(func.min(TaskOrder.due_at)).where(TaskOrder.status==TaskStatus.CLAIMED,TaskOrder.due_at<=now))
    attempts = counts.get('CLAIM_SUCCESS',0)+counts.get('CLAIM_CONFLICT',0)+counts.get('CLAIM_FAILED',0)
    return {'generated_per_hour':generated,'claimed_per_hour':consumed,'available':available,
        'coverage_hours': round(available/consumed,2) if consumed else None,
        'claim_attempts':attempts,'success_rate':round(counts.get('CLAIM_SUCCESS',0)/attempts*100,2) if attempts else None,
        'conflict_rate':round(counts.get('CLAIM_CONFLICT',0)/attempts*100,2) if attempts else None,
        'empty_market_views':counts.get('EMPTY_MARKET',0), 'oldest_settlement_delay_seconds':max(0,int((now-oldest).total_seconds())) if oldest else 0,
        'server_time':now}


def scan_alerts(db):
    # Serialize the scan on the singleton, so several schedulers do not duplicate alerts.
    platform_settings(db)
    config = db.scalar(select(PlatformSettings).where(PlatformSettings.id==1).with_for_update().execution_options(populate_existing=True))
    from .member_services import scheduler_stale_seconds
    stale_seconds = scheduler_stale_seconds(config.scheduler_stale_seconds)
    pool = db.get(TaskSettings,1); metrics=supply_metrics(db); now=utcnow(); active={}
    if pool:
        if metrics['available'] <= pool.pool_low: active['LOW_STOCK']='可领取库存已达到补货阈值，请检查生成速度。'
        if pool.pool_last_error: active['REFILL_FAILED']='最近补货失败，请查看补货记录和服务日志。'
        if pool.pool_auto and (not pool.pool_last_run or (now-pool.pool_last_run).total_seconds()>stale_seconds): active['SCHEDULER_STALE']='自动补货扫描超时，请检查调度服务。'
    from .member_services import scheduler_health
    if not scheduler_health(db,config.scheduler_stale_seconds)['settlement']['healthy']: active['SETTLEMENT_SCANNER_STALE']='结算扫描心跳超时，请检查调度服务。'
    if metrics['oldest_settlement_delay_seconds'] > config.settlement_delay_seconds: active['SETTLEMENT_DELAY']='到期任务入账延迟超过阈值，请处理异常任务。'
    if metrics['empty_market_views']: active['EMPTY_MARKET']='最近一小时有会员浏览到空市场。'
    existing=list(db.scalars(select(OperationalAlert).where(OperationalAlert.resolved_at.is_(None))))
    for alert in existing:
        if not alert.code.startswith('POINTS_MISMATCH:') and alert.code not in active: alert.resolved_at=now
    codes={x.code for x in existing}
    for code,message in active.items():
        if code not in codes: db.add(OperationalAlert(code=code,message=message))
    # Observations are diagnostic counters, not the financial ledger.
    from sqlalchemy import delete
    db.execute(delete(MarketObservation).where(MarketObservation.created_at<now-timedelta(days=7)))
    return len(active)


def reconcile_account(db, account_id):
    wallet=db.scalar(select(PointsAccount).where(PointsAccount.account_id==account_id).with_for_update())
    if not wallet: raise DomainError('ACCOUNT_NOT_FOUND','账号不存在',404)
    available,frozen,redeemed=db.execute(select(func.coalesce(func.sum(PointsLedger.available_delta),0),func.coalesce(func.sum(PointsLedger.frozen_delta),0),func.coalesce(func.sum(case((PointsLedger.entry_type==LedgerType.REDEEM_COMPLETE,PointsLedger.points),else_=0)),0)).where(PointsLedger.account_id==account_id)).one()
    pending=db.scalar(select(func.coalesce(func.sum(Redemption.points),0)).where(Redemption.account_id==account_id,Redemption.status.in_([RedemptionStatus.SUBMITTED,RedemptionStatus.APPROVED])))
    task_total=db.scalar(select(func.coalesce(func.sum(TaskOrder.issued_points),0)).where(TaskOrder.account_id==account_id,TaskOrder.status==TaskStatus.COMPLETED))
    ledger_total=db.scalar(select(func.coalesce(func.sum(PointsLedger.points),0)).where(PointsLedger.account_id==account_id,PointsLedger.entry_type==LedgerType.CHECKIN_ISSUE))
    mismatches=[]
    for name,actual,expected in [('available',wallet.available_points,available),('frozen',wallet.frozen_points,frozen),('redeemed',wallet.redeemed_points,redeemed),('issued',wallet.issued_points,available+frozen+redeemed),('pending_redemptions',wallet.frozen_points,pending),('task_issuance',task_total,ledger_total)]:
        if actual!=expected:mismatches.append({'field':name,'actual':actual,'expected':expected})
    broken=list(db.execute(select(TaskOrder.id).outerjoin(PointsLedger,PointsLedger.task_id==TaskOrder.id).where(TaskOrder.account_id==account_id,TaskOrder.status==TaskStatus.COMPLETED,TaskOrder.issued_points>0, (PointsLedger.id.is_(None)) | (PointsLedger.points!=TaskOrder.issued_points) | (PointsLedger.account_id!=account_id))).scalars())
    if broken:mismatches.append({'field':'task_ledger_link','task_ids':broken})
    return {'account_id':account_id,'ok':not mismatches,'mismatches':mismatches,'checked_at':utcnow()}
