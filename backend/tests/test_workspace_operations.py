from datetime import datetime, timedelta
from contextlib import contextmanager
from sqlalchemy import select, func
from app.database import get_db
from app.models import (TaskOrder, LoginAccount, PointsLedger, MarketOrder, OperationalAlert,
                       PlatformSettings, PointsAccount, AuditLog, Role, AdminUser)
from app.domain import complete_task
from app.security import hash_password
from test_api import make_client
from test_pool import session_headers


@contextmanager
def session(client):
    gen=client.app.dependency_overrides[get_db]();db=next(gen)
    try: yield db
    finally: gen.close()


def setup():
    client=make_client();admin,users=session_headers(client)
    orders=client.get('/v1/task-market',headers=users[0]).json()['items']
    return client,admin,users,orders


def batch(client,user,orders,key='test-batch-claim'):
    return client.post('/v1/workspace/claim-batch',headers=user|{'Idempotency-Key':key},json={'items':[{'id':x['id'],'config_revision':x['config_revision']} for x in orders]})


def test_batch_partial_success_idempotent_and_capacity():
    client,admin,users,orders=setup()
    with session(client) as db:
        account=db.scalar(select(LoginAccount).order_by(LoginAccount.id));account.max_active_tasks=1;db.commit()
    response=batch(client,users[0],orders[:3]);assert response.status_code==200,response.text
    result=response.json();assert sum(x['ok'] for x in result['items'])==1
    assert batch(client,users[0],orders[:3]).json()==result
    assert batch(client,users[0],orders[:2]).status_code==409
    metrics=client.get('/admin/operations/supply',headers=admin).json()
    assert metrics['claim_attempts']==3 and metrics['success_rate']==33.33
    assert batch(client,users[1],[orders[0],orders[0]],'duplicates-batch').status_code==422


def test_pause_blocks_claim_but_allows_settlement():
    client,admin,users,orders=setup()
    task=batch(client,users[0],orders[:1]).json()['items'][0]['task']
    cfg=client.get('/admin/operations/settings',headers=admin).json();cfg['claim_paused']=True
    assert client.put('/admin/operations/settings',headers=admin,json=cfg).status_code==200
    result=batch(client,users[0],orders[1:2],'paused-request').json()['items'][0]
    assert result['code']=='CLAIM_PAUSED'
    with session(client) as db:
        current=db.get(TaskOrder,task['id']);complete_task(db,current.id,current.due_at);db.commit()
    assert client.get('/v1/account/overview',headers=users[0]).json()['issued_points']==task['points']
    assert client.get('/v1/workspace/help',headers=users[0]).json()['claim_paused'] is True


def test_task_details_ledger_pagination_and_data_isolation():
    client,admin,users,orders=setup()
    result=batch(client,users[0],orders[:2]).json()['items']
    with session(client) as db:
        for row in result:
            task=db.get(TaskOrder,row['task']['id']);complete_task(db,task.id,task.due_at)
        db.commit()
    task_id=result[0]['task']['id']
    assert client.get(f'/v1/workspace/tasks/{task_id}',headers=users[1]).status_code==404
    detail=client.get(f'/v1/workspace/tasks/{task_id}',headers=users[0]).json()
    assert detail['ledger_id'] and 'last_completion_error' not in detail
    ledger=client.get('/v1/workspace/ledger?size=1&page_no=2',headers=users[0]).json()
    assert ledger['total']==2 and ledger['items'][0]['available_after']==100
    assert client.get('/v1/workspace/tasks?state=COMPLETED&size=1',headers=users[0]).json()['total']==2
    assert client.get('/v1/workspace/ledger?start=2026-11-03&end=2026-01-01',headers=users[0]).status_code==422
    assert client.get('/v1/workspace/ledger',headers=users[1]).json()['total']==0


def test_cancel_reason_and_redemption_processing_detail():
    client,admin,users,orders=setup()
    task=batch(client,users[0],orders[:1]).json()['items'][0]['task']
    assert client.post(f"/admin/tasks/{task['id']}/cancel",headers=admin,json={'reason':'异常任务测试'}).status_code==200
    assert client.get(f"/v1/workspace/tasks/{task['id']}",headers=users[0]).json()['cancel_reason']=='异常任务测试'
    task=batch(client,users[0],orders[1:2],'next-order-request').json()['items'][0]['task']
    with session(client) as db:
        current=db.get(TaskOrder,task['id']);complete_task(db,current.id,current.due_at);db.commit()
    request=client.post('/v1/points/redemptions',headers=users[0]|{'Idempotency-Key':'redeem-test-request'}).json()
    client.post(f"/admin/points/redemptions/{request['id']}/review",headers=admin,json={'action':'reject','note':'请联系运营核对'} )
    row=client.get('/v1/workspace/redemptions',headers=users[0]).json()['items'][0]
    assert row['review_note']=='请联系运营核对' and row['status']=='REJECTED'


def test_password_change_invalidates_old_session_and_notifications():
    client,admin,users,orders=setup()
    task=batch(client,users[0],orders[:1]).json()['items'][0]['task']
    with session(client) as db:
        account=db.scalar(select(LoginAccount).order_by(LoginAccount.id));account.password_hash=hash_password('OldPassword123');db.commit()
        task=db.get(TaskOrder,task['id']);complete_task(db,task.id,datetime.utcnow()+timedelta(days=2));db.commit()
    response=client.post('/v1/workspace/password',headers=users[0],json={'current_password':'OldPassword123','new_password':'NewPassword123'})
    assert response.status_code==200
    fresh={'Authorization':f"Bearer {response.json()['access_token']}"}
    assert client.get('/v1/workspace/help',headers=users[0]).status_code==401
    notice=client.get('/v1/workspace/notifications',headers=fresh)
    assert notice.status_code==200,notice.text
    assert notice.json()['total']==1
    assert client.post('/v1/workspace/notifications/read',headers=fresh,json={'through':notice.json()['server_time']}).status_code==200


