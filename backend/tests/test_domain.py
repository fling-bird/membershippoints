from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.domain import (
    DomainError,
    claim_task,
    complete_task,
    create_login_account,
    cycle_bounds,
    ensure_cycle_and_tasks,
    ensure_current_cycle,
    generate_next_task,
    idempotent_response,
    request_redemption,
    review_redemption,
    stats_overview,
    stats_trend,
)
from app.maintenance import complete_due_tasks_once
from app.models import (
    AdminUser,
    Customer,
    LedgerType,
    PlanMode,
    PlanStatus,
    PointsPlan,
    RedemptionStatus,
    Role,
    TaskOrder,
    TaskSettings,
    MarketOrder,
    TaskStatus,
)
from app.security import hash_password


def make_plan(db, mode=PlanMode.DECAY, monthly_ratio_bps=1000, duration_months=18, tasks_per_cycle=10, task_hours=24, status=PlanStatus.PUBLISHED, name="测试方案"):
    version = (db.scalar(select(func.max(PointsPlan.version))) or 0) + 1
    plan = PointsPlan(
        name=name,
        version=version,
        mode=mode,
        monthly_ratio_bps=monthly_ratio_bps,
        duration_months=duration_months if mode == PlanMode.DECAY else None,
        tasks_per_cycle=tasks_per_cycle,
        task_hours=task_hours,
        task_points=100,
        status=status,
        published_at=datetime(2026, 1, 1) if status != PlanStatus.DRAFT else None,
    )
    db.add(plan)
    db.flush()
    return plan


def make_account(db, start_at=datetime(2026, 1, 30, 16, 0, 0), total_points=10_000, plan=None, mode=PlanMode.DECAY, username="test001"):
    suffix = username
    customer = Customer(
        name="测试客户", phone_encrypted="x" + suffix, phone_hash="p" + suffix,
        id_number_encrypted="y" + suffix, id_number_hash="i" + suffix,
    )
    db.add(customer)
    db.flush()
    plan = plan or make_plan(db, mode=mode)
    if not db.get(TaskSettings, 1):
        db.add(TaskSettings(id=1, plan_id=plan.id, pool_target=200, pool_batch=200, pool_low=50))
        db.flush()
    account, password = create_login_account(db, customer.id, total_points, start_at, username, "Password123", plan=plan)
    db.commit()
    from app.pool import replenish_pool
    replenish_pool(db, force=True)
    db.commit()
    return account, password


def complete_cycle(db, account, cycle_index):
    cycle = ensure_cycle_and_tasks(db, account, cycle_index)
    db.flush()
    tasks = []
    for _ in range(10):
        task = generate_next_task(db, account, cycle)
        task.status = TaskStatus.CLAIMED
        task.claimed_at = cycle.starts_at
        task.due_at = cycle.starts_at
        db.flush()
        tasks.append(task)
    for task in tasks:
        complete_task(db, task.id, cycle.ends_at + timedelta(seconds=1))
    db.commit()
    return cycle, tasks





def test_dynamic_cycle_targets_follow_anniversary_month(db):
    account, _ = make_account(db)
    first = ensure_cycle_and_tasks(db, account, 1)
    second = ensure_cycle_and_tasks(db, account, 2)
    third = ensure_cycle_and_tasks(db, account, 3)
    assert first.target_seconds == 28 * 86400
    assert second.target_seconds == 31 * 86400
    assert third.target_seconds == 30 * 86400
    assert cycle_bounds(account.start_at, 2) == (first.ends_at, second.ends_at)




def test_regular_mode_can_exceed_total_points(db):
    plan = make_plan(db, mode=PlanMode.REGULAR, duration_months=None)
    account, _ = make_account(db, total_points=10_000, plan=plan, mode=PlanMode.REGULAR)
    for index in range(1, 16):
        complete_cycle(db, account, index)
    assert account.points_account.issued_points == 15_000
    assert account.points_account.issued_points > account.points_account.total_points





