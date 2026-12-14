from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.database import get_db
from app.api.dependencies import require_permission
from app.api.serializers import task_dict, points_summary, redemption_dict, task_capacity
from app.models import (AdminUser, AuditLog, LoginAccount, TaskOrder, TaskStatus, MarketOrder,
    GenerationBatch, OperationalAlert, PlatformSettings, Redemption, PointsLedger)
from app.domain import utcnow, complete_task
from app.permissions import has_permission
from app.operations import platform_settings, page, scan_alerts, supply_metrics, reconcile_account

admin_router=APIRouter(prefix='/operations')
DB=Annotated[Session,Depends(get_db)]
Read=Annotated[AdminUser,Depends(require_permission('task:read'))]
Write=Annotated[AdminUser,Depends(require_permission('task:write'))]
Rules=Annotated[AdminUser,Depends(require_permission('rule:write'))]


def audit(db,actor,action,target,details):
    db.add(AuditLog(actor_type='ADMIN',actor_id=actor.id,action=action,target_type='operations',target_id=str(target),details=jsonable_encoder(details)))


def settings_data(item):
    return {col.name:getattr(item,col.name) for col in PlatformSettings.__table__.columns if col.name!='id'}


@admin_router.get('/settings')
def settings(_:Read,db:DB):
    item=platform_settings(db);db.commit();return settings_data(item)


class SettingsUpdate(BaseModel):
    claim_paused:bool=False
    pause_message:str=Field(min_length=2,max_length=500)
    support_text:str=Field(min_length=2,max_length=5000)
    announcement:str=Field(default='',max_length=5000)
    latest_version:str=Field(pattern=r'^\d+\.\d+\.\d+$',max_length=32)
    download_url:str=Field(default='',max_length=500)
    release_notes:str=Field(default='',max_length=5000)
    settlement_delay_seconds:int=Field(default=300,ge=10,le=86400)
    scheduler_stale_seconds:int=Field(default=60,ge=30,le=3600)
    @field_validator('download_url')
    @classmethod
    def https_only(cls,value):
        from urllib.parse import urlparse
        if value and (urlparse(value).scheme!='https' or not urlparse(value).hostname or urlparse(value).username):raise ValueError('下载地址必须是有效 HTTPS 地址')
        return value


@admin_router.put('/settings')
def update_settings(body:SettingsUpdate,actor:Rules,db:DB):
    platform_settings(db)
    item=db.scalar(select(PlatformSettings).where(PlatformSettings.id==1).with_for_update().execution_options(populate_existing=True))
    before=settings_data(item)
    for key,value in body.model_dump().items():setattr(item,key,value)
    audit(db,actor,'PLATFORM_SETTINGS_UPDATED',1,{'before':before,'after':body.model_dump()});db.commit();return settings_data(item)


@admin_router.get('/supply')
def supply(_:Read,db:DB):return supply_metrics(db)


@admin_router.get('/alerts')
def alerts(_:Read,db:DB,state:Literal['OPEN','RESOLVED','ALL']='OPEN',page_no:int=Query(1,ge=1)):
    q=select(OperationalAlert)
    if state!='ALL':q=q.where(OperationalAlert.resolved_at.is_(None) if state=='OPEN' else OperationalAlert.resolved_at.is_not(None))
    result=page(db,q.order_by(OperationalAlert.id.desc()),page_no)
    result['items']=[{c.name:getattr(x,c.name) for c in OperationalAlert.__table__.columns} for x in result['items']];return result


@admin_router.post('/alerts/scan')
def scan(actor:Write,db:DB):
    count=scan_alerts(db);audit(db,actor,'ALERT_SCAN',1,{'active':count});db.commit();return {'active':count}


class Reason(BaseModel):
    reason:str=Field(min_length=2,max_length=500)


@admin_router.post('/alerts/{alert_id}/acknowledge')
def acknowledge(alert_id:int,body:Reason,actor:Write,db:DB):
    item=db.scalar(select(OperationalAlert).where(OperationalAlert.id==alert_id).with_for_update())
    if not item:raise HTTPException(404,detail='告警不存在')
    if not item.acknowledged_at:
        item.acknowledged_at=utcnow();item.acknowledged_by=actor.id;item.note=body.reason
        audit(db,actor,'ALERT_ACKNOWLEDGED',alert_id,{'reason':body.reason})
    db.commit();return {'ok':True}


@admin_router.get('/exceptions')
def exceptions(_:Read,db:DB,page_no:int=Query(1,ge=1)):
    result=page(db,select(TaskOrder).where(TaskOrder.status==TaskStatus.CLAIMED,TaskOrder.due_at<=utcnow()).order_by(TaskOrder.due_at,TaskOrder.id),page_no)
    result['items']=[task_dict(x)|{'account_id':x.account_id} for x in result['items']];return result


@admin_router.post('/exceptions/{task_id}/retry')
def retry(task_id:int,body:Reason,actor:Write,db:DB):
    # Uses the same settlement transaction and uniqueness guarantees as workers.
    task=complete_task(db,task_id)
    audit(db,actor,'TASK_SETTLEMENT_RETRIED',task_id,{'reason':body.reason});db.commit();return task_dict(task)


