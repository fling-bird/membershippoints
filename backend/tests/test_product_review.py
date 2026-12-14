import ast
from datetime import datetime, timedelta
from pathlib import Path
import pytest
from sqlalchemy import create_engine, text
from app.api import router, admin_router
from app.database import Base, get_db
from app.models import AccountStatus, LoginAccount, TaskSettings
from app.schema import verify_schema
from app.manage import reset_admin_password
from test_api import make_client
from test_pool import session_headers


def test_api_boundaries_and_route_names_are_unique():
    paths = []
    for route in router.routes:
        assert route.path.startswith('/v1/')
        assert route.endpoint.__module__.startswith('app.api.client.')
        paths.extend((method, route.path) for method in route.methods)
    for route in admin_router.routes:
        assert route.path.startswith('/admin/')
        assert route.endpoint.__module__.startswith('app.api.admin.')
        paths.extend((method, route.path) for method in route.methods)
    assert len(paths) == len(set(paths))
    assert ('POST','/admin/auth/refresh') in paths
    for path in (Path(__file__).parents[1]/'app/api/client').glob('*.py'):
        assert not any(isinstance(node,ast.ImportFrom) and (node.module or '').startswith('app.api.admin') for node in ast.walk(ast.parse(path.read_text())))


def test_refresh_scopes_and_disabled_account():
    client = make_client()
    admin_session = client.post('/admin/auth/login',json={'username':'admin','password':'StrongPassword123'}).json()
    admin = {'Authorization': f"Bearer {admin_session['access_token']}"}
    customer = client.post('/admin/customers',headers=admin,json={'name':'刷新测试','phone':'13800000000','id_number':'refresh123','account_prefix':'refresh'}).json()
    account = client.post(f"/admin/customers/{customer['id']}/accounts/batch",headers={**admin, "Idempotency-Key": __import__("uuid").uuid4().hex},json={'count':1}).json()['items'][0]
    session = client.post('/v1/auth/login',json={'username':account['username'],'password':account['initial_password'],'device_id':'refresh-device'}).json()
    assert client.post('/admin/auth/refresh',json={'refresh_token':admin_session['refresh_token']}).status_code == 200
    assert client.post('/v1/auth/refresh',json={'refresh_token':admin_session['refresh_token']}).status_code == 403
    assert client.post('/admin/auth/refresh',json={'refresh_token':session['refresh_token']}).status_code == 403
    assert client.post('/v1/auth/refresh',json={'refresh_token':session['refresh_token']}).status_code == 200
    gen=client.app.dependency_overrides[get_db]();db=next(gen)
    try:
        db.get(LoginAccount,account['account_id']).status=AccountStatus.DISABLED
        db.commit()
    finally:gen.close()
    assert client.post('/v1/auth/refresh',json={'refresh_token':session['refresh_token']}).status_code == 401


def test_schema_error_explains_migration_before_orm_failure():
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    verify_schema(engine)
    with engine.begin() as connection:
        connection.execute(text('ALTER TABLE task_settings DROP COLUMN market_size'))
    with pytest.raises(RuntimeError,match='python -m alembic upgrade head'):
        verify_schema(engine)
    engine.dispose()


def test_admin_password_recovery_invalidates_old_session():
    client=make_client()
    session=client.post('/admin/auth/login',json={'username':'admin','password':'StrongPassword123'}).json()
    gen=client.app.dependency_overrides[get_db]();db=next(gen)
    try:
        reset_admin_password(db,'admin','RecoveredPassword123')
        db.commit()
    finally:gen.close()
    assert client.get('/admin/me',headers={'Authorization':f"Bearer {session['access_token']}"}).status_code==401
    assert client.post('/admin/auth/login',json={'username':'admin','password':'RecoveredPassword123'}).status_code==200


def test_pool_readiness_distinguishes_setup_stopped_and_paused(monkeypatch):
    from app.api.admin import pool
    client=make_client()
    admin,_=session_headers(client)
    assert client.get('/admin/pool',headers=admin).json()['scheduler_state']=='READY'
    monkeypatch.setattr(pool,'utcnow',lambda:datetime.utcnow()+timedelta(seconds=61))
    assert client.get('/admin/pool',headers=admin).json()['scheduler_state']=='STALE'
    client.put('/admin/pool/config',headers=admin,json={'pool_target':200,'pool_low':50,'pool_batch':100,'pool_auto':False})
    assert client.get('/admin/pool',headers=admin).json()['scheduler_state']=='PAUSED'
    gen=client.app.dependency_overrides[get_db]();db=next(gen)
    try:
        db.get(TaskSettings,1).plan_id=None;db.commit()
    finally:gen.close()
    assert client.get('/admin/pool',headers=admin).json()['scheduler_state']=='NEEDS_CONFIG'