def test_batches_and_alert_lifecycle():
    client,admin,users,orders=setup()
    batches=client.get('/admin/operations/batches',headers=admin).json()['items']
    assert batches[0]['generated']==200 and batches[0]['counts']['AVAILABLE']==200
    batch_id=batches[0]['id']
    batch(client,users[0],orders[:1])
    removed=client.post(f'/admin/operations/batches/{batch_id}/remove',headers=admin,json={'reason':'测试批次下架'})
    assert removed.json()['removed']==199
    client.post('/admin/operations/alerts/scan',headers=admin)
    alerts=client.get('/admin/operations/alerts',headers=admin).json()['items'];low=next(x for x in alerts if x['code']=='LOW_STOCK')
    assert client.post(f"/admin/operations/alerts/{low['id']}/acknowledge",headers=admin,json={'reason':'已接手补货'}).status_code==200
    client.post('/admin/pool/replenish',headers=admin|{'Idempotency-Key':'refill-for-alert-test'})
    client.post('/admin/operations/alerts/scan',headers=admin)
    resolved=client.get('/admin/operations/alerts?state=RESOLVED',headers=admin).json()['items']
    assert any(x['id']==low['id'] and x['acknowledged_at'] for x in resolved)


def test_safe_retry_and_reconciliation_detects_missing_ledger():
    client,admin,users,orders=setup()
    task=batch(client,users[0],orders[:1]).json()['items'][0]['task']
    with session(client) as db:
        current=db.get(TaskOrder,task['id']);current.claimed_at=datetime.utcnow()-timedelta(days=2);current.due_at=datetime.utcnow()-timedelta(days=1);db.commit()
    for _ in range(2):assert client.post(f"/admin/operations/exceptions/{task['id']}/retry",headers=admin,json={'reason':'处理延迟入账'}).status_code==200
    report=client.post('/admin/operations/reconcile',headers=admin).json()
    assert all(x['ok'] for x in report['items'])
    with session(client) as db:
        entry=db.scalar(select(PointsLedger).where(PointsLedger.task_id==task['id']));db.delete(entry);db.commit()
    report=client.post('/admin/operations/reconcile',headers=admin).json()
    assert any(not x['ok'] for x in report['items'])


def test_operations_permissions_and_download_validation():
    client,admin,users,orders=setup()
    from app.permissions import ROLE_DEFINITIONS
    with session(client) as db:
        role=Role(code='OPERATOR',name='运营',permissions=ROLE_DEFINITIONS['OPERATOR']['permissions']);db.add(role);db.flush()
        db.add(AdminUser(username='operator',password_hash=hash_password('Password123456'),role_id=role.id));db.commit()
        account_id=db.scalar(select(LoginAccount.id).order_by(LoginAccount.id))
    login=client.post('/admin/auth/login',json={'username':'operator','password':'Password123456'}).json();operator={'Authorization':f"Bearer {login['access_token']}"}
    assert client.post('/admin/operations/reconcile',headers=operator).status_code==403
    cfg=client.get('/admin/operations/settings',headers=admin).json()
    assert client.put('/admin/operations/settings',headers=operator,json=cfg).status_code==403
    cfg['download_url']='javascript:alert(1)'
    assert client.put('/admin/operations/settings',headers=admin,json=cfg).status_code==422
    panorama=client.get(f'/admin/operations/accounts/{account_id}/panorama',headers=operator).json()
    assert panorama['ledger']==[] and panorama['redemptions']==[] and panorama['audit']==[]


def test_background_reconciliation_opens_and_recovers_alert():
    from sqlalchemy.orm import sessionmaker
    from app.maintenance import reconcile_accounts_once
    from app.operations import scan_alerts
    from app.models import LedgerType
    client,admin,users,orders=setup()
    task=batch(client,users[0],orders[:1]).json()['items'][0]['task']
    with session(client) as db:
        current=db.get(TaskOrder,task['id']);complete_task(db,current.id,current.due_at);db.commit()
        account_id=current.account_id
        entry=db.scalar(select(PointsLedger).where(PointsLedger.task_id==task['id']));db.delete(entry);db.commit()
        factory=sessionmaker(bind=db.get_bind(),expire_on_commit=False)
    assert reconcile_accounts_once(session_factory=factory)==2
    with factory.begin() as db:
        alert=db.scalar(select(OperationalAlert).where(OperationalAlert.code==f'POINTS_MISMATCH:{account_id}'))
        assert alert and alert.resolved_at is None
        scan_alerts(db)
        assert alert.resolved_at is None
        db.add(PointsLedger(account_id=account_id,task_id=task['id'],entry_type=LedgerType.CHECKIN_ISSUE,points=100,available_delta=100,business_key=f"task:{task['id']}:issue"))
    reconcile_accounts_once(session_factory=factory)
    with factory() as db:
        alert=db.scalar(select(OperationalAlert).where(OperationalAlert.code==f'POINTS_MISMATCH:{account_id}'))
        assert alert.resolved_at is not None
    history=client.get('/admin/operations/reconcile/history',headers=admin).json()
    assert history['total']==2
