from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select, func
from sqlalchemy.orm import sessionmaker

from app.database import get_db
from app.domain import utcnow
from app.models import AdminUser, IdempotencyRecord, LoginAccount, OutboxEvent, LoginRateCounter
from test_api import make_client


def admin_session(client):
    result = client.post('/admin/auth/login', json={'username': 'admin', 'password': 'StrongPassword123'}).json()
    return {'Authorization': f"Bearer {result['access_token']}"}


def test_bootstrap_does_not_recreate_renamed_initial_admin():
    from app import main
    client = make_client()
    gen = client.app.dependency_overrides[get_db](); db = next(gen)
    try:
        db.scalar(select(AdminUser)).username = 'renamed'
        db.commit()
        with patch.object(main, 'engine', db.get_bind()), patch.object(main, 'SessionLocal', sessionmaker(bind=db.get_bind())), patch.object(main, 'validate_production_settings'), patch.object(main, 'settings', SimpleNamespace(auto_create_schema=False, admin_username='admin', admin_password='TestPassword123')):
            main.startup()
        assert list(db.scalars(select(AdminUser.username))) == ['renamed']
    finally:
        gen.close()


def test_open_accounts_replays_same_credentials_without_plaintext_storage():
    client = make_client(); headers = admin_session(client)
    customer = client.post('/admin/customers', headers=headers, json={'name': '幂等', 'phone': '13800000000', 'id_number': 'idem123', 'account_prefix': 'idem'}).json()
    url = f"/admin/customers/{customer['id']}/accounts/batch"
    assert client.post(url, headers=headers, json={'count': 2}).status_code == 422
    headers['Idempotency-Key'] = 'same-open-request'
    first = client.post(url, headers=headers, json={'count': 2})
    second = client.post(url, headers=headers, json={'count': 2})
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert client.post(url, headers=headers, json={'count': 3}).status_code == 409
    gen = client.app.dependency_overrides[get_db](); db = next(gen)
    try:
        assert db.scalar(select(func.count()).select_from(LoginAccount)) == 2
        record = db.scalar(select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == 'same-open-request'))
        assert list(record.response_json) == ['encrypted']
        assert first.json()['items'][0]['initial_password'] not in str(record.response_json)
    finally:
        gen.close()


def test_shared_login_counters_survive_new_counter_instance():
    from app import ratelimit
    counter = ratelimit._counter
    assert counter.incr('persistent-test', 600) == 1
    another = ratelimit._DatabaseCounter(counter.session_factory)
    assert another.get('persistent-test') == 1
    assert another.incr('persistent-test', 600) == 2
    assert counter.get('persistent-test') == 2
    another.delete('persistent-test')
    assert counter.get('persistent-test') == 0


def test_health_and_pool_share_effective_interval_threshold(monkeypatch):
    from app import member_services
    from app import config
    from app.models import SchedulerHeartbeat
    from app.api.admin import pool
    client = make_client(); headers = admin_session(client)
    monkeypatch.setattr(config, 'settings', replace(config.settings, inline_scheduler_enabled=True, inline_scheduler_interval_seconds=120))
    result = client.get('/admin/pool', headers=headers).json()
    assert result['scheduler_stale_seconds'] == 360
    gen = client.app.dependency_overrides[get_db](); db = next(gen)
    try:
        db.add(SchedulerHeartbeat(name='generation', succeeded_at=utcnow()-timedelta(seconds=90), details={}))
        db.commit()
        assert member_services.scheduler_health(db, 60)['generation']['healthy']
    finally:
        gen.close()


def test_inline_archival_is_explicit_and_preserves_unknown_events(db):
    from app.maintenance import archive_internal_events_once
    factory = sessionmaker(bind=db.get_bind())
    for i, kind in enumerate(['task.claimed', 'task.completed', 'external.unknown']):
        db.add(OutboxEvent(event_id=f'event-{i}', event_type=kind, aggregate_id='1', payload={}))
    db.add(OutboxEvent(event_id='old', event_type='task.claimed', aggregate_id='1', payload={}, status='ARCHIVED', processed_at=utcnow()-timedelta(days=31)))
    db.add(LoginRateCounter(key='old-counter', count=1, expires_at=utcnow()-timedelta(seconds=1)))
    db.commit()
    assert archive_internal_events_once(factory) == 2
    db.expire_all()
    rows = {x.event_id: x.status for x in db.scalars(select(OutboxEvent))}
    assert rows == {'event-0': 'ARCHIVED', 'event-1': 'ARCHIVED', 'event-2': 'PENDING'}
    assert db.get(LoginRateCounter, 'old-counter') is None


def test_task_counts_follow_account_search():
    from test_pool import session_headers
    client = make_client(); headers, users = session_headers(client)
    result = client.get('/admin/tasks?q=definitely-no-such-account', headers=headers).json()
    assert result['items'] == []
    assert result['status_counts'] == {}
