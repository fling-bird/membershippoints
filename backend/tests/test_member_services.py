from datetime import datetime, timedelta
from uuid import uuid4
from sqlalchemy import select,func
from app.database import get_db
from app.models import MemberMessage,AdminUser,Role,SchedulerHeartbeat
from app.domain import claim_task,complete_task
from app.member_services import scheduler_health
from app.permissions import ROLE_DEFINITIONS
from app.security import hash_password
from test_api import make_client
from test_pool import session_headers


def write(c,url,h,body,method='post',key=None):
    return getattr(c,method)(url,headers=h|{'Idempotency-Key':key or uuid4().hex},json=body)


def test_announcements_lifecycle():
    c=make_client();a,u=session_headers(c)
    base=dict(title='服务通知',content='测试公告正文',pinned=True)
    draft=write(c,'/admin/services/announcements',a,base).json()
    assert c.get('/v1/services/announcements',headers=u[0]).json()['total']==0
    draft['status']='PUBLISHED'
    live=write(c,f"/admin/services/announcements/{draft['id']}",a,draft,'put').json()
    assert c.get('/v1/services/announcements/featured',headers=u[0]).json()[0]['title']=='服务通知'
    assert c.get('/v1/services/announcements',headers=u[0]).json()['unread']==1
    assert c.post(f"/v1/services/announcements/{draft['id']}/read",headers=u[0]).status_code==200
    assert c.get('/v1/services/announcements',headers=u[0]).json()['unread']==0
    assert c.get('/v1/services/announcements',headers=u[1]).json()['unread']==1
    assert write(c,f"/admin/services/announcements/{draft['id']}",a,draft,'put').status_code==409
    live['status']='OFFLINE'
    assert write(c,f"/admin/services/announcements/{draft['id']}",a,live,'put').status_code==200
    assert c.get('/v1/services/announcements',headers=u[0]).json()['total']==0
    future=(datetime.utcnow()+timedelta(days=1)).isoformat()+'Z'
    assert write(c,'/admin/services/announcements',a,base|{'status':'PUBLISHED','starts_at':future}).status_code==200
    assert c.get('/v1/services/announcements',headers=u[0]).json()['total']==0


def test_feedback_ownership_idempotence_and_reopen():
    c=make_client();a,u=session_headers(c)
    body=dict(subject='任务进度疑问',content='请协助检查任务的进度',category='TASK')
    first=write(c,'/v1/services/feedback',u[0],body,key='feedback-once').json()
    assert write(c,'/v1/services/feedback',u[0],body,key='feedback-once').json()['id']==first['id']
    url=f"/v1/services/feedback/{first['id']}"
    assert c.get(url,headers=u[1]).status_code==404
    handled=write(c,f"/admin/services/feedback/{first['id']}/handle",a,dict(content='问题已核实并处理',status='CLOSED',revision=first['revision'])).json()
    assert handled['status']=='CLOSED'
    assert c.get(url,headers=u[0]).json()['replies'][0]['actor_type']=='ADMIN'
    assert write(c,url+'/reply',u[0],{'content':'还有问题需要补充'}).status_code==200
    assert c.get(url,headers=u[0]).json()['status']=='OPEN'
    assert c.get('/v1/workspace/notifications',headers=u[0]).json()['items'][0]['title']=='问题处理进度更新'
    assert write(c,'/v1/services/feedback',u[1],body|{'task_id':99999}).status_code==404


def test_adjustment_retry_earnings_and_messages():
    c=make_client();a,u=session_headers(c)
    body=dict(account_id=1,delta_points=100,reason='测试人工补发')
    assert write(c,'/admin/adjustments',a,body,key='adjustment-once').status_code==200
    assert write(c,'/admin/adjustments',a,body,key='adjustment-once').status_code==200
    assert write(c,'/admin/adjustments',a,body|{'delta_points':200},key='adjustment-once').status_code==409
    assert write(c,'/admin/adjustments',a,body|{'delta_points':-20}).status_code==200
    gen=c.app.dependency_overrides[get_db]();db=next(gen)
    try:
        task=claim_task(db,1);complete_task(db,task.id,task.due_at);db.commit()
        assert db.scalar(select(func.count()).select_from(MemberMessage))==3
    finally:gen.close()
    o=c.get('/v1/account/overview',headers=u[0]).json()
    assert o['task_earned_points']==100 and o['adjustment_added_points']==100 and o['adjustment_deducted_points']==20 and o['available_points']==180
    assert c.get('/v1/workspace/notifications',headers=u[0]).json()['total']==3