@admin_router.get('/batches')
def batches(_:Read,db:DB,page_no:int=Query(1,ge=1)):
    result=page(db,select(GenerationBatch).order_by(GenerationBatch.id.desc()),page_no)
    ids=[x.id for x in result['items']]
    counts={}
    if ids:
        for batch_id,status,count in db.execute(select(MarketOrder.batch_id,MarketOrder.status,func.count()).where(MarketOrder.batch_id.in_(ids)).group_by(MarketOrder.batch_id,MarketOrder.status)):
            counts.setdefault(batch_id,{})[status]=count
    result['items']=[{'id':x.id,'config_revision':x.config_revision,'config_snapshot':x.config_snapshot,'replenishment_method':x.replenishment_method,'generated':x.generated,'created_at':x.created_at,'counts':counts.get(x.id,{})} for x in result['items']];return result


@admin_router.get('/batches/{batch_id}/orders')
def batch_orders(batch_id:int,_:Read,db:DB,page_no:int=Query(1,ge=1)):
    from app.pool import order_dict
    result=page(db,select(MarketOrder).where(MarketOrder.batch_id==batch_id).order_by(MarketOrder.id),page_no)
    result['items']=[order_dict(x) for x in result['items']];return result


@admin_router.post('/batches/{batch_id}/remove')
def remove_batch(batch_id:int,body:Reason,actor:Write,db:DB):
    if not db.get(GenerationBatch,batch_id):raise HTTPException(404,detail='批次不存在')
    items=db.scalars(select(MarketOrder).where(MarketOrder.batch_id==batch_id,MarketOrder.status=='AVAILABLE').order_by(MarketOrder.id).with_for_update().execution_options(populate_existing=True)).all()
    for item in items:item.status='REMOVED'
    audit(db,actor,'BATCH_STOCK_REMOVED',batch_id,{'reason':body.reason,'count':len(items)});db.commit();return {'removed':len(items)}


@admin_router.get('/config-history')
def history(_:Read,db:DB,page_no:int=Query(1,ge=1)):
    result=page(db,select(AuditLog).where(AuditLog.action.in_(['TASK_CONFIG_UPDATED','POOL_CONFIG_UPDATED','PLATFORM_SETTINGS_UPDATED'])).order_by(AuditLog.id.desc()),page_no)
    result['items']=[{'id':x.id,'action':x.action,'actor_id':x.actor_id,'created_at':x.created_at,'details':x.details} for x in result['items']];return result


@admin_router.get('/accounts/{account_id}/panorama')
def panorama(account_id:int,actor:Annotated[AdminUser,Depends(require_permission('account:read'))],db:DB):
    account=db.get(LoginAccount,account_id)
    if not account:raise HTTPException(404,detail='账号不存在')
    now=utcnow()
    tasks=db.scalars(select(TaskOrder).where(TaskOrder.account_id==account_id).order_by(TaskOrder.id.desc()).limit(20)).all()
    entries=db.scalars(select(PointsLedger).where(PointsLedger.account_id==account_id).order_by(PointsLedger.id.desc()).limit(20)).all()
    redemptions=db.scalars(select(Redemption).where(Redemption.account_id==account_id).order_by(Redemption.id.desc()).limit(20)).all()
    logs=db.scalars(select(AuditLog).where(AuditLog.target_type=='login_account',AuditLog.target_id==str(account_id)).order_by(AuditLog.id.desc()).limit(20)).all()
    if not has_permission(actor.role.permissions,'ledger:read'): entries=[]
    if not has_permission(actor.role.permissions,'redemption:read'): redemptions=[]
    if not has_permission(actor.role.permissions,'audit:read'): logs=[]
    if not has_permission(actor.role.permissions,'task:read'): tasks=[]
    pending=db.scalar(select(func.coalesce(func.sum(TaskOrder.points),0)).where(TaskOrder.account_id==account_id,TaskOrder.status==TaskStatus.CLAIMED,TaskOrder.due_at<=now))
    return {'id':account.id,'username':account.username,'status':account.status,'device_id':account.device_id,'max_active_tasks':account.max_active_tasks,'points':points_summary(account.points_account),'capacity':task_capacity(db,account,now),'pending_points':pending,'tasks':[task_dict(x) for x in tasks],'ledger':[{'id':x.id,'type':x.entry_type,'points':x.points,'available_delta':x.available_delta,'created_at':x.created_at} for x in entries],'redemptions':[redemption_dict(x) for x in redemptions],'audit':[{'id':x.id,'action':x.action,'created_at':x.created_at} for x in logs]}


@admin_router.post('/reconcile')
def reconcile(actor:Annotated[AdminUser,Depends(require_permission('ledger:read'))],db:DB,after_id:int=Query(0,ge=0),size:int=Query(100,ge=1,le=500)):
    ids=list(db.scalars(select(LoginAccount.id).where(LoginAccount.id>after_id).order_by(LoginAccount.id).limit(size)))
    results=[]
    for account_id in ids:
        results.append(reconcile_account(db,account_id))
        db.commit()  # release each wallet before checking the next account
    audit(db,actor,'POINTS_RECONCILED',ids[-1] if ids else 0,{'checked':len(ids),'differences':[x for x in results if not x['ok']]});db.commit()
    return {'items':results,'checked':len(ids),'next_after_id':ids[-1] if len(ids)==size else None}


@admin_router.get('/reconcile/history')
def reconciliation_history(_:Annotated[AdminUser,Depends(require_permission('ledger:read'))],db:DB,page_no:int=Query(1,ge=1)):
    result=page(db,select(AuditLog).where(AuditLog.action.in_(['AUTO_POINTS_RECONCILED','POINTS_RECONCILED'])).order_by(AuditLog.id.desc()),page_no)
    result['items']=[{'id':x.id,'action':x.action,'created_at':x.created_at,'details':x.details} for x in result['items']]
    return result
