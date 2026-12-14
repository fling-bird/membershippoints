import os
import threading
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.api import router
from app.database import Base, get_db
from app.domain import DomainError, claim_task, complete_task, create_login_account, ensure_default_plan
from app.models import TaskSettings, Customer, LoginAccount, PointsLedger, TaskOrder, TaskStatus, PointsPlan, PlanMode, PlanStatus


pytestmark = pytest.mark.skipif(not os.getenv("TEST_MYSQL_URL"), reason="TEST_MYSQL_URL is not configured")


def test_inventory_snapshot_survives_global_config_changes(mysql_db):
    _, Session, account_id = mysql_db
    with Session() as db:
        config = db.get(TaskSettings, 1)
        cached = db.get(PointsPlan, config.plan_id)
        assert cached.task_points == 100
        with Session.begin() as writer:
            plan = writer.get(PointsPlan, config.plan_id)
            plan.task_points = 7
            plan.task_hours = 2
        task = claim_task(db, account_id)
        assert (task.points, task.duration_seconds) == (100, 86400)
        db.commit()


@pytest.fixture()
def mysql_db():
    engine = create_engine(os.environ["TEST_MYSQL_URL"], pool_pre_ping=True, isolation_level="READ COMMITTED")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as db:
        from app.models import ServicePolicy
        db.add(ServicePolicy(id=1,redemption_description='并发测试兑换',redemption_delivery='人工测试交付'))
        customer = Customer(name="并发测试", phone_encrypted="x", phone_hash="p", id_number_encrypted="y", id_number_hash="i")
        db.add(customer); db.flush()
        plan = PointsPlan(name="固定任务",version=1,mode=PlanMode.REGULAR,monthly_ratio_bps=1,tasks_per_cycle=1,task_hours=24,task_points=100,status=PlanStatus.PUBLISHED)
        db.add(plan); db.flush()
        db.add(TaskSettings(id=1, plan_id=plan.id, pool_target=200, pool_batch=200, pool_low=50)); db.flush()
        from app.pool import replenish_pool
        replenish_pool(db, force=True)
        account, _ = create_login_account(db, customer.id, 1_000_000, datetime.utcnow(), "mysql-concurrency", "Password123", plan=plan)
        account.max_active_tasks = 70
        for _ in range(69):
            claim_task(db, account.id)
        db.commit()
        account_id = account.id
    yield engine, Session, account_id
    Base.metadata.drop_all(engine)
    engine.dispose()


def run_concurrently(functions):
    barrier = threading.Barrier(len(functions))
    results = []
    lock = threading.Lock()

    def runner(fn):
        barrier.wait()
        try:
            value = fn()
        except Exception as exc:
            value = exc
        with lock:
            results.append(value)

    threads = [threading.Thread(target=runner, args=(fn,)) for fn in functions]
    for thread in threads: thread.start()
    for thread in threads: thread.join(timeout=15)
    assert all(not thread.is_alive() for thread in threads)
    return results


def test_mysql_supports_expected_features(mysql_db):
    from app.pool import pool_stats
    engine, Session, _ = mysql_db
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT 1")) == 1
        assert connection.scalar(text("SELECT VERSION()"))
        assert connection.scalar(text("SELECT @@transaction_isolation")) == "READ-COMMITTED"
    with Session() as db:
        # MySQL DATETIME(0) can round a just-written timestamp up to the next
        # second. Evaluate after that boundary rather than racing the clock.
        stats = pool_stats(db, datetime.utcnow() + timedelta(seconds=1))
        assert stats['last_hour_claims'] == 69
        assert sum(item['count'] for item in stats['hourly']) == 69
        assert sum(item['count'] for item in stats['daily']) == 69


def test_concurrent_same_market_entry_is_claimed_once(mysql_db):
    _, Session, account_id = mysql_db
    with Session.begin() as db:
        db.get(LoginAccount, account_id).max_active_tasks = 71
    def claimant():
        with Session() as db:
            task = claim_task(db, account_id, market_slot=100, config_revision=1)
            db.commit()
            return task.id
    results = run_concurrently([claimant, claimant])
    assert sum(isinstance(result, int) for result in results) == 1
    failures = [result for result in results if isinstance(result, DomainError)]
    assert len(failures) == 1 and failures[0].code == "ORDER_UNAVAILABLE"


