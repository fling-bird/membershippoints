from app.models import MachineApplication, Customer
from app.machine_applications import application_dict
from datetime import datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, model_validator, field_validator
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session
from app.database import get_db
from app.api.dependencies import require_permission
from app.models import (AdminUser, Announcement, FAQ, Feedback, FeedbackReply, ServicePolicy, RedemptionProduct, ClientRelease,
    LoginAccount, TaskOrder, TaskStatus, Redemption, RedemptionStatus, OperationalAlert, AuditLog)
from app.domain import idempotent_response, utcnow, _as_utc_naive
from app.member_services import as_dict, audit, policy, notify, scheduler_health
from app.operations import page, platform_settings, supply_metrics
from app import oss_storage

admin_router=APIRouter(prefix='/services')
DB=Annotated[Session,Depends(get_db)]
Key=Annotated[str,Header(alias='Idempotency-Key',min_length=8,max_length=128)]
Content=Annotated[AdminUser,Depends(require_permission('announcement:write'))]
Support=Annotated[AdminUser,Depends(require_permission('feedback:write'))]
Publish=Annotated[AdminUser,Depends(require_permission('release:write'))]


def locked(db,cls,id,revision):
    item=db.scalar(select(cls).where(cls.id==id).with_for_update().execution_options(populate_existing=True))
    if not item:raise HTTPException(404,'记录不存在')
    if item.revision!=revision:raise HTTPException(409,'记录已被其他操作更新，请刷新后重试')
    return item

class AnnouncementBody(BaseModel):
    title:str=Field(min_length=2,max_length=200)
    content:str=Field(min_length=2,max_length=20000)
    status:Literal['DRAFT','PUBLISHED','OFFLINE']='DRAFT'
    pinned:bool=False
    starts_at:datetime|None=None
    ends_at:datetime|None=None
    revision:int=0
    @model_validator(mode='after')
    def times(self):
        if self.starts_at:self.starts_at=_as_utc_naive(self.starts_at)
        if self.ends_at:self.ends_at=_as_utc_naive(self.ends_at)
        if self.ends_at and self.starts_at and self.ends_at<=self.starts_at:raise ValueError('结束时间必须晚于开始时间')
        if self.status=='PUBLISHED' and self.ends_at and self.ends_at<=utcnow():raise ValueError('公告结束时间已过期')
        return self


@admin_router.get('/announcements')
def announcements(admin:Content,db:DB,page_no:int=Query(1,ge=1)):
    result=page(db,select(Announcement).order_by(Announcement.id.desc()),page_no)
    result['items']=[as_dict(x) for x in result['items']];return result


@admin_router.post('/announcements')
def create_announcement(body:AnnouncementBody,admin:Content,db:DB,key:Key):
    def produce():
        item=Announcement(**body.model_dump(exclude={'revision'}),created_by=admin.id)
        db.add(item);db.flush();audit(db,admin,'ANNOUNCEMENT_CREATED',item.id,as_dict(item));return as_dict(item)
    result=idempotent_response(db,f'announcement:{admin.id}',key,body.model_dump(),produce);db.commit();return result


@admin_router.put('/announcements/{id}')
def update_announcement(id:int,body:AnnouncementBody,admin:Content,db:DB,key:Key):
    def produce():
        item=locked(db,Announcement,id,body.revision);before=as_dict(item)
        for k,v in body.model_dump(exclude={'revision'}).items():setattr(item,k,v)
        item.revision+=1;item.updated_at=utcnow()
        audit(db,admin,'ANNOUNCEMENT_UPDATED',id,{'before':before,'after':as_dict(item)});return as_dict(item)
    result=idempotent_response(db,f'announcement-update:{admin.id}',key,{'id':id,**body.model_dump()},produce);db.commit();return result


@admin_router.get('/feedback')
def feedback(admin:Support,db:DB,state:Literal['ALL','OPEN','PROCESSING','CLOSED']='ALL',page_no:int=Query(1,ge=1)):
    q=select(Feedback)
    if state!='ALL':q=q.where(Feedback.status==state)
    result=page(db,q.order_by(Feedback.updated_at.desc(),Feedback.id.desc()),page_no)
    ids=[x.account_id for x in result['items']]
    names=dict(db.execute(select(LoginAccount.id,LoginAccount.username).where(LoginAccount.id.in_(ids))).all())
    result['items']=[as_dict(x)|{'username':names.get(x.account_id)} for x in result['items']];return result