def test_generation_pause_does_not_change_existing_inventory(db):
    account, _ = make_account(db)
    account.plan.status = PlanStatus.PAUSED
    db.commit()
    active = claim_task(db, account.id, now=account.start_at)
    completed = complete_task(db, active.id, active.due_at)
    db.commit()
    assert completed.issued_points == 100


def test_full_balance_redemption_freeze_reject_and_complete(db):
    plan = make_plan(db, mode=PlanMode.REGULAR, duration_months=None)
    account, _ = make_account(db, total_points=10_000, plan=plan, mode=PlanMode.REGULAR)
    complete_cycle(db, account, 1)
    role = Role(code="FINANCE", name="财务", permissions=["redemption:write"])
    db.add(role); db.flush()
    admin = AdminUser(username="finance", password_hash=hash_password("x"), role_id=role.id)
    db.add(admin); db.flush()
    first = request_redemption(db, account.id)
    assert first.points == 1000
    assert account.points_account.available_points == 0
    assert account.points_account.frozen_points == 1000
    same = request_redemption(db, account.id)
    assert same.id == first.id
    review_redemption(db, first.id, admin.id, "approve")
    review_redemption(db, first.id, admin.id, "reject", "批准后发现信息不完整")
    assert account.points_account.available_points == 1000
    assert account.points_account.frozen_points == 0
    second = request_redemption(db, account.id)
    review_redemption(db, second.id, admin.id, "approve")
    review_redemption(db, second.id, admin.id, "complete", reference_no="GIFT-001")
    assert second.status == RedemptionStatus.COMPLETED
    assert account.points_account.frozen_points == 0
    assert account.points_account.redeemed_points == 1000

    complete_cycle(db, account, 2)
    third = request_redemption(db, account.id)
    review_redemption(db, third.id, admin.id, "approve")
    try:
        review_redemption(db, third.id, admin.id, "complete", reference_no=" GIFT-001 ")
        assert False, "duplicate reference number must fail"
    except DomainError as exc:
        assert exc.code == "REFERENCE_NO_EXISTS"
    review_redemption(db, third.id, admin.id, "reject", "单号重复，退回")
    assert third.status == RedemptionStatus.REJECTED
    assert account.points_account.frozen_points == 0


def test_idempotency_replays_original_response_and_rejects_changed_payload(db):
    calls = []
    first = idempotent_response(db, "claim:1", "same-request-key", {"task_id": 1}, lambda: calls.append(1) or {"ok": True})
    db.commit()
    second = idempotent_response(db, "claim:1", "same-request-key", {"task_id": 1}, lambda: calls.append(2) or {"ok": False})
    assert first == second == {"ok": True}
    assert calls == [1]
    try:
        idempotent_response(db, "claim:1", "same-request-key", {"task_id": 2}, lambda: {})
        assert False, "changed request must conflict"
    except Exception as exc:
        assert getattr(exc, "code", None) == "IDEMPOTENCY_CONFLICT"


def test_wallet_conservation_invariant(db):
    plan = make_plan(db, mode=PlanMode.REGULAR, duration_months=None)
    account, _ = make_account(db, total_points=10_000, plan=plan, mode=PlanMode.REGULAR)
    complete_cycle(db, account, 1)
    wallet = account.points_account
    assert wallet.issued_points == wallet.available_points + wallet.frozen_points + wallet.redeemed_points


def test_due_task_failure_does_not_block_later_tasks(db, monkeypatch):
    plan = make_plan(db, mode=PlanMode.REGULAR, duration_months=None)
    account, _ = make_account(db, total_points=10_000, plan=plan, mode=PlanMode.REGULAR)
    cycle = ensure_cycle_and_tasks(db, account, 1)
    tasks = []
    for _ in range(2):
        task = generate_next_task(db, account, cycle)
        tasks.append(task)
    due_at = cycle.starts_at + timedelta(hours=1)
    for task in tasks:
        task.status = TaskStatus.CLAIMED
        task.claimed_at = cycle.starts_at
        task.due_at = due_at
    db.commit()

    from app import maintenance
    real_complete = maintenance.complete_task

    def fail_first(session, task_id, now=None):
        if task_id == tasks[0].id:
            raise RuntimeError("poison task")
        return real_complete(session, task_id, now)

    monkeypatch.setattr(maintenance, "complete_task", fail_first)
    Session = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    result = complete_due_tasks_once(now=due_at + timedelta(seconds=1), session_factory=Session)

    db.expire_all()
    assert result == {"selected": 2, "completed": 1, "failed": 1}
    assert db.get(TaskOrder, tasks[0].id).status == TaskStatus.CLAIMED
    assert db.get(TaskOrder, tasks[0].id).completion_attempts == 1
    assert db.get(TaskOrder, tasks[0].id).next_completion_retry_at is not None
    assert db.get(TaskOrder, tasks[1].id).status == TaskStatus.COMPLETED




