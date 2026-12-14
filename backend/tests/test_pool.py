from datetime import datetime, timedelta
import pytest
from sqlalchemy import func, select
from app.api import get_db
from app.domain import claim_task, complete_task, DomainError
from app.models import MarketOrder, TaskOrder, TaskSettings
from app.pool import replenish_pool, pool_stats, sample_orders
from test_api import make_client
from test_domain import make_account


def session_headers(client):
    token = client.post('/admin/auth/login', json={'username':'admin','password':'StrongPassword123'}).json()['access_token']
    admin = {'Authorization': f'Bearer {token}'}
    customer = client.post('/admin/customers', headers=admin, json={'name':'池测试','phone':'13500000000','id_number':'pool123456','account_prefix':'pool'}).json()
    accounts = client.post(f"/admin/customers/{customer['id']}/accounts/batch", headers={**admin, "Idempotency-Key": __import__("uuid").uuid4().hex}, json={'count':2}).json()['items']
    users = []
    for item in accounts:
        token = client.post('/v1/auth/login', json={'username':item['username'],'password':item['initial_password'],'device_id':item['username']}).json()['access_token']
        users.append({'Authorization': f'Bearer {token}'})
    return admin, users


def test_shared_inventory_conflict_idempotence_and_statistics():
    client = make_client()
    admin, users = session_headers(client)
    before = client.get('/admin/pool', headers=admin).json()
    assert before['available'] == 200
    offer = client.get('/v1/task-market', headers=users[0]).json()['items'][0]
    def claim(user, key):
        return client.post(f"/v1/task-market/{offer['id']}/claim", headers=user | {'Idempotency-Key':key}, json={'config_revision':offer['config_revision']})
    first = claim(users[0], 'first-pool-request')
    assert first.status_code == 200
    assert first.json()['pool_order_id'] == offer['id']
    assert claim(users[0], 'first-pool-request').json()['id'] == first.json()['id']
    assert claim(users[1], 'different-user-request').status_code == 409
    after = client.get('/admin/pool', headers=admin).json()
    assert after['available'] == 199
    assert after['today_claims'] == after['last_hour_claims'] == 1
    assert sum(item['count'] for item in after['hourly']) == 1
    assert len(after['hourly']) == 24 and len(after['daily']) == 30
    offers = client.get('/v1/task-market', headers=users[1]).json()['items']
    assert len(offers) == 100 and offer['id'] not in {item['id'] for item in offers}
    gen = client.app.dependency_overrides[get_db]()
    db = next(gen)
    try:
        task = db.get(TaskOrder, first.json()['id'])
        complete_task(db, task.id, task.due_at)
        db.commit()
    finally:
        gen.close()
    assert claim(users[1], 'completed-not-reusable').status_code == 409
    assert client.get('/admin/pool', headers=admin).json()['completed'] == 1


def test_refill_threshold_batch_target_and_pause(db):
    account, _ = make_account(db)
    settings = db.get(TaskSettings, 1)
    settings.pool_low = 190
    settings.pool_batch = 4
    db.commit()
    for _ in range(10):
        claim_task(db, account.id)
    db.commit()
    assert replenish_pool(db) == 4
    from app.models import GenerationBatch
    assert db.scalar(select(GenerationBatch).order_by(GenerationBatch.id.desc())).replenishment_method == 'AUTO'
    db.commit()
    assert replenish_pool(db) == 4  # Continue beyond threshold until target.
    db.commit()
    assert replenish_pool(db) == 2
    db.commit()
    assert replenish_pool(db) == 0
    db.commit()
    settings.pool_auto = False
    db.commit()
    claim_task(db, account.id)
    db.commit()
    assert replenish_pool(db) == 0
    assert replenish_pool(db, force=True) == 1
    assert db.scalar(select(GenerationBatch).order_by(GenerationBatch.id.desc())).replenishment_method == 'MANUAL'
    db.commit()
    assert db.scalar(select(func.count()).select_from(MarketOrder).where(MarketOrder.status == 'AVAILABLE')) == 200