@admin_router.get('/feedback/{id}')
def feedback_detail(id:int,admin:Support,db:DB):
    item=db.get(Feedback,id)
    if not item:raise HTTPException(404,'问题记录不存在')
    return as_dict(item)|{'replies':[as_dict(x) for x in db.scalars(select(FeedbackReply).where(FeedbackReply.feedback_id==id).order_by(FeedbackReply.id))]}

class HandleFeedback(BaseModel):
    content:str=Field(min_length=2,max_length=5000)
    status:Literal['OPEN','PROCESSING','CLOSED']
    revision:int
    assigned_to:int|None=None

@admin_router.post('/feedback/{id}/handle')
def handle_feedback(id:int,body:HandleFeedback,admin:Support,db:DB,key:Key):
    def produce():
        item=locked(db,Feedback,id,body.revision)
        owner=db.get(AdminUser,body.assigned_to or admin.id)
        from app.permissions import has_permission
        if not owner or not owner.is_active or not has_permission(owner.role.permissions,'feedback:write'):raise HTTPException(422,'负责人必须有问题处理权限')
        item.assigned_to=owner.id;item.status=body.status;item.revision+=1;item.updated_at=utcnow()
        db.add(FeedbackReply(feedback_id=id,actor_type='ADMIN',actor_id=admin.id,content=body.content))
        notify(db,item.account_id,f'feedback:{id}:{item.revision}','问题处理进度更新',body.content)
        audit(db,admin,'FEEDBACK_HANDLED',id,body.model_dump());return as_dict(item)
    result=idempotent_response(db,f'feedback-handle:{admin.id}',key,{'id':id,**body.model_dump()},produce);db.commit();return result


@admin_router.get('/policy')
def get_policy(admin:Annotated[AdminUser,Depends(require_permission('service:write'))],db:DB):return policy(db)

class PolicyBody(BaseModel):
    redemption_enabled:bool=False
    redemption_description:str=Field(max_length=5000)
    redemption_delivery:str=Field(max_length=5000)
    redemption_hours:int=Field(ge=1,le=720)
    support_text:str=Field(min_length=2,max_length=5000)
    reminders_enabled:bool=True
    reminder_interval_seconds:int=Field(default=60,ge=30,le=3600)
    revision:int

@admin_router.put('/policy')
def update_policy(body:PolicyBody,admin:Annotated[AdminUser,Depends(require_permission('service:write'))],db:DB,key:Key):
    def produce():
        platform_settings(db)
        from app.models import PlatformSettings
        db.scalar(select(PlatformSettings).where(PlatformSettings.id==1).with_for_update())
        item=db.scalar(select(ServicePolicy).where(ServicePolicy.id==1).with_for_update())
        if not item:
            if body.revision!=0:raise HTTPException(409,'设置已更新，请刷新')
            item=ServicePolicy(id=1,**body.model_dump());db.add(item)
        elif item.revision!=body.revision:raise HTTPException(409,'设置已更新，请刷新')
        for k,v in body.model_dump().items():setattr(item,k,v)
        item.revision+=1
        audit(db,admin,'SERVICE_POLICY_UPDATED',1,body.model_dump());db.flush();return as_dict(item)
    result=idempotent_response(db,f'policy:{admin.id}',key,body.model_dump(),produce);db.commit();return result


class RedemptionToggleBody(BaseModel):
    enabled:bool
    revision:int


@admin_router.put('/policy/redemption-toggle')
def toggle_redemption(body:RedemptionToggleBody,admin:Annotated[AdminUser,Depends(require_permission('service:write'))],db:DB,key:Key):
    def produce():
        platform_settings(db)
        from app.models import PlatformSettings
        db.scalar(select(PlatformSettings).where(PlatformSettings.id==1).with_for_update())
        item=db.scalar(select(ServicePolicy).where(ServicePolicy.id==1).with_for_update())
        if item and item.revision!=body.revision:raise HTTPException(409,'商城设置已更新，请刷新页面后重试')
        if not item:
            if body.revision!=0:raise HTTPException(409,'商城设置已更新，请刷新页面后重试')
            item=ServicePolicy(id=1,redemption_enabled=body.enabled,revision=1);db.add(item)
        else:
            item.redemption_enabled=body.enabled
            item.revision+=1
        audit(db,admin,'SERVICE_POLICY_UPDATED',1,{'redemption_enabled':body.enabled})
        db.flush()
        return {'redemption_enabled':item.redemption_enabled,'revision':item.revision}
    result=idempotent_response(db,f'policy-toggle:{admin.id}',key,body.model_dump(),produce);db.commit();return result