def test_operator_cannot_directly_adjust_points():
    from app.models import AdminUser, Role
    from app.permissions import ROLE_DEFINITIONS
    from app.security import hash_password
    client = make_client()
    gen = client.app.dependency_overrides[get_db](); db = next(gen)
    try:
        role = Role(code='OPERATOR', name='运营', permissions=ROLE_DEFINITIONS['OPERATOR']['permissions'])
        db.add(role); db.flush()
        db.add(AdminUser(username='operator', password_hash=hash_password('OperatorPassword123'), role_id=role.id))
        db.commit()
    finally:
        gen.close()
    session = client.post('/admin/auth/login', json={'username':'operator','password':'OperatorPassword123'}).json()
    response = client.post('/admin/adjustments', headers={'Authorization':f"Bearer {session['access_token']}"}, json={'account_id':1,'delta_points':100,'reason':'权限验证'})
    assert response.status_code == 403


def test_negative_client_limits_rejected():
    client = make_client()
    _, users = session_headers(client)
    headers = users[0]
    for route in ['/v1/check-ins/history', '/v1/points/ledger']:
        assert client.get(route+'?limit=-1', headers=headers).status_code == 422
        assert client.get(route+'?limit=0', headers=headers).status_code == 422


def test_inline_replenishment_failure_does_not_skip_settlement(monkeypatch):
    import asyncio
    from app import main
    calls = []
    def broken_refill():
        calls.append('refill')
        raise RuntimeError('database unavailable for refill')
    def settle(): calls.append('settle')
    def cycles(): calls.append('cycles')
    async def stop_after_tick(_): raise asyncio.CancelledError()
    monkeypatch.setattr(main, 'replenish_pool_once', broken_refill)
    monkeypatch.setattr(main, 'complete_due_tasks_once', settle)
    monkeypatch.setattr(main, 'maintain_cycles_once', cycles)
    monkeypatch.setattr(main, 'monitor_operations_once', lambda: calls.append('monitor'))
    monkeypatch.setattr(main, 'reconcile_accounts_once', lambda: calls.append('reconcile'))
    monkeypatch.setattr(main, 'archive_internal_events_once', lambda: calls.append('archive'))
    monkeypatch.setattr(main.asyncio, 'sleep', stop_after_tick)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main._inline_maintenance_loop())
    assert set(calls) == {'refill', 'settle', 'cycles', 'monitor', 'reconcile', 'archive'}


def test_slow_audit_does_not_block_replenishment(monkeypatch):
    import asyncio
    from app import main
    async def scenario():
        slow_started = asyncio.Event()
        repeated = asyncio.Event()
        calls = 0
        async def fake_thread(job):
            nonlocal calls
            if job is main.reconcile_accounts_once:
                slow_started.set()
                await asyncio.Event().wait()
            elif job is main.replenish_pool_once:
                calls += 1
                if calls >= 2 and slow_started.is_set():
                    repeated.set()
        original_sleep = asyncio.sleep
        async def fast_sleep(_):
            await original_sleep(0)
        monkeypatch.setattr(main.asyncio, 'to_thread', fake_thread)
        monkeypatch.setattr(main.asyncio, 'sleep', fast_sleep)
        task = asyncio.create_task(main._inline_maintenance_loop())
        try:
            await asyncio.wait_for(repeated.wait(), timeout=1)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
    asyncio.run(scenario())


def test_pool_uses_configured_threshold_and_preserves_errors(monkeypatch):
    from app.api.admin import pool
    from app.operations import platform_settings
    client = make_client()
    admin, _ = session_headers(client)
    gen = client.app.dependency_overrides[get_db](); db = next(gen)
    try:
        platform_settings(db).scheduler_stale_seconds = 180
        db.commit()
        monkeypatch.setattr(pool, 'utcnow', lambda: datetime.utcnow() + timedelta(seconds=90))
        result = client.get('/admin/pool', headers=admin).json()
        assert result['scheduler_state'] == 'READY'
        assert result['scheduler_stale_seconds'] == 180
        assert result['scheduler_mode'] in ('inline', 'celery')
        db.get(TaskSettings, 1).pool_last_error = 'database error'
        db.commit()
        monkeypatch.setattr(pool, 'utcnow', lambda: datetime.utcnow() + timedelta(seconds=181))
        assert client.get('/admin/pool', headers=admin).json()['scheduler_state'] == 'ERROR'
    finally:
        gen.close()