def test_new_rules_only_apply_to_new_stock_and_range_formula():
    client = make_client()
    admin, users = session_headers(client)
    old = client.get('/v1/task-market', headers=users[0]).json()['items'][0]
    ranges = {'min_task_hours':2,'max_task_hours':5,'min_unit_points':3,'max_unit_points':9,'market_size':20,'ip_lines':['线路 A','线路 B'],'task_types':['类型 A','类型 B']}
    assert client.put('/admin/task-config', headers=admin, json=ranges).status_code == 200
    assert client.put('/admin/pool/config', headers=admin, json={'pool_target':300,'pool_low':100,'pool_batch':100,'pool_auto':False}).status_code == 200
    fill_headers = admin | {'Idempotency-Key':'manual-pool-fill'}
    assert client.post('/admin/pool/replenish', headers=fill_headers).json()['generated'] == 100
    assert client.post('/admin/pool/replenish', headers=fill_headers).json()['generated'] == 100
    assert client.get('/admin/pool', headers=admin).json()['available'] == 300
    newest = client.get('/admin/pool/orders', headers=admin).json()['items']
    for order in newest:
        assert order['ip_line'] in ranges['ip_lines']
        assert order['task_type'] in ranges['task_types']
        assert 2 <= order['duration_seconds'] // 3600 <= 5
        assert 3 <= order['unit_points'] <= 9
        assert order['points'] == order['duration_seconds'] // 3600 * order['unit_points']
    response = client.post(f"/v1/task-market/{old['id']}/claim", headers=users[0] | {'Idempotency-Key':'old-stock-after-change'}, json={'config_revision':old['config_revision']})
    assert response.status_code == 200 and response.json()['points'] == old['points']
    selected = newest[0]
    assert client.put('/admin/task-config', headers=admin, json={**ranges, 'ip_lines':['新线路'], 'task_types':[]}).status_code == 200
    current = client.post(f"/v1/task-market/{selected['id']}/claim", headers=users[1] | {'Idempotency-Key':'new-stock-after-change'}, json={'config_revision':selected['config_revision']}).json()
    for key in ('points','unit_points','duration_seconds','ip_line','task_type'):
        assert current[key] == selected[key]
    for invalid in ({**ranges,'min_task_hours':6},{**ranges,'min_unit_points':10},{**ranges,'max_unit_points':None},{**ranges,'ip_lines':[' ']},{**ranges,'task_types':['a'*101]}):
        assert client.put('/admin/task-config', headers=admin, json=invalid).status_code == 422


def test_admin_remove_atomic_and_permissions():
    client = make_client()
    admin, users = session_headers(client)
    offers = client.get('/v1/task-market', headers=users[0]).json()['items']
    first, second = offers[:2]
    client.post(f"/v1/task-market/{first['id']}/claim", headers=users[0] | {'Idempotency-Key':'before-admin-remove'}, json={'config_revision':first['config_revision']})
    payload = {'ids':[first['id'],second['id']],'reason':'调整库存'}
    assert client.post('/admin/pool/remove', headers=admin, json=payload).status_code == 409
    assert client.post('/admin/pool/remove', headers=admin, json={'ids':[second['id']],'reason':'调整库存'}).json()['removed'] == 1
    assert client.post('/admin/pool/remove', headers=admin, json={'ids':[second['id']],'reason':'调整库存'}).json()['removed'] == 0
    response = client.post(f"/v1/task-market/{second['id']}/claim", headers=users[1] | {'Idempotency-Key':'removed-stock-claim'}, json={'config_revision':second['config_revision']})
    assert response.status_code == 409
    assert client.get('/admin/pool', headers=users[0]).status_code in (401,403)
    assert client.put('/admin/pool/config', headers=admin, json={'pool_target':10,'pool_low':10,'pool_batch':5,'pool_auto':True}).status_code == 422