class RedemptionProductBody(BaseModel):
    name:str=Field(min_length=1,max_length=150)
    points:int=Field(gt=0,le=2_000_000_000)
    is_enabled:bool=True
    sort_order:int=Field(default=0,ge=0,le=100000)

    @field_validator('name')
    @classmethod
    def clean_name(cls,value):
        value=value.strip()
        if not value:raise ValueError('商品名称不能为空')
        return value


@admin_router.get('/redemption-products')
def list_redemption_products(admin:Annotated[AdminUser,Depends(require_permission('service:write'))],db:DB):
    return {'items':[as_dict(x) for x in db.scalars(select(RedemptionProduct).order_by(RedemptionProduct.sort_order,RedemptionProduct.id))]}


@admin_router.post('/redemption-products')
def create_redemption_product(body:RedemptionProductBody,admin:Annotated[AdminUser,Depends(require_permission('service:write'))],db:DB,key:Key):
    def produce():
        item=RedemptionProduct(**body.model_dump());db.add(item);db.flush()
        audit(db,admin,'REDEMPTION_PRODUCT_CREATED',item.id,body.model_dump());return as_dict(item)
    result=idempotent_response(db,f'redemption-product:{admin.id}',key,body.model_dump(),produce);db.commit();return result


@admin_router.put('/redemption-products/{product_id}')
def update_redemption_product(product_id:int,body:RedemptionProductBody,admin:Annotated[AdminUser,Depends(require_permission('service:write'))],db:DB,key:Key):
    def produce():
        item=db.scalar(select(RedemptionProduct).where(RedemptionProduct.id==product_id).with_for_update())
        if not item:raise HTTPException(404,'商城商品不存在')
        before=as_dict(item)
        for field,value in body.model_dump().items():setattr(item,field,value)
        item.updated_at=utcnow();audit(db,admin,'REDEMPTION_PRODUCT_UPDATED',item.id,{'before':before,'after':body.model_dump()});db.flush();return as_dict(item)
    result=idempotent_response(db,f'redemption-product:{admin.id}',key,{'id':product_id,**body.model_dump()},produce);db.commit();return result

class ReleaseUploadBody(BaseModel):
    version: str = Field(pattern=r'^\d+\.\d+\.\d+$', max_length=32)
    filename: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0)
    sha256: str = Field(pattern=r'^[a-fA-F0-9]{64}$')


class ReleaseUploadCheck(BaseModel):
    upload_token: str = Field(min_length=1, max_length=4096)


@admin_router.get('/releases/upload-config')
def release_upload_config(admin: Publish):
    return oss_storage.limits()


@admin_router.post('/releases/presign')
def presign_release(body: ReleaseUploadBody, admin: Publish, db: DB):
    existing = db.scalar(select(ClientRelease).where(ClientRelease.version == body.version))
    if existing:
        published = db.scalar(select(AuditLog.id).where(AuditLog.target_type=='member_services', AuditLog.target_id==str(existing.id), AuditLog.action.in_(['CLIENT_RELEASE_CREATED','CLIENT_RELEASE_UPDATED']), AuditLog.details['status'].as_string()=='PUBLISHED').limit(1))
        if published or existing.status == 'PUBLISHED':
            raise HTTPException(409, '已发布版本不能替换安装包，请创建新版本')
    return oss_storage.issue_upload(admin.id, body.version, body.filename, body.size, body.sha256)


@admin_router.post('/releases/verify-upload')
def verify_release_upload(body: ReleaseUploadCheck, admin: Publish):
    return oss_storage.verify_upload(body.upload_token, admin.id)


@admin_router.get('/releases/{id}/download')
def release_download(id: int, admin: Publish, db: DB):
    item = db.get(ClientRelease, id)
    if not item:
        raise HTTPException(404, '版本不存在')
    return {'url': oss_storage.download_url(item.download_url)}