def test_concurrent_claim_only_one_wins_last_of_seventy_slots(mysql_db):
    _, Session, account_id = mysql_db

    def claimant():
        with Session() as db:
            task = claim_task(db, account_id)
            db.commit()
            return task.id

    results = run_concurrently([claimant, claimant])
    assert len([x for x in results if isinstance(x, int)]) == 1
    assert len([x for x in results if isinstance(x, DomainError) and x.code == "ACTIVE_TASK_LIMIT"]) == 1
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(TaskOrder).where(TaskOrder.account_id == account_id, TaskOrder.status == TaskStatus.CLAIMED)) == 70


def test_concurrent_completion_issues_points_once(mysql_db):
    _, Session, account_id = mysql_db
    with Session() as db:
        task = claim_task(db, account_id)
        task.claimed_at = datetime.utcnow() - timedelta(days=2)
        task.due_at = datetime.utcnow() - timedelta(days=1)
        task_id = task.id
        db.commit()

    def complete():
        with Session() as db:
            task = complete_task(db, task_id)
            db.commit()
            return task.issued_points

    results = run_concurrently([complete, complete])
    assert all(isinstance(x, int) for x in results)
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(PointsLedger).where(PointsLedger.task_id == task_id)) == 1
        assert db.get(TaskOrder, task_id).status == TaskStatus.COMPLETED


def test_concurrent_login_from_two_devices_binds_only_one(mysql_db):
    _, Session, account_id = mysql_db
    app = FastAPI()
    app.include_router(router)

    def override_db():
        with Session() as db:
            yield db
    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)

    def login(device_id):
        return lambda: (device_id, client.post("/v1/auth/login", json={"username": "mysql-concurrency", "password": "Password123", "device_id": device_id}))

    results = run_concurrently([login("device-A"), login("device-B")])
    assert sorted(response.status_code for _, response in results) == [200, 409]
    winner = next(device for device, response in results if response.status_code == 200)
    with Session() as db:
        account = db.get(LoginAccount, account_id)
        assert account.device_id == winner
        assert account.session_version == 2


def test_two_accounts_cannot_take_same_pool_order(mysql_db):
    from app.models import MarketOrder
    _, Session, account_id = mysql_db
    with Session.begin() as db:
        first = db.get(LoginAccount, account_id)
        other, _ = create_login_account(db, first.customer_id, 0, datetime.utcnow(), 'pool-second', 'Password123', plan=first.plan)
        other_id = other.id
    def claim_for(uid):
        def run():
            with Session() as db:
                task = claim_task(db, uid, market_slot=100, config_revision=1)
                db.commit()
                return task.id
        return run
    results = run_concurrently([claim_for(account_id), claim_for(other_id)])
    assert sum(isinstance(result, int) for result in results) == 1
    assert sum(isinstance(result, DomainError) and result.code == 'ORDER_UNAVAILABLE' for result in results) == 1, [repr(result) for result in results]
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(TaskOrder).where(TaskOrder.pool_order_id == 100)) == 1
        assert db.get(MarketOrder, 100).claimed_by in (account_id, other_id)


def test_concurrent_refill_current_read_never_overfills(mysql_db):
    from app.models import MarketOrder
    from app.pool import replenish_pool
    _, Session, _ = mysql_db
    reads = threading.Barrier(2)
    def fill():
        with Session() as db:
            # Both producers read inventory before contending for the refill lock.
            db.scalar(select(func.count()).select_from(MarketOrder))
            reads.wait(timeout=10)
            count = replenish_pool(db, force=True)
            db.commit()
            return count
    results = run_concurrently([fill, fill])
    assert sorted(results) == [0, 69]
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(MarketOrder).where(MarketOrder.status == 'AVAILABLE')) == 200


def test_concurrent_device_unbind_invalidates_each_session_version(mysql_db):
    from types import SimpleNamespace
    from app.api.admin.accounts import unbind_device
    _, Session, account_id = mysql_db
    cached = threading.Barrier(2)
    with Session() as db:
        before = db.get(LoginAccount, account_id).session_version
    def unbind():
        with Session() as db:
            # Both handlers start with the same old identity-map value.
            account = db.get(LoginAccount, account_id)
            cached.wait(timeout=10)
            return unbind_device(account_id, SimpleNamespace(id=1), db)
    results = run_concurrently([unbind, unbind])
    assert results == [{'ok':True}, {'ok':True}]
    with Session() as db:
        assert db.get(LoginAccount, account_id).session_version == before + 2


