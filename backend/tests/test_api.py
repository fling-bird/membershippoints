from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import admin_router, router
from app.database import Base, get_db
from app.domain import DomainError, ensure_default_plan
from app.models import TaskSettings, AdminUser, Role, PointsPlan, PlanMode, PlanStatus
from app.security import hash_password

DECAY_PLAN = {
    "mode": "DECAY", "duration_months": 18, "cycle_hours": 240,
    "stages": [
        {"start_cycle": 1, "end_cycle": 6, "hours": 24},
        {"start_cycle": 7, "end_cycle": 12, "hours": 12},
        {"start_cycle": 13, "end_cycle": 18, "hours": 6},
    ],
}


def make_client(pool_seed=True):
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as db:
        from app.models import ServicePolicy
        db.add(ServicePolicy(id=1,redemption_description='测试兑换内容',redemption_delivery='测试人工交付'))
        role = Role(code="SUPER_ADMIN", name="超级管理员", permissions=["*"])
        db.add(role); db.flush()
        db.add(AdminUser(username="admin", password_hash=hash_password("StrongPassword123"), role_id=role.id))
        db.add(PointsPlan(name="固定任务", version=1, mode=PlanMode.REGULAR, monthly_ratio_bps=1, tasks_per_cycle=1, task_hours=24, task_points=100, status=PlanStatus.PUBLISHED))
        db.flush()
        db.add(TaskSettings(id=1, plan_id=1, pool_target=200, pool_batch=200, pool_low=50))
        db.commit()
        if pool_seed:
            from app.pool import replenish_pool
            replenish_pool(db, force=True)
            db.commit()

    app = FastAPI()
    app.include_router(router); app.include_router(admin_router)

    @app.exception_handler(DomainError)
    async def handler(_: Request, exc: DomainError):
        return JSONResponse(status_code=exc.status_code, content={"detail": {"code": exc.code, "message": exc.message}})

    def override_db():
        with Session() as db:
            yield db
    app.dependency_overrides[get_db] = override_db
    return TestClient(app)


def test_admin_opening_to_client_claim_flow():
    client = make_client()
    login = client.post("/admin/auth/login", json={"username": "admin", "password": "StrongPassword123"})
    assert login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    customer = client.post("/admin/customers", headers=admin_headers, json={
        "name": "张三", "phone": "13800138000", "id_number": "110101199001011234", "notes": "集成测试", "account_prefix": "zs"
    })
    assert customer.status_code == 200
    assert customer.json()["phone"] == "138****8000"
    opened = client.post(f"/admin/customers/{customer.json()['id']}/accounts/batch", headers={**admin_headers, "Idempotency-Key": __import__("uuid").uuid4().hex}, json={"count": 1, "total_points": 70000})
    assert opened.status_code == 200
    credentials = opened.json()["items"][0]

    session = client.post("/v1/auth/login", json={"username": credentials["username"], "password": credentials["initial_password"], "device_id": "device-A"})
    assert session.status_code == 200
    user_headers = {"Authorization": f"Bearer {session.json()['access_token']}"}
    overview = client.get("/v1/account/overview", headers=user_headers)
    assert overview.status_code == 200
    assert overview.json()["total_points"] == 70000
    assert overview.json()["issued_points"] == 0
    assert overview.json()["task_config"]["configured"] is True
    available = client.get("/v1/check-ins", headers=user_headers).json()
    assert available["next_task"]
    claim_headers = user_headers | {"Idempotency-Key": "claim-integration-001"}
    first = client.post("/v1/check-ins/claim", headers=claim_headers)
    replay = client.post("/v1/check-ins/claim", headers=claim_headers)
    assert first.status_code == replay.status_code == 200
    assert first.json() == replay.json()
    assert client.get("/v1/check-ins/active", headers=user_headers).json()["items"][0]["id"] == first.json()["id"]

    other_device = client.post("/v1/auth/login", json={"username": credentials["username"], "password": credentials["initial_password"], "device_id": "device-B"})
    assert other_device.status_code == 409
    assert other_device.json()["detail"]["code"] == "DEVICE_MISMATCH"