def test_redemption_timeline_policy_and_notification_events():
    c=make_client();a,u=session_headers(c)
    write(c,'/admin/adjustments',a,dict(account_id=1,delta_points=100,reason='兑换测试补发'))
    r=write(c,'/v1/points/redemptions',u[0],{}).json();url=f"/admin/points/redemptions/{r['id']}/review"
    assert write(c,url,a,dict(action='approve',note='审核通过')).status_code==200
    assert write(c,url,a,dict(action='complete',note='已线下交付',reference_no='delivery-001')).status_code==200
    timeline=c.get(f"/v1/services/redemptions/{r['id']}/timeline",headers=u[0]).json()
    assert [x['action'] for x in timeline]==['SUBMITTED','REDEMPTION_APPROVED','REDEMPTION_COMPLETED']
    assert timeline[-1]['note']=='已线下交付' and timeline[-1]['reference_no']=='delivery-001'
    assert c.get(f"/v1/services/redemptions/{r['id']}/timeline",headers=u[1]).status_code==404
    titles=[x['title'] for x in c.get('/v1/workspace/notifications',headers=u[0]).json()['items']]
    assert '兑换审核通过' in titles and '兑换已完成' in titles
    p=c.get('/admin/services/policy',headers=a).json();p['redemption_description']=''
    assert write(c,'/admin/services/policy',a,p,'put').status_code==200
    assert write(c,'/v1/points/redemptions',u[0],{}).status_code==409


def test_release_channels_and_immutability():
    c=make_client();a,u=session_headers(c)
    body=dict(version='1.1.0',channel='TEST',status='PUBLISHED',download_url='https://example.invalid/client.exe',sha256='a'*64,notes='测试版本更新')
    r=write(c,'/admin/services/releases',a,body).json()
    assert c.get('/v1/services/release',headers=u[0]).json() is None
    r['channel']='STABLE';live=write(c,f"/admin/services/releases/{r['id']}",a,r,'put').json()
    assert c.get('/v1/services/release',headers=u[0]).json()['version']=='1.1.0'
    assert c.get(f"/admin/services/releases/{r['id']}/history",headers=a).json()['total']==2
    offline=write(c,f"/admin/services/releases/{r['id']}",a,live|{'status':'OFFLINE'},'put').json()
    assert write(c,f"/admin/services/releases/{r['id']}",a,offline|{'sha256':'b'*64},'put').status_code==409
    assert write(c,f"/admin/services/releases/{r['id']}",a,offline|{'status':'DRAFT'},'put').status_code==409
    live['sha256']='b'*64
    assert write(c,f"/admin/services/releases/{r['id']}",a,live,'put').status_code==409
    assert write(c,'/admin/services/releases',a,body|{'version':'1.2.0','download_url':'http://localhost/file'}).status_code==422


def test_operator_permissions():
    c=make_client();a,u=session_headers(c);gen=c.app.dependency_overrides[get_db]();db=next(gen)
    try:
        role=Role(code='OPERATOR',name='运营',permissions=ROLE_DEFINITIONS['OPERATOR']['permissions']);db.add(role);db.flush()
        db.add(AdminUser(username='operator',password_hash=hash_password('OperatorPassword123'),role_id=role.id));db.commit()
    finally:gen.close()
    login=c.post('/admin/auth/login',json={'username':'operator','password':'OperatorPassword123'}).json();op={'Authorization':f"Bearer {login['access_token']}"}
    assert c.get('/admin/services/announcements',headers=op).status_code==200
    assert c.get('/admin/services/feedback',headers=op).status_code==200
    assert c.get('/admin/services/releases',headers=op).status_code==403
    assert c.post('/admin/accounts/1/password/reveal',headers=op).status_code==403
    assert write(c,'/admin/adjustments',op,dict(account_id=1,delta_points=100,reason='权限测试')).status_code==403
    assert c.get('/admin/services/overview',headers=op).status_code==200


def test_health_requires_fresh_scan(db):
    assert not scheduler_health(db)['settlement']['healthy']
    db.add(SchedulerHeartbeat(name='settlement',succeeded_at=datetime.utcnow(),details={'failed':1}));db.commit()
    assert scheduler_health(db)['settlement']['healthy']
    db.get(SchedulerHeartbeat,'settlement').succeeded_at=datetime.utcnow()-timedelta(minutes=10);db.commit()
    assert not scheduler_health(db)['settlement']['healthy']


def test_delivery_role_cannot_approve_but_can_complete():
    c=make_client();a,u=session_headers(c)
    write(c,'/admin/adjustments',a,dict(account_id=1,delta_points=100,reason='角色测试积分'))
    item=write(c,'/v1/points/redemptions',u[0],{}).json()
    gen=c.app.dependency_overrides[get_db]();db=next(gen)
    try:
        role=Role(code='REDEMPTION_DELIVERY',name='交付',permissions=ROLE_DEFINITIONS['REDEMPTION_DELIVERY']['permissions']);db.add(role);db.flush()
        db.add(AdminUser(username='delivery',password_hash=hash_password('DeliveryPassword123'),role_id=role.id));db.commit()
    finally:gen.close()
    login=c.post('/admin/auth/login',json={'username':'delivery','password':'DeliveryPassword123'}).json();h={'Authorization':f"Bearer {login['access_token']}"}
    url=f"/admin/points/redemptions/{item['id']}/review"
    assert write(c,url,h,{'action':'approve'}).status_code==403
    assert write(c,url,a,{'action':'approve'}).status_code==200
    assert write(c,url,h,{'action':'complete','reference_no':'delivery-role-check'}).status_code==200