def test_seventy_parallel_tasks_and_no_monthly_or_total_cap(db):
    import pytest
    account, _ = make_account(db, total_points=1)
    now = account.start_at + timedelta(hours=1)
    tasks = [claim_task(db, account.id, now=now) for _ in range(70)]
    db.commit()
    with pytest.raises(DomainError, match="同时接单上限"):
        claim_task(db, account.id, now=now)
    db.rollback()
    for task in tasks:
        complete_task(db, task.id, now + timedelta(days=1))
    db.commit()
    assert account.points_account.issued_points == 7000
    for day in [2, 35, 800]:
        later = now + timedelta(days=day)
        task = claim_task(db, account.id, now=later)
        assert task.duration_seconds == 86400
        assert task.points == 100
        complete_task(db, task.id, later + timedelta(days=1))
        db.commit()
    assert account.points_account.issued_points == 7300


def test_claim_refreshes_cached_account_limit(db):
    import pytest
    from sqlalchemy import update
    from app.models import LoginAccount

    account, _ = make_account(db)
    db.execute(update(LoginAccount).where(LoginAccount.id == account.id).values(
        max_active_tasks=1,
    ).execution_options(synchronize_session=False))
    db.commit()
    assert account.max_active_tasks == 70
    claim_task(db, account.id, now=account.start_at)
    db.commit()
    with pytest.raises(DomainError, match="同时接单上限"):
        claim_task(db, account.id, now=account.start_at)


def test_due_tasks_release_slots_without_waiting_for_settlement(db):
    import pytest
    account, _ = make_account(db)
    account.max_active_tasks = 2
    db.commit()
    now = account.start_at
    first = claim_task(db, account.id, now=now)
    second = claim_task(db, account.id, now=now)
    db.commit()
    with pytest.raises(DomainError):
        claim_task(db, account.id, now=now + timedelta(seconds=86399))
    db.rollback()
    third = claim_task(db, account.id, now=now + timedelta(days=1))
    db.commit()
    assert third.status == TaskStatus.CLAIMED
    for _ in range(100):
        complete_task(db, first.id, now + timedelta(days=1))
        db.commit()
    assert account.points_account.issued_points == 100


def test_task_progress_uses_server_time(db):
    from app.api import task_dict
    account, _ = make_account(db)
    task = claim_task(db, account.id, now=account.start_at)
    assert task_dict(task, account.start_at + timedelta(hours=12))["progress_percent"] == 50
    assert task_dict(task, account.start_at + timedelta(days=2))["progress_percent"] == 100


def test_global_config_only_affects_newly_generated_orders(db):
    account, _ = make_account(db)
    first = claim_task(db, account.id, now=account.start_at)
    db.commit()
    plan = make_plan(db, task_hours=3)
    plan.task_points = 50
    db.commit()
    db.get(TaskSettings, 1).plan_id = plan.id
    db.commit()
    second = claim_task(db, account.id, now=account.start_at)
    assert (first.duration_seconds, first.points) == (86400, 100)
    assert (second.duration_seconds, second.points) == (86400, 100)
    from app.pool import replenish_pool
    db.get(TaskSettings, 1).pool_target = 400
    db.commit()
    replenish_pool(db, force=True)
    db.commit()
    new_id = db.scalar(select(func.max(MarketOrder.id)))
    third = claim_task(db, account.id, now=account.start_at, market_slot=new_id)
    assert (third.duration_seconds, third.points) == (10800, 50)