class ReleaseBody(BaseModel):
    upload_token: str | None = Field(default=None, max_length=4096)
    version:str=Field(pattern=r'^\d+\.\d+\.\d+$',max_length=32)
    channel:Literal['TEST','STABLE']='TEST'
    status:Literal['DRAFT','PUBLISHED','OFFLINE']='DRAFT'
    download_url:str=Field(max_length=500)
    sha256:str=Field(pattern=r'^[a-fA-F0-9]{64}$')
    notes:str=Field(min_length=2,max_length=10000)
    min_supported_version:str=Field(default='1.0.0',pattern=r'^\d+\.\d+\.\d+$',max_length=32)
    revision:int=0
    @field_validator('download_url')
    @classmethod
    def url(cls,v):
        p=urlparse(v)
        if p.scheme!='https' or not p.hostname or p.username or p.password:raise ValueError('安装包必须使用 HTTPS 地址')
        return v
    @model_validator(mode='after')
    def versions(self):
        if tuple(map(int,self.min_supported_version.split('.')))>tuple(map(int,self.version.split('.'))):raise ValueError('最低兼容版本不能高于发布版本')
        return self

@admin_router.get('/releases')
def releases(admin:Publish,db:DB,page_no:int=Query(1,ge=1)):
    result=page(db,select(ClientRelease).order_by(ClientRelease.id.desc()),page_no)
    published_ids = set(db.scalars(select(AuditLog.target_id).where(AuditLog.target_type=='member_services', AuditLog.action.in_(['CLIENT_RELEASE_CREATED','CLIENT_RELEASE_UPDATED']), AuditLog.details['status'].as_string()=='PUBLISHED', AuditLog.target_id.in_([str(x.id) for x in result['items']]))))
    result['items']=[as_dict(x) | {'artifact_locked': x.status == 'PUBLISHED' or str(x.id) in published_ids} for x in result['items']];return result

@admin_router.post('/releases')
def create_release(body:ReleaseBody,admin:Publish,db:DB,key:Key):
    def produce():
        if db.scalar(select(ClientRelease.id).where(ClientRelease.version==body.version)):raise HTTPException(409,'版本号已存在，请编辑原记录')
        oss_storage.validate_release_upload(body, admin.id)
        item=ClientRelease(created_by=admin.id,**body.model_dump(exclude={'revision', 'upload_token'}));db.add(item);db.flush()
        audit(db,admin,'CLIENT_RELEASE_CREATED',item.id,as_dict(item));return as_dict(item)
    result=idempotent_response(db,f'release:{admin.id}',key,body.model_dump(),produce);db.commit();return result

@admin_router.put('/releases/{id}')
def update_release(id:int,body:ReleaseBody,admin:Publish,db:DB,key:Key):
    def produce():
        item=locked(db,ClientRelease,id,body.revision)
        if item.version!=body.version:raise HTTPException(422,'已有版本号不可修改')
        # Published artifacts are immutable. A replacement needs a new version.
        published=db.scalar(select(AuditLog.id).where(AuditLog.target_type=='member_services',AuditLog.target_id==str(id),AuditLog.action.in_(['CLIENT_RELEASE_CREATED','CLIENT_RELEASE_UPDATED']),AuditLog.details['status'].as_string()=='PUBLISHED').limit(1))
        if published and body.status=='DRAFT':raise HTTPException(409,'已发布版本只能下架或恢复发布，不能退回草稿')
        if published and any(getattr(item,k)!=getattr(body,k) for k in ['download_url','sha256','notes','min_supported_version']):raise HTTPException(409,'已发布安装包不可覆盖，请创建新版本')
        oss_storage.validate_release_upload(body, admin.id, item)
        for k,v in body.model_dump(exclude={'revision', 'upload_token'}).items():setattr(item,k,v)
        item.revision+=1;audit(db,admin,'CLIENT_RELEASE_UPDATED',id,as_dict(item));return as_dict(item)
    result=idempotent_response(db,f'release-update:{admin.id}',key,{'id':id,**body.model_dump()},produce);db.commit();return result