def test_concurrent_redemption_request_and_review_preserve_wallet(mysql_db):
    from app.domain import request_redemption, review_redemption
    from app.models import AdminUser, Role, PointsAccount, Redemption, RedemptionStatus
    _, Session, account_id = mysql_db
    with Session.begin() as db:
        role = Role(code='FINANCE', name='finance', permissions=[])
        db.add(role); db.flush()
        admin = AdminUser(username='finance', password_hash='unused', role_id=role.id)
        db.add(admin); db.flush(); admin_id = admin.id
        wallet = db.get(PointsAccount, account_id)
        wallet.available_points = wallet.issued_points = 100
        request = request_redemption(db, account_id)
        request_id = request.id
    def submit():
        with Session.begin() as db:
            return request_redemption(db, account_id).id
    def reject():
        with Session.begin() as db:
            return review_redemption(db, request_id, admin_id, 'reject').id
    results = run_concurrently([submit, reject])
    assert all(isinstance(value,int) for value in results), results
    with Session() as db:
        wallet = db.get(PointsAccount, account_id)
        pending = list(db.scalars(select(Redemption).where(Redemption.account_id == account_id, Redemption.status.in_([RedemptionStatus.SUBMITTED, RedemptionStatus.APPROVED]))))
        assert len(pending) <= 1
        assert wallet.available_points + wallet.frozen_points == 100
        assert wallet.frozen_points == sum(item.points for item in pending)
        assert db.get(Redemption,request_id).status == RedemptionStatus.REJECTED


def test_mysql_workspace_running_balance_batches_and_reconciliation(mysql_db):
    from app.operations import ledger_query, reconcile_account, scan_alerts
    from app.models import GenerationBatch, MarketOrder
    _, Session, account_id=mysql_db
    with Session.begin() as db:
        task=db.scalar(select(TaskOrder).where(TaskOrder.account_id==account_id).order_by(TaskOrder.id))
        complete_task(db,task.id,task.due_at)
        db.flush()
        source=ledger_query(account_id)
        entry=db.execute(select(source)).mappings().one()
        assert entry['available_after']==100 and entry['frozen_after']==0
        assert reconcile_account(db,account_id)['ok']
        assert db.scalar(select(func.count()).select_from(GenerationBatch))==1
        assert db.scalar(select(MarketOrder.batch_id).limit(1)) is not None
        scan_alerts(db)


def test_parallel_adjustment_request_is_applied_once(mysql_db):
    from app.domain import apply_points_adjustment,idempotent_response
    from app.models import Role,AdminUser,PointsAdjustment,MemberMessage
    _,Session,account_id=mysql_db
    with Session.begin() as db:
        role=Role(code='TEST_ADJUST',name='测试管理员',permissions=['*']);db.add(role);db.flush()
        admin=AdminUser(username='adjust-admin',password_hash='not-used',role_id=role.id);db.add(admin);db.flush();admin_id=admin.id
    body={'account_id':account_id,'delta_points':123,'reason':'并发幂等测试'}
    def perform():
        with Session.begin() as db:
            def produce():
                item=apply_points_adjustment(db,account_id,123,'并发幂等测试',admin_id)
                return {'id':item.id}
            return idempotent_response(db,f'adjustment:{admin_id}','same-adjustment-request',body,produce)
    results=run_concurrently([perform,perform])
    assert all(isinstance(x,dict) for x in results), results
    assert results[0]['id']==results[1]['id']
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(PointsAdjustment))==1
        assert db.scalar(select(func.count()).select_from(MemberMessage).where(MemberMessage.event_key.like('adjustment:%')))==1


def test_login_counter_is_shared_and_atomic_across_connections(mysql_db):
    from concurrent.futures import ThreadPoolExecutor
    from app.ratelimit import _DatabaseCounter
    _, Session, _ = mysql_db
    first, second = _DatabaseCounter(Session), _DatabaseCounter(Session)
    def increment(i):
        return (first if i % 2 else second).incr('concurrent-login', 600)
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(increment, range(20)))
    assert sorted(results) == list(range(1, 21))
    assert _DatabaseCounter(Session).get('concurrent-login') == 20
