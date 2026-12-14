from dataclasses import replace

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app import ratelimit


def make_request(peer: str, headers: dict[str, str] | None = None) -> Request:
    raw_headers = [(key.lower().encode(), value.encode()) for key, value in (headers or {}).items()]
    return Request({"type": "http", "method": "POST", "path": "/v1/auth/login", "headers": raw_headers, "client": (peer, 50000)})


def test_direct_peer_cannot_spoof_forwarded_for():
    request = make_request("203.0.113.9", {"X-Forwarded-For": "1.2.3.4"})
    assert ratelimit.client_ip(request) == "203.0.113.9"


def test_trusted_proxy_uses_rightmost_untrusted_hop():
    request = make_request("127.0.0.1", {"X-Forwarded-For": "1.2.3.4, 198.51.100.7"})
    assert ratelimit.client_ip(request) == "198.51.100.7"


def test_trusted_proxy_falls_back_to_real_ip_header():
    request = make_request("127.0.0.1", {"X-Real-IP": "198.51.100.8"})
    assert ratelimit.client_ip(request) == "198.51.100.8"


def test_per_ip_limit_applies_across_usernames(monkeypatch):
    monkeypatch.setattr(ratelimit, "settings", replace(ratelimit.settings, login_ip_limit_per_minute=3))
    request = make_request("203.0.113.10")
    for index in range(3):
        ratelimit.check_login_allowed(request, "client", f"user{index}")
    with pytest.raises(HTTPException) as exc:
        ratelimit.check_login_allowed(request, "client", "user-x")
    assert exc.value.detail["code"] == "RATE_LIMITED"


def test_account_lock_is_per_scope_and_case_insensitive():
    request = make_request("203.0.113.11")
    for _ in range(5):
        ratelimit.record_login_failure("client", "Zs_01")
    with pytest.raises(HTTPException) as exc:
        ratelimit.check_login_allowed(request, "client", "zs_01")
    assert exc.value.detail["code"] == "ACCOUNT_LOCKED"
    ratelimit.check_login_allowed(request, "admin", "zs_01")