@admin_router.get('/overview')
def overview(admin:Annotated[AdminUser,Depends(require_permission('dashboard:read'))],db:DB):
    from app.permissions import has_permission
    result={};now=utcnow();cutoff=now-timedelta(days=7)
    if has_permission(admin.role.permissions,'task:read'):
        result['scheduler']=scheduler_health(db,platform_settings(db).scheduler_stale_seconds)
        result['supply']=supply_metrics(db)
        result['pending_tasks']=db.scalar(select(func.count()).select_from(TaskOrder).where(TaskOrder.status==TaskStatus.CLAIMED,TaskOrder.due_at<=now))
        result['alerts']=db.scalar(select(func.count()).select_from(OperationalAlert).where(OperationalAlert.resolved_at.is_(None)))
    if has_permission(admin.role.permissions,'redemption:read'):
        result['pending_redemptions']=db.scalar(select(func.count()).select_from(Redemption).where(Redemption.status==RedemptionStatus.SUBMITTED))
        result['overdue_redemptions']=db.scalar(select(func.count()).select_from(Redemption).where(Redemption.status.in_([RedemptionStatus.SUBMITTED,RedemptionStatus.APPROVED]),Redemption.created_at<now-timedelta(hours=policy(db)['redemption_hours'])))
    if has_permission(admin.role.permissions,'feedback:write'):
        result['open_feedback']=db.scalar(select(func.count()).select_from(Feedback).where(Feedback.status!='CLOSED'))
    if has_permission(admin.role.permissions,'account:read'):
        result['accounts']=db.scalar(select(func.count()).select_from(LoginAccount))
        result['logged_in_7d']=db.scalar(select(func.count(func.distinct(AuditLog.actor_id))).where(AuditLog.action=='CLIENT_LOGIN',AuditLog.created_at>=cutoff))
        result['claiming_7d']=db.scalar(select(func.count(func.distinct(TaskOrder.account_id))).where(TaskOrder.claimed_at>=cutoff))
        result['never_claimed']=db.scalar(select(func.count()).select_from(LoginAccount).where(~select(TaskOrder.id).where(TaskOrder.account_id==LoginAccount.id).exists()))
        result['no_running_tasks']=db.scalar(select(func.count()).select_from(LoginAccount).where(LoginAccount.status=='ACTIVE',~select(TaskOrder.id).where(TaskOrder.account_id==LoginAccount.id,TaskOrder.status==TaskStatus.CLAIMED,TaskOrder.due_at>now).exists()))
        # Measure actual return interval after completion, not sessions left open.
        from sqlalchemy import literal
        prev=func.lag(TaskOrder.due_at).over(partition_by=TaskOrder.account_id,order_by=[TaskOrder.claimed_at,TaskOrder.id])
        q=select(TaskOrder.claimed_at,prev.label('previous_due')).subquery()
        rows=db.execute(select(q.c.claimed_at,q.c.previous_due).where(q.c.claimed_at>=cutoff,q.c.claimed_at>=q.c.previous_due)).all()
        intervals=[(x.claimed_at-(datetime.fromisoformat(x.previous_due) if isinstance(x.previous_due,str) else x.previous_due)).total_seconds() for x in rows]
        result['return_interval_hours']=round(sum(intervals)/len(intervals)/3600,2) if intervals else None
        result['return_samples']=len(intervals)
    return result


@admin_router.get('/announcements/{id}/history')
def announcement_history(id:int,admin:Content,db:DB,page_no:int=Query(1,ge=1)):
    result=page(db,select(AuditLog).where(AuditLog.target_type=='member_services',AuditLog.target_id==str(id),AuditLog.action.in_(['ANNOUNCEMENT_CREATED','ANNOUNCEMENT_UPDATED'])).order_by(AuditLog.id.desc()),page_no)
    result['items']=[as_dict(x) for x in result['items']];return result


@admin_router.get('/releases/{id}/history')
def release_history(id:int,admin:Publish,db:DB,page_no:int=Query(1,ge=1)):
    result=page(db,select(AuditLog).where(AuditLog.target_type=='member_services',AuditLog.target_id==str(id),AuditLog.action.in_(['CLIENT_RELEASE_CREATED','CLIENT_RELEASE_UPDATED'])).order_by(AuditLog.id.desc()),page_no)
    result['items']=[as_dict(x) for x in result['items']];return result


class FAQBody(BaseModel):
    question: str = Field(min_length=2, max_length=200)
    answer: str = Field(min_length=2, max_length=20000)
    status: Literal['DRAFT', 'PUBLISHED', 'OFFLINE'] = 'DRAFT'
    sort_order: int = Field(default=0, ge=0, le=100000)
    revision: int = Field(default=0, ge=0)

    @field_validator('question', 'answer', mode='before')
    @classmethod
    def trim_content(cls, value):
        return value.strip() if isinstance(value, str) else value


@admin_router.get('/faqs')
def faqs(admin: Content, db: DB, page_no: int = Query(1, ge=1)):
    result = page(db, select(FAQ).order_by(FAQ.sort_order, FAQ.id), page_no)
    result['items'] = [as_dict(x) for x in result['items']]
    return result


