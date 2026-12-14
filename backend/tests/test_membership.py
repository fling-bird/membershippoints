import uuid
from datetime import timedelta
from types import SimpleNamespace

from app.database import get_db
from app.domain import utcnow
from app.membership import signin_points
from app.models import AdminUser, LoginAccount, PointsAccount, Role
from app.security import hash_password
from test_api import admin_headers, make_client

SETTINGS = {"signin_enabled": True, "signin_rate_bps": 10, "signin_min_points": 1, "signin_max_points": 500,
            "renewal_enabled": False, "renewal_fee_points": 100, "renewal_free_days": 30}


def key():
    return {"Idempotency-Key": uuid.uuid4().hex}


def open_member(client, headers, prefix="qd"):
    customer = client.post("/admin/customers", headers=headers, json={
        "name": "签到会员", "phone": "13900139000", "id_number": f"{prefix}0101199001011234", "account_prefix": prefix,
    }).json()
    item = client.post(f"/admin/customers/{customer['id']}/accounts/batch", headers=headers | key(), json={"count": 1, "total_points": 1000}).json()["items"][0]
    session = client.post("/v1/auth/login", json={"username": item["username"], "password": item["initial_password"], "device_id": f"{prefix}-device"}).json()
    return item["account_id"], {"Authorization": f"Bearer {session['access_token']}"}


def with_db(client, action):
    gen = client.app.dependency_overrides[get_db]()
    db = next(gen)
    try:
        result = action(db)
        db.commit()
        return result
    finally:
        gen.close()


def test_signin_points_has_floor_and_cap():
    rule = SimpleNamespace(signin_rate_bps=10, signin_min_points=1, signin_max_points=500)
    assert [signin_points(x, rule) for x in (0, 50_000, 1_000_000, 10_000_000)] == [1, 50, 500, 500]


def test_daily_signin_once_per_day_and_ledger():
    client = make_client()
    admin = admin_headers(client)
    account_id, member = open_member(client, admin)
    assert client.post("/v1/account/signin", headers=member).json()["detail"]["code"] == "SIGNIN_DISABLED"
    assert client.put("/admin/membership-settings", headers=admin, json=SETTINGS).status_code == 200
    client.post("/admin/adjustments", headers=admin | key(), json={"account_id": account_id, "delta_points": 200_000, "reason": "测试余额"})

    first = client.post("/v1/account/signin", headers=member)
    assert first.status_code == 200 and first.json()["points"] == 200 and first.json()["base_points"] == 200_000
    assert client.post("/v1/account/signin", headers=member).json()["detail"]["code"] == "SIGNIN_DONE"

    overview = client.get("/v1/account/overview", headers=member).json()
    assert overview["membership"]["signed_today"] is True
    assert overview["signin_earned_points"] == 200 and overview["available_points"] == 200_200
    ledger = client.get(f"/admin/ledger?account_id={account_id}&entry_type=DAILY_SIGNIN", headers=admin).json()
    assert ledger["total"] == 1 and ledger["items"][0]["points"] == 200


def test_renewal_start_fee_and_limits():
    client = make_client()
    admin = admin_headers(client)
    account_id, member = open_member(client, admin)
    assert client.post("/v1/account/renewals", headers=member | key()).json()["detail"]["code"] == "RENEWAL_DISABLED"

    started = client.put("/admin/membership-settings", headers=admin, json=SETTINGS | {"renewal_enabled": True}).json()
    assert started["accounts_started"] == 1
    first_expiry = with_db(client, lambda db: db.get(LoginAccount, account_id).expires_at)
    assert abs(first_expiry - (utcnow() + timedelta(days=30))) < timedelta(minutes=1)
    assert client.put("/admin/membership-settings", headers=admin, json=SETTINGS | {"renewal_enabled": True}).json()["accounts_started"] == 0

    assert client.post("/v1/account/renewals", headers=member | key()).json()["detail"]["code"] == "RENEWAL_INSUFFICIENT"
    client.post("/admin/adjustments", headers=admin | key(), json={"account_id": account_id, "delta_points": 150, "reason": "测试续费"})
    renewed = client.post("/v1/account/renewals", headers=member | key())
    assert renewed.status_code == 200 and renewed.json()["available_points"] == 50
    second_expiry = with_db(client, lambda db: db.get(LoginAccount, account_id).expires_at)
    assert timedelta(days=27) < second_expiry - first_expiry < timedelta(days=32)
    wallet = with_db(client, lambda db: db.get(PointsAccount, account_id))
    assert wallet.issued_points == wallet.available_points + wallet.frozen_points + wallet.redeemed_points
    assert client.get("/v1/account/overview", headers=member).json()["renewal_spent_points"] == 100

    client.put("/admin/membership-settings", headers=admin, json=SETTINGS | {"renewal_enabled": True, "renewal_fee_points": 0})
    codes = [client.post("/v1/account/renewals", headers=member | key()).status_code for _ in range(12)]
    assert 409 in codes and codes.count(200) <= 11
    logs = client.get("/admin/audit-logs?action=ACCOUNT_RENEWED", headers=admin).json()
    assert logs["total"] == 1 + codes.count(200)


def test_expired_account_cannot_claim_or_signin_until_extended():
    client = make_client()
    admin = admin_headers(client)
    client.put("/admin/membership-settings", headers=admin, json=SETTINGS | {"renewal_enabled": True})
    account_id, member = open_member(client, admin)
    assert with_db(client, lambda db: db.get(LoginAccount, account_id).expires_at) is not None

    def expire(db):
        db.get(LoginAccount, account_id).expires_at = utcnow() - timedelta(minutes=1)
    with_db(client, expire)
    assert client.post("/v1/check-ins/claim", headers=member | key()).json()["detail"]["code"] == "ACCOUNT_EXPIRED"
    assert client.post("/v1/account/signin", headers=member).json()["detail"]["code"] == "ACCOUNT_EXPIRED"
    assert client.get("/v1/account/overview", headers=member).json()["membership"]["expired"] is True
    assert client.get("/admin/accounts?expiry=expired", headers=admin).json()["total"] == 1

    assert client.post(f"/admin/accounts/{account_id}/extend", headers=admin, json={"days": 7, "reason": "x"}).status_code == 422
    extended = client.post(f"/admin/accounts/{account_id}/extend", headers=admin, json={"days": 7, "reason": "会员申请延期"})
    assert extended.status_code == 200
    assert client.get("/admin/accounts?expiry=expired", headers=admin).json()["total"] == 0
    assert client.post("/v1/check-ins/claim", headers=member | key()).status_code == 200
    logs = client.get("/admin/audit-logs?action=ACCOUNT_EXTENDED", headers=admin).json()["items"]
    assert logs[0]["details"]["days"] == 7 and logs[0]["details"]["reason"] == "会员申请延期"


def test_membership_settings_permissions_and_validation():
    client = make_client()
    admin = admin_headers(client)

    def add_operator(db):
        role = Role(code="OPERATOR", name="运营", permissions=["account:read", "account:write"])
        db.add(role); db.flush()
        db.add(AdminUser(username="operator", password_hash=hash_password("StrongPassword123"), role_id=role.id))
    with_db(client, add_operator)
    operator = admin_headers(client, "operator")
    assert client.get("/admin/membership-settings", headers=operator).status_code == 403
    assert client.put("/admin/membership-settings", headers=operator, json=SETTINGS).status_code == 403
    assert client.put("/admin/membership-settings", headers=admin, json=SETTINGS | {"signin_min_points": 600}).status_code == 422
