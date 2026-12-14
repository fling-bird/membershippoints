from datetime import date, datetime
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Query, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func, String
from sqlalchemy.orm import Session
from app.database import get_db
from app.api.dependencies import current_account, token_pair
from app.api.serializers import task_dict, redemption_dict
from app.models import FAQ, LoginAccount, TaskOrder, TaskStatus, PointsLedger, Redemption, AuditLog, NotificationRead
from app.domain import utcnow, claim_task, idempotent_response, DomainError
from app.security import verify_password, hash_password, encrypt_account_password
from app.operations import page, date_filters, ledger_query, platform_settings, record_observation

router=APIRouter()
DB=Annotated[Session,Depends(get_db)]
Member=Annotated[LoginAccount,Depends(current_account)]


def member_task(task):
    data=task_dict(task)
    # Internal exceptions may contain SQL or infrastructure details.
    data.pop('last_completion_error',None)
    return data


@router.get('/workspace/tasks')
def tasks(account:Member, db:DB, state:Literal['RUNNING','PENDING','COMPLETED','CANCELLED','ALL']='RUNNING', page_no:int=Query(1,ge=1), size:int=Query(20,ge=1,le=100), sort:Literal['due','newest']='due', start:date|None=None,end:date|None=None):
    q=select(TaskOrder).where(TaskOrder.account_id==account.id,*date_filters(TaskOrder.claimed_at,start,end))
    if state in ('RUNNING','PENDING'):q=q.where(TaskOrder.status==TaskStatus.CLAIMED,TaskOrder.due_at>utcnow() if state=='RUNNING' else TaskOrder.due_at<=utcnow())
    elif state!='ALL':q=q.where(TaskOrder.status==TaskStatus(state))
    q=q.order_by(TaskOrder.due_at,TaskOrder.id) if sort=='due' else q.order_by(TaskOrder.id.desc())
    result=page(db,q,page_no,size);result['items']=[member_task(x) for x in result['items']];return result


@router.get('/workspace/tasks/{task_id}')
def detail(task_id:int,account:Member,db:DB):
    task=db.scalar(select(TaskOrder).where(TaskOrder.id==task_id,TaskOrder.account_id==account.id))
    if not task:raise HTTPException(404,detail='任务不存在')
    cancellation=db.scalar(select(AuditLog).where(AuditLog.action=='TASK_CANCELLED',AuditLog.target_id==str(task.id)).order_by(AuditLog.id.desc()))
    ledger=db.scalar(select(PointsLedger).where(PointsLedger.task_id==task.id))
    return {**member_task(task),'cancel_reason':(cancellation.details or {}).get('reason') if cancellation else None,'ledger_id':ledger.id if ledger else None,'settlement_message':'已到期，正在等待服务端入账' if task.status==TaskStatus.CLAIMED and task.due_at<=utcnow() else None}


@router.get('/workspace/ledger')
def ledger(account:Member,db:DB,page_no:int=Query(1,ge=1),size:int=Query(20,ge=1,le=100),direction:Literal['ALL','IN','OUT']='ALL',category:Literal['ALL','TASK','SIGNIN']='ALL',start:date|None=None,end:date|None=None):
    source=ledger_query(account.id);filters=date_filters(source.c.created_at,start,end)
    if direction!='ALL':filters.append(source.c.available_delta>0 if direction=='IN' else source.c.available_delta<0)
    if category=='TASK':filters.append(source.c.type=='CHECKIN_ISSUE')
    elif category=='SIGNIN':filters.append(source.c.type=='DAILY_SIGNIN')
    q=select(source).where(*filters)
    total=db.scalar(select(func.count()).select_from(q.subquery()))
    rows=db.execute(q.order_by(source.c.id.desc()).offset((page_no-1)*size).limit(size)).mappings().all()
    return {'items':[dict(x) for x in rows],'total':total,'page':page_no,'page_size':size}


@router.get('/workspace/redemptions')
def redemptions(account:Member,db:DB,page_no:int=Query(1,ge=1),size:int=Query(20,ge=1,le=100),start:date|None=None,end:date|None=None):
    result=page(db,select(Redemption).where(Redemption.account_id==account.id,*date_filters(Redemption.created_at,start,end)).order_by(Redemption.id.desc()),page_no,size)
    result['items']=[redemption_dict(x) for x in result['items']];return result


class PasswordChange(BaseModel):
    current_password:str=Field(min_length=1,max_length=128)
    new_password:str=Field(min_length=10,max_length=128)


@router.post('/workspace/password')
def password(body:PasswordChange,account:Member,db:DB):
    account=db.scalar(select(LoginAccount).where(LoginAccount.id==account.id).with_for_update().execution_options(populate_existing=True))
    if not verify_password(body.current_password,account.password_hash):raise HTTPException(400,detail='当前密码不正确')
    account.password_hash=hash_password(body.new_password)
    account.password_encrypted=encrypt_account_password(body.new_password)
    account.session_version+=1
    db.add(AuditLog(actor_type='ACCOUNT',actor_id=account.id,action='MEMBER_PASSWORD_CHANGED',target_type='login_account',target_id=str(account.id)))
    db.commit();return token_pair('client',account.id,account.session_version)