@admin_router.post('/faqs')
def create_faq(body: FAQBody, admin: Content, db: DB, key: Key):
    def produce():
        item = FAQ(**body.model_dump(exclude={'revision'}), created_by=admin.id)
        db.add(item)
        db.flush()
        audit(db, admin, 'FAQ_CREATED', item.id, as_dict(item))
        return as_dict(item)
    result = idempotent_response(db, f'faq:{admin.id}', key, body.model_dump(), produce)
    db.commit()
    return result


@admin_router.put('/faqs/{id}')
def update_faq(id: int, body: FAQBody, admin: Content, db: DB, key: Key):
    def produce():
        item = locked(db, FAQ, id, body.revision)
        before = as_dict(item)
        for k, v in body.model_dump(exclude={'revision'}).items():
            setattr(item, k, v)
        item.revision += 1
        item.updated_at = utcnow()
        audit(db, admin, 'FAQ_UPDATED', id, {'before': before, 'after': as_dict(item)})
        return as_dict(item)
    result = idempotent_response(db, f'faq-update:{admin.id}', key, {'id': id, **body.model_dump()}, produce)
    db.commit()
    return result


Machines = Annotated[AdminUser, Depends(require_permission('machine:write'))]


@admin_router.get('/machine-applications')
def machine_applications(admin: Machines, db: DB, page_no: int = Query(1, ge=1),
                         state: Literal['ALL', 'SUBMITTED', 'PROCESSING', 'COMPLETED', 'REJECTED'] = 'ALL'):
    query = select(MachineApplication)
    if state != 'ALL':
        query = query.where(MachineApplication.status == state)
    result = page(db, query.order_by(MachineApplication.id.desc()), page_no)
    names = dict(db.execute(select(LoginAccount.id, LoginAccount.username).where(
        LoginAccount.id.in_([x.account_id for x in result['items']]))).all())
    owners = dict(db.execute(select(LoginAccount.id, LoginAccount.customer_id).where(
        LoginAccount.id.in_([x.account_id for x in result['items']]))).all())
    customer_ids = set(owners.values())
    customers = {x.id: x for x in db.scalars(select(Customer).where(Customer.id.in_(customer_ids)))}
    counts = dict(db.execute(select(LoginAccount.customer_id, func.count(LoginAccount.id))
        .where(LoginAccount.customer_id.in_(customer_ids)).group_by(LoginAccount.customer_id)).all())
    result['items'] = [application_dict(x) | {
        'username': names.get(x.account_id),
        'customer': {'id': c.id, 'name': c.name, 'account_prefix': c.account_prefix,
                     'account_seq': c.account_seq, 'account_count': counts.get(c.id, 0)} if c else None,
    } for x in result['items'] for c in [customers.get(owners.get(x.account_id))]]
    return result


class MachineHandleBody(BaseModel):
    status: Literal['PROCESSING', 'COMPLETED', 'REJECTED']
    note: str = Field(default='', max_length=2000)
    revision: int = Field(ge=1)

    @model_validator(mode='after')
    def reject_reason(self):
        self.note = self.note.strip()
        if self.status == 'REJECTED' and not self.note:
            raise ValueError('请填写未通过原因')
        return self


@admin_router.put('/machine-applications/{id}')
def handle_machine_application(id: int, body: MachineHandleBody, admin: Machines, db: DB, key: Key):
    def produce():
        item = locked(db, MachineApplication, id, body.revision)
        if item.status in {'COMPLETED', 'REJECTED'}:
            raise HTTPException(409, '申请已结束，不能重复处理')
        before = item.status
        item.status = body.status
        item.note = body.note
        item.handled_by = admin.id
        item.updated_at = utcnow()
        item.completed_at = item.updated_at if body.status == 'COMPLETED' else None
        item.revision += 1
        audit(db, admin, 'MACHINE_APPLICATION_HANDLED', id,
              {'before': before, 'after': item.status, 'quantity': item.quantity})
        status_label = {'PROCESSING': '处理中', 'COMPLETED': '已完成', 'REJECTED': '未通过'}[item.status]
        notify(db, item.account_id, f'machine:{id}:{item.revision}', '新机器开通申请进度更新',
               f'申请 #{id}（{item.quantity} 台）{status_label}。' + item.note)
        return {'id': id, 'status': item.status, 'revision': item.revision}
    result = idempotent_response(db, f'machine-handle:{admin.id}', key, {'id': id, **body.model_dump()}, produce)
    db.commit()
    return result
