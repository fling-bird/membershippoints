from app.security import encrypt_pii
from pydantic import field_validator
from app.models import MachineApplication
from app.machine_applications import application_dict
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.api.dependencies import current_account
from app.models import LoginAccount, Announcement, AnnouncementRead, Feedback, FeedbackReply, TaskOrder, Redemption, AuditLog
from app.domain import idempotent_response, utcnow
from app.member_services import active_announcements, as_dict, policy, latest_release
from app.operations import page
from app import oss_storage

router=APIRouter(prefix='/services')
DB=Annotated[Session,Depends(get_db)]
Member=Annotated[LoginAccount,Depends(current_account)]
Key=Annotated[str,Header(alias='Idempotency-Key',min_length=8,max_length=128)]


@router.get('/public-help')
def public_help(db:DB):
    p=policy(db)
    return {'support_text':p['support_text']}


@router.get('/policy')
def service_policy(account:Member,db:DB):
    return policy(db)


@router.get('/release')
def release(account:Member,db:DB):
    item=latest_release(db)
    return as_dict(item) | {'download_url': oss_storage.download_url(item.download_url), 'download_endpoint': f'/v1/services/releases/{item.id}/download'} if item else None


@router.get('/releases/{id}/download')
def release_download(id: int, account: Member, db: DB):
    from app.models import ClientRelease
    item = db.get(ClientRelease, id)
    if not item or item.status != 'PUBLISHED' or item.channel != 'STABLE':
        raise HTTPException(404, '该版本未发布或已下架')
    return {'url': oss_storage.download_url(item.download_url)}


@router.get('/announcements')
def announcements(account:Member,db:DB,page_no:int=Query(1,ge=1)):
    result=page(db,active_announcements().order_by(Announcement.pinned.desc(),Announcement.updated_at.desc(),Announcement.id.desc()),page_no,20)
    reads={x.announcement_id:x.revision for x in db.scalars(select(AnnouncementRead).where(AnnouncementRead.account_id==account.id))}
    result['items']=[as_dict(x)|{'read':reads.get(x.id)==x.revision} for x in result['items']]
    result['unread']=sum(reads.get(x.id)!=x.revision for x in db.scalars(active_announcements()))
    return result


@router.get('/announcements/featured')
def featured(account:Member,db:DB):
    from app.models import Announcement
    return [as_dict(x) for x in db.scalars(active_announcements().where(Announcement.pinned==True).order_by(Announcement.id.desc()).limit(3))]


@router.post('/announcements/{announcement_id}/read')
def mark_announcement(announcement_id:int,account:Member,db:DB):
    from app.models import Announcement
    db.scalar(select(LoginAccount).where(LoginAccount.id==account.id).with_for_update())
    item=db.scalar(active_announcements().where(Announcement.id==announcement_id))
    if not item:raise HTTPException(404,'公告已下架或尚未生效')
    record=db.get(AnnouncementRead,(account.id,item.id))
    if record:record.revision=item.revision;record.read_at=utcnow()
    else:db.add(AnnouncementRead(account_id=account.id,announcement_id=item.id,revision=item.revision))
    db.commit();return {'ok':True}


class FeedbackCreate(BaseModel):
    category:Literal['TASK','REDEMPTION','PASSWORD','DEVICE','OTHER']='OTHER'
    subject:str=Field(min_length=2,max_length=200)
    content:str=Field(min_length=5,max_length=5000)
    task_id:int|None=Field(default=None,gt=0)
    redemption_id:int|None=Field(default=None,gt=0)

class Reply(BaseModel):
    content:str=Field(min_length=2,max_length=5000)


def own_feedback(db,id,account,lock=False):
    q=select(Feedback).where(Feedback.id==id,Feedback.account_id==account.id)
    item=db.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q)
    if not item:raise HTTPException(404,'问题记录不存在')
    return item