def test_device_binding_allows_same_device_and_switches_only_after_unbind():
    client = make_client()
    headers = admin_headers(client)
    customer = client.post("/admin/customers", headers=headers, json={
        "name": "设备会员", "phone": "13300133000", "id_number": "110101199007071234", "account_prefix": "sb",
    }).json()
    credentials = client.post(f"/admin/customers/{customer['id']}/accounts/batch", headers={**headers, "Idempotency-Key": __import__("uuid").uuid4().hex}, json={"count": 1, "total_points": 1000}).json()["items"][0]
    login = lambda device: client.post("/v1/auth/login", json={"username": credentials["username"], "password": credentials["initial_password"], "device_id": device})

    first = login("device-A")
    assert first.status_code == 200
    old_token = {"Authorization": f"Bearer {first.json()['access_token']}"}
    assert login("device-A").status_code == 200
    assert client.get("/v1/account/overview", headers=old_token).status_code == 401
    assert login("device-B").status_code == 409
    assert client.post("/v1/auth/login", json={"username": credentials["username"], "password": credentials["initial_password"]}).status_code == 400

    assert client.post(f"/admin/accounts/{credentials['account_id']}/unbind-device", headers=headers).status_code == 200
    assert login("device-B").status_code == 200
    assert login("device-A").status_code == 409


def test_login_locks_account_after_repeated_failures():
    client = make_client()
    for _ in range(5):
        wrong = client.post("/admin/auth/login", json={"username": "admin", "password": "wrong-password"})
        assert wrong.status_code == 401
    locked = client.post("/admin/auth/login", json={"username": "admin", "password": "StrongPassword123"})
    assert locked.status_code == 429
    assert locked.json()["detail"]["code"] == "ACCOUNT_LOCKED"


