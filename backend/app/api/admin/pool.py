from __future__ import annotations
from app.api.admin.common import pool_config_data
from app.api.admin.schemas import PoolConfigUpdate, PoolRemove
from app.api.dependencies import require_permission
from app.api.serializers import task_config_data
from app.database import get_db
from app.config import settings as runtime_settings
from app.operations import platform_settings
from app.member_services import scheduler_stale_seconds
from app.domain import idempotent_response, utcnow
from app.models import AdminUser, AuditLog, MarketOrder, TaskSettings
from app.pool import order_dict, pool_stats, replenish_pool
from fastapi import APIRouter, Depends, HTTPException, Header, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typing import Annotated, Literal

admin_router = APIRouter()

@admin_router.get('/pool')
def get_pool(_: Annotated[AdminUser, Depends(require_permission('task:read'))], db: Annotated[Session, Depends(get_db)]):
    settings = db.get(TaskSettings, 1)
    if not settings:
        raise HTTPException(409, detail='请先执行数据库迁移')
    configured = task_config_data(db, include_preview=False)["configured"]
    age = (utcnow() - settings.pool_last_run).total_seconds() if settings.pool_last_run else None
    stale_seconds = scheduler_stale_seconds(platform_settings(db).scheduler_stale_seconds)
    state = "NEEDS_CONFIG" if not configured else "PAUSED" if not settings.pool_auto else "ERROR" if settings.pool_last_error else "STALE" if age is None or age > stale_seconds else "REFILLING" if settings.pool_refilling else "READY"
    return {**pool_config_data(settings), **pool_stats(db), "generation_configured": configured,
            "scheduler_state": state, "scheduler_age_seconds": age,
            "scheduler_stale_seconds": stale_seconds,
            "scheduler_mode": "inline" if runtime_settings.inline_scheduler_enabled else "celery"}


@admin_router.put('/pool/config')
def update_pool(body: PoolConfigUpdate, admin: Annotated[AdminUser, Depends(require_permission('rule:write'))], db: Annotated[Session, Depends(get_db)]):
    settings = db.scalar(select(TaskSettings).where(TaskSettings.id == 1).with_for_update())
    if not settings:
        raise HTTPException(409, detail='请先执行数据库迁移')
    before = pool_config_data(settings)
    before['pool_last_run'] = str(before['pool_last_run']) if before['pool_last_run'] else None
    for key, value in body.model_dump().items():
        setattr(settings, key, value)
    db.add(AuditLog(actor_type='ADMIN', actor_id=admin.id, action='POOL_CONFIG_UPDATED', target_type='task_settings', target_id='1', details={'before': before, 'after': body.model_dump()}))
    db.commit()
    return pool_config_data(settings)


@admin_router.post('/pool/replenish')
def fill_pool(admin: Annotated[AdminUser, Depends(require_permission('rule:write'))], db: Annotated[Session, Depends(get_db)],
              idempotency_key: Annotated[str, Header(alias='Idempotency-Key', min_length=8, max_length=128)]):
    def produce():
        count = replenish_pool(db, force=True)
        db.add(AuditLog(actor_type='ADMIN', actor_id=admin.id, action='POOL_REPLENISHED', target_type='task_settings', target_id='1', details={'generated': count}))
        return {'generated': count}
    result = idempotent_response(db, 'pool-replenish', idempotency_key, {}, produce)
    db.commit()
    return result


@admin_router.get('/pool/orders')
def pool_orders(_: Annotated[AdminUser, Depends(require_permission('task:read'))], db: Annotated[Session, Depends(get_db)],
                status: Literal['AVAILABLE', 'CLAIMED', 'REMOVED'] = 'AVAILABLE', page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    query = select(MarketOrder).where(MarketOrder.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    items = db.scalars(query.order_by(MarketOrder.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {'items': [order_dict(order) for order in items], 'total': total, 'page': page, 'page_size': page_size}


@admin_router.post('/pool/remove')
def remove_pool_orders(body: PoolRemove, admin: Annotated[AdminUser, Depends(require_permission('task:write'))], db: Annotated[Session, Depends(get_db)]):
    orders = db.scalars(select(MarketOrder).where(MarketOrder.id.in_(body.ids)).order_by(MarketOrder.id).with_for_update().execution_options(populate_existing=True)).all()
    if len(orders) != len(set(body.ids)):
        raise HTTPException(404, detail='部分订单不存在')
    if any(order.status == 'CLAIMED' for order in orders):
        raise HTTPException(409, detail='部分订单已被领取，请刷新列表；本次没有下架任何订单')
    changed = []
    for order in orders:
        if order.status == 'AVAILABLE':
            order.status = 'REMOVED'
            changed.append(order.id)
    if changed:
        db.add(AuditLog(actor_type='ADMIN', actor_id=admin.id, action='POOL_ORDERS_REMOVED', target_type='market_order', target_id=str(changed[0]), details={'ids': changed, 'reason': body.reason}))
    db.commit()
    return {'removed': len(changed)}