@router.post('/feedback')
def create_feedback(body:FeedbackCreate,account:Member,db:DB,key:Key):
    for cls,id in [(TaskOrder,body.task_id),(Redemption,body.redemption_id)]:
        if id and not db.scalar(select(cls).where(cls.id==id,cls.account_id==account.id)):
            raise HTTPException(404,'关联记录不存在')
    def produce():
        item=Feedback(account_id=account.id,**body.model_dump());db.add(item);db.flush();return as_dict(item)
    result=idempotent_response(db,f'feedback:{account.id}',key,body.model_dump(),produce)
    db.commit();return result


@router.get('/feedback')
def feedback(account:Member,db:DB,page_no:int=Query(1,ge=1)):
    result=page(db,select(Feedback).where(Feedback.account_id==account.id).order_by(Feedback.updated_at.desc(),Feedback.id.desc()),page_no)
    result['items']=[as_dict(x) for x in result['items']];return result


@router.get('/feedback/{id}')
def feedback_detail(id:int,account:Member,db:DB):
    item=own_feedback(db,id,account)
    return as_dict(item)|{'replies':[as_dict(x) for x in db.scalars(select(FeedbackReply).where(FeedbackReply.feedback_id==id).order_by(FeedbackReply.id))]}


@router.post('/feedback/{id}/reply')
def reply(id:int,body:Reply,account:Member,db:DB,key:Key):
    def produce():
        item=own_feedback(db,id,account,True)
        item.status='OPEN';item.revision+=1;item.updated_at=utcnow()
        db.add(FeedbackReply(feedback_id=id,actor_type='MEMBER',actor_id=account.id,content=body.content))
        return {'ok':True}
    result=idempotent_response(db,f'feedback-reply:{account.id}',key,{'id':id,**body.model_dump()},produce)
    db.commit();return result


@router.get('/redemptions/{id}/timeline')
def timeline(id:int,account:Member,db:DB):
    item=db.scalar(select(Redemption).where(Redemption.id==id,Redemption.account_id==account.id))
    if not item:raise HTTPException(404,'兑换记录不存在')
    logs=db.scalars(select(AuditLog).where(AuditLog.target_id==str(id),AuditLog.action.like('REDEMPTION_%')).order_by(AuditLog.id)).all()
    # All audit payloads are reduced to member-visible facts.
    return [{'action':'SUBMITTED','created_at':item.created_at,'note':'兑换申请已提交'}]+[
        {'action':x.action,'created_at':x.created_at,'note':(x.details or {}).get('note') or '',
         'reference_no':(x.details or {}).get('reference_no')} for x in logs]


class MachineApplicationBody(BaseModel):
    phone: str = Field(pattern=r'^1[3-9][0-9]{9}$')
    address: str = Field(min_length=5, max_length=500)
    quantity: int = Field(strict=True, ge=1, le=10000)

    @field_validator('phone', 'address', mode='before')
    @classmethod
    def trim_fields(cls, value):
        return value.strip() if isinstance(value, str) else value


@router.get('/machine-applications')
def machine_applications(account: Member, db: DB, page_no: int = Query(1, ge=1)):
    result = page(db, select(MachineApplication).where(MachineApplication.account_id == account.id)
                  .order_by(MachineApplication.id.desc()), page_no)
    result['items'] = [application_dict(item) for item in result['items']]
    return result


@router.post('/machine-applications')
def submit_machine_application(body: MachineApplicationBody, account: Member, db: DB, key: Key):
    def produce():
        item = MachineApplication(account_id=account.id, phone_encrypted=encrypt_pii(body.phone),
                                  address_encrypted=encrypt_pii(body.address), quantity=body.quantity)
        db.add(item)
        db.flush()
        return {'id': item.id}
    # Keep contact data out of the idempotency response cache.
    result = idempotent_response(db, f'machine-application:{account.id}', key, body.model_dump(), produce)
    db.commit()
    return result