def test_successful_login_resets_failure_count():
    client = make_client()
    for _ in range(4):
        client.post("/admin/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert client.post("/admin/auth/login", json={"username": "admin", "password": "StrongPassword123"}).status_code == 200
    for _ in range(4):
        client.post("/admin/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert client.post("/admin/auth/login", json={"username": "admin", "password": "StrongPassword123"}).status_code == 200




def test_sensitive_data_requires_permission():
    client = make_client()
    login = client.post("/admin/auth/login", json={"username": "admin", "password": "StrongPassword123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    customer = client.post("/admin/customers", headers=headers, json={"name": "李四", "phone": "13900139000", "id_number": "110101199002021234", "account_prefix": "ls"}).json()
    revealed = client.get(f"/admin/customers/{customer['id']}/sensitive", headers=headers)
    assert revealed.status_code == 200
    assert revealed.json()["phone"] == "13900139000"


def admin_headers(client, username="admin", password="StrongPassword123"):
    login = client.post("/admin/auth/login", json={"username": username, "password": password})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_prefix_check_and_sequential_usernames():
    client = make_client()
    headers = admin_headers(client)
    assert client.get("/admin/customers/prefix-check?prefix=Zs", headers=headers).json()["available"] is False
    assert client.get("/admin/customers/prefix-check?prefix=zs", headers=headers).json()["available"] is True
    customer = client.post("/admin/customers", headers=headers, json={
        "name": "张三", "phone": "13800138001", "id_number": "110101199001011111", "account_prefix": "zs", "tags": ["VIP", "VIP", " 华东 "],
    })
    assert customer.status_code == 200
    assert customer.json()["tags"] == ["VIP", "华东"]
    assert client.get("/admin/customers?tag=华东", headers=headers).json()["total"] == 1
    assert client.get("/admin/customers?tag=VI", headers=headers).json()["total"] == 0
    taken = client.get("/admin/customers/prefix-check?prefix=zs", headers=headers).json()
    assert taken["available"] is False and "张三" in taken["reason"]
    duplicate = client.post("/admin/customers", headers=headers, json={
        "name": "张珊", "phone": "13800138002", "id_number": "110101199001012222", "account_prefix": "zs",
    })
    assert duplicate.status_code == 409

    customer_id = customer.json()["id"]
    first = client.post(f"/admin/customers/{customer_id}/accounts/batch", headers={**headers, "Idempotency-Key": __import__("uuid").uuid4().hex}, json={"count": 2, "total_points": 1000})
    second = client.post(f"/admin/customers/{customer_id}/accounts/batch", headers={**headers, "Idempotency-Key": __import__("uuid").uuid4().hex}, json={"count": 3, "total_points": 1000})
    assert [x["username"] for x in first.json()["items"]] == ["zs_01", "zs_02"]
    assert [x["username"] for x in second.json()["items"]] == ["zs_03", "zs_04", "zs_05"]

    locked = client.put(f"/admin/customers/{customer_id}", headers=headers, json={"account_prefix": "zsan"})
    assert locked.status_code == 409
    renamed = client.put(f"/admin/customers/{customer_id}", headers=headers, json={"notes": "老客户", "tags": ["VIP"]})
    assert renamed.status_code == 200 and renamed.json()["notes"] == "老客户"

    detail = client.get(f"/admin/customers/{customer_id}", headers=headers).json()
    assert detail["account_count"] == 5
    assert detail["total_points"] == 5000
    assert [x["username"] for x in detail["accounts"]][:2] == ["zs_01", "zs_02"]
    listed = client.get("/admin/customers?q=zs&page_size=1", headers=headers).json()
    assert listed["total"] == 1 and listed["items"][0]["account_seq"] == 5


def test_account_pagination_and_batch_actions():
    client = make_client()
    headers = admin_headers(client)
    customer = client.post("/admin/customers", headers=headers, json={
        "name": "批量会员", "phone": "13500135000", "id_number": "110101199005051234", "account_prefix": "pl",
    }).json()
    client.post(f"/admin/customers/{customer['id']}/accounts/batch", headers={**headers, "Idempotency-Key": __import__("uuid").uuid4().hex}, json={"count": 5, "total_points": 2000})
    page = client.get("/admin/accounts?page=2&page_size=2", headers=headers).json()
    assert page["total"] == 5
    assert [x["username"] for x in page["items"]] == ["pl_03", "pl_04"]
    assert page["summary"]["total_points"] == 10000
    ids = [x["id"] for x in client.get("/admin/accounts", headers=headers).json()["items"]][:2]
    disabled = client.post("/admin/accounts/batch", headers=headers, json={"ids": ids, "action": "disable"})
    assert disabled.json()["updated"] == 2
    assert client.get("/admin/accounts?status=DISABLED", headers=headers).json()["total"] == 2
    reset = client.post("/admin/accounts/batch", headers=headers, json={"ids": ids, "action": "reset_password"}).json()
    assert len(reset["credentials"]) == 2


def test_points_adjustment_applies_immediately_with_audit():
    client = make_client()
    headers = admin_headers(client)
    customer = client.post("/admin/customers", headers=headers, json={
        "name": "调整会员", "phone": "13400134000", "id_number": "110101199006061234", "account_prefix": "tz",
    }).json()
    account = client.post(f"/admin/customers/{customer['id']}/accounts/batch", headers={**headers, "Idempotency-Key": __import__("uuid").uuid4().hex}, json={"count": 1, "total_points": 5000}).json()["items"][0]

    over = client.post("/admin/adjustments", headers=headers | {"Idempotency-Key": __import__("uuid").uuid4().hex}, json={"account_id": account["account_id"], "delta_points": -10, "reason": "测试扣减"})
    assert over.status_code == 409

    item = client.post("/admin/adjustments", headers=headers | {"Idempotency-Key": __import__("uuid").uuid4().hex}, json={"account_id": account["account_id"], "delta_points": 300, "reason": "活动补发"})
    assert item.status_code == 200
    assert item.json()["available_points"] == 300
    ledger = client.get(f"/admin/ledger?account_id={account['account_id']}&entry_type=ADJUSTMENT", headers=headers).json()
    assert ledger["total"] == 1 and ledger["items"][0]["points"] == 300
    logs = client.get("/admin/audit-logs?action=POINTS_ADJUSTED", headers=headers).json()["items"]
    assert len(logs) == 1
    assert logs[0]["details"]["available_before"] == 0 and logs[0]["details"]["available_after"] == 300
    assert logs[0]["actor_name"] == "admin"


def test_export_is_audited():
    client = make_client()
    headers = admin_headers(client)
    assert client.post("/admin/exports", json={"name": "积分流水_2026-11-05", "rows": 12}).status_code in (401, 403)
    assert client.post("/admin/exports", headers=headers, json={"name": "积分流水_2026-11-05", "rows": 12}).status_code == 200
    logs = client.get("/admin/audit-logs?action=DATA_EXPORTED", headers=headers).json()["items"]
    assert len(logs) == 1
    assert logs[0]["details"] == {"name": "积分流水_2026-11-05", "rows": 12} and logs[0]["actor_name"] == "admin"


def test_fixed_plan_and_configurable_account_limit():
    client = make_client()
    login = client.post("/admin/auth/login", json={"username":"admin", "password":"StrongPassword123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    config = client.put("/admin/task-config", headers=headers, json={"task_hours":2,"task_points":7})
    assert config.status_code == 200
    customer = client.post("/admin/customers", headers=headers, json={"name":"测试", "phone":"13800138000","id_number":"test123456", "account_prefix":"fixed"}).json()
    opened = client.post(f"/admin/customers/{customer['id']}/accounts/batch", headers={**headers, "Idempotency-Key": __import__("uuid").uuid4().hex},json={"count":1,"max_active_tasks":2})
    assert opened.status_code == 200
    credential = opened.json()["items"][0]
    session = client.post("/v1/auth/login",json={"username":credential["username"],"password":credential["initial_password"],"device_id":"fixed-device"}).json()
    user = {"Authorization": f"Bearer {session['access_token']}"}
    for index in range(3):
        result = client.post("/v1/check-ins/claim",headers=user | {"Idempotency-Key": f"fixed-claim-{index}"})
        assert result.status_code == (200 if index < 2 else 409)
    view = client.get("/v1/account/overview",headers=user).json()
    assert view["active_count"] == 2 and len(view["active_tasks"]) == 2
    assert view["available_slots"] == 0
    updated = client.patch(f"/admin/accounts/{credential['account_id']}/task-limit",headers=headers,json={"max_active_tasks":3})
    assert updated.status_code == 200
    assert client.post("/v1/check-ins/claim",headers=user | {"Idempotency-Key":"fixed-claim-3"}).status_code == 200


def test_task_config_permissions_and_initial_setup():
    client = make_client()
    gen = client.app.dependency_overrides[get_db]()
    db = next(gen)
    try:
        db.get(TaskSettings, 1).plan_id = None
        role = Role(code="OPERATOR", name="运营", permissions=["account:write"])
        db.add(role); db.flush()
        db.add(AdminUser(username="operator", password_hash=hash_password("StrongPassword123"), role_id=role.id))
        db.commit()
    finally:
        gen.close()
    def login(name):
        token = client.post("/admin/auth/login", json={"username": name, "password": "StrongPassword123"}).json()["access_token"]
        return {"Authorization": f"Bearer {token}"}
    operator = login("operator")
    assert client.get("/admin/task-config", headers=operator).json()["configured"] is False
    assert client.put("/admin/task-config", headers=operator, json={"task_hours": 2, "task_points": 7}).status_code == 403
    admin = login("admin")
    assert client.put("/admin/task-config", headers=admin, json={"task_hours": 0, "task_points": 7}).status_code == 422
    customer = client.post("/admin/customers", headers=admin, json={"name": "初始化", "phone": "13700000000", "id_number": "initial123", "account_prefix": "initial"}).json()
    url = f"/admin/customers/{customer['id']}/accounts/batch"
    assert client.post(url, headers={**operator, "Idempotency-Key": __import__("uuid").uuid4().hex}, json={"count": 1}).status_code == 409
    assert client.put("/admin/task-config", headers=admin, json={"task_hours": 2, "task_points": 7}).status_code == 200
    assert client.post(url, headers={**operator, "Idempotency-Key": __import__("uuid").uuid4().hex}, json={"count": 1}).status_code == 200