@router.get('/workspace/help')
def help_info(account:Member,db:DB):
    cfg=platform_settings(db);db.commit()
    return {key:getattr(cfg,key) for key in ['claim_paused','pause_message','support_text','announcement','latest_version','download_url','release_notes']} | {'device_id':account.device_id,'username':account.username,'max_active_tasks':account.max_active_tasks,'faq':[{'id':item.id,'question':item.question,'answer':item.answer} for item in db.scalars(select(FAQ).where(FAQ.status=='PUBLISHED').order_by(FAQ.sort_order,FAQ.id))]}


class BatchItem(BaseModel):
    id:int=Field(gt=0)
    config_revision:int=Field(gt=0)
class BatchClaim(BaseModel):
    items:list[BatchItem]=Field(min_length=1,max_length=100)


@router.post('/workspace/claim-batch')
def batch_claim(body:BatchClaim,account:Member,db:DB,key:Annotated[str,Header(alias='Idempotency-Key',min_length=8,max_length=128)]):
    if len({x.id for x in body.items})!=len(body.items):raise HTTPException(422,detail='不能重复选择同一订单')
    def produce():
        result=[]
        for item in sorted(body.items,key=lambda x:x.id):
            try:
                with db.begin_nested():
                    task=claim_task(db,account.id,market_slot=item.id,config_revision=item.config_revision)
                    data=member_task(task)
                record_observation(db,'CLAIM_SUCCESS')
                result.append({'order_id':item.id,'ok':True,'task':data})
            except DomainError as exc:
                record_observation(db,'CLAIM_CONFLICT' if exc.code=='ORDER_UNAVAILABLE' else 'CLAIM_FAILED')
                result.append({'order_id':item.id,'ok':False,'code':exc.code,'message':exc.message})
        return {'items':result}
    result=idempotent_response(db,f'batch-claim:{account.id}',key,body.model_dump(),produce)
    db.commit();return result


@router.get('/workspace/notifications')
def notifications(account:Member,db:DB,page_no:int=Query(1,ge=1),size:int=Query(20,ge=1,le=100)):
    from sqlalchemy import union_all, literal, exists
    from app.models import MemberMessage
    # Historical records remain visible without duplicating new event messages.
    msg=select((literal('event:')+func.cast(MemberMessage.id,String)).label('id'),MemberMessage.title,MemberMessage.created_at,MemberMessage.points,MemberMessage.content,MemberMessage.task_id,MemberMessage.redemption_id).where(MemberMessage.account_id==account.id)
    tasks=select((literal('task:')+func.cast(TaskOrder.id,String)).label('id'),literal('任务已完成').label('title'),TaskOrder.completed_at.label('created_at'),TaskOrder.issued_points.label('points'),literal('').label('content'),TaskOrder.id.label('task_id'),literal(None).label('redemption_id')).where(TaskOrder.account_id==account.id,TaskOrder.status==TaskStatus.COMPLETED,~exists(select(MemberMessage.id).where(MemberMessage.event_key==literal('task:')+func.cast(TaskOrder.id,String)+literal(':completed'))))
    reds=select((literal('redemption:')+func.cast(Redemption.id,String)).label('id'),literal('历史兑换状态').label('title'),func.coalesce(Redemption.completed_at,Redemption.reviewed_at).label('created_at'),Redemption.points,literal('').label('content'),literal(None).label('task_id'),Redemption.id.label('redemption_id')).where(Redemption.account_id==account.id,Redemption.reviewed_at.is_not(None),~exists(select(MemberMessage.id).where(MemberMessage.redemption_id==Redemption.id)))
    source=union_all(msg,tasks,reds).subquery();read=db.get(NotificationRead,account.id)
    total=db.scalar(select(func.count()).select_from(source));unread=db.scalar(select(func.count()).select_from(source).where(source.c.created_at>read.read_at)) if read else total
    rows=db.execute(select(source).order_by(source.c.created_at.desc(),source.c.id).offset((page_no-1)*size).limit(size)).mappings().all()
    return {'items':[dict(x)|{'read':bool(read and x['created_at']<=read.read_at)} for x in rows],'total':total,'unread':unread,'server_time':utcnow()}



class ReadNotifications(BaseModel):
    through:datetime

@router.post('/workspace/notifications/read')
def read_notifications(body:ReadNotifications,account:Member,db:DB):
    from app.domain import _as_utc_naive
    timestamp=min(_as_utc_naive(body.through),utcnow())
    db.scalar(select(LoginAccount).where(LoginAccount.id==account.id).with_for_update())
    read=db.get(NotificationRead,account.id)
    if read:read.read_at=max(read.read_at,timestamp)
    else:db.add(NotificationRead(account_id=account.id,read_at=timestamp))
    db.commit();return {'ok':True}