def test_pool_hourly_daily_use_shanghai_boundaries(db):
    account, _ = make_account(db)
    boundary = datetime(2026, 11, 2, 16, 0)  # Shanghai Nov 3 midnight
    claim_task(db, account.id, now=boundary - timedelta(seconds=1))
    claim_task(db, account.id, now=boundary + timedelta(seconds=1))
    db.commit()
    stats = pool_stats(db, boundary + timedelta(minutes=30))
    assert stats['today_claims'] == 1 and stats['last_hour_claims'] == 2
    assert stats['daily'][-1] == {'bucket':'2026-11-03','count':1}
    assert stats['hourly'][-1] == {'bucket':'2026-11-03 00:00','count':1}


def test_sampling_is_bounded_without_reserving_stock(db):
    make_account(db)
    selections = [{order.id for order in sample_orders(db,20)} for _ in range(4)]
    assert all(len(items) == 20 for items in selections)
    assert len(set.union(*selections)) > 20
    assert db.scalar(select(func.count()).select_from(MarketOrder).where(MarketOrder.status == 'AVAILABLE')) == 200


def test_refill_failure_is_reported_and_recovers(db, monkeypatch):
    from sqlalchemy.orm import sessionmaker
    from app.maintenance import replenish_pool_once
    from app import pool
    make_account(db)
    factory = sessionmaker(bind=db.bind)
    original = pool.replenish_pool
    def fail(*args, **kwargs):
        raise RuntimeError('test refill failure')
    monkeypatch.setattr(pool, 'replenish_pool', fail)
    assert replenish_pool_once(factory) == 0
    db.expire_all()
    assert 'test refill failure' in db.get(TaskSettings, 1).pool_last_error
    monkeypatch.setattr(pool, 'replenish_pool', original)
    assert replenish_pool_once(factory) == 0
    db.expire_all()
    assert db.get(TaskSettings, 1).pool_last_error is None

def test_customer_region_create_edit_clear():
    client = make_client()
    admin, _ = session_headers(client)
    response = client.post('/admin/customers', headers=admin, json={
        'name':'地区测试','phone':'13500000001','id_number':'region123456',
        'account_prefix':'region','province':'浙江省','city':'杭州市西湖区'})
    assert response.status_code == 200
    customer = response.json()
    assert customer['province'] == '浙江省' and customer['city'] == '杭州市西湖区'
    path = f"/admin/customers/{customer['id']}"
    changed = client.put(path, headers=admin, json={'city':'宁波市海曙区'}).json()
    assert changed['province'] == '浙江省' and changed['city'] == '宁波市海曙区'
    cleared = client.put(path, headers=admin, json={'province':'', 'city':''}).json()
    assert cleared['province'] is None and cleared['city'] is None


def test_task_attributes_save_independently_and_persist():
    client = make_client()
    admin, users = session_headers(client)
    before = client.get('/admin/task-config', headers=admin).json()
    path = '/admin/task-config/attributes'
    r = client.patch(path, headers=admin, json={'ip_lines':['  线路 A ', '线路 A']})
    assert r.status_code == 200
    assert r.json()['ip_lines'] == ['线路 A']
    client.patch(path, headers=admin, json={'task_types':['类型甲']})
    saved = client.get('/admin/task-config', headers=admin).json()
    assert saved['ip_lines'] == ['线路 A'] and saved['task_types'] == ['类型甲']
    for key in ('task_hours', 'task_points', 'min_task_hours', 'max_task_hours', 'market_size'):
        assert saved[key] == before[key]
    revision = saved['revision']
    assert client.patch(path, headers=admin, json={'task_types':['类型甲']}).json()['revision'] == revision
    assert client.patch(path, headers=admin, json={'ip_lines':[]}).json()['ip_lines'] == []
    assert client.patch(path, headers=admin, json={'ip_lines':[' ']}).status_code == 422
    assert client.patch(path, headers=users[0], json={'ip_lines':['非法']}).status_code in (401, 403)
    assert client.get('/admin/task-config', headers=admin).json()['task_types'] == ['类型甲']
