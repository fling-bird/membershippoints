from __future__ import annotations

import ipaddress
import time

from fastapi import HTTPException, Request

from .config import settings


class _DatabaseCounter:
    """Shared, durable counters; no per-process fallback that weakens limits."""
    def __init__(self, session_factory=None):
        from .database import SessionLocal
        self.session_factory = session_factory or SessionLocal

    def _key(self, key):
        import hashlib
        return hashlib.sha256(key.encode()).hexdigest()

    def incr(self, key, ttl):
        from datetime import timedelta
        from sqlalchemy import select
        from sqlalchemy.dialects.mysql import insert as mysql_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        from .domain import utcnow
        from .models import LoginRateCounter
        key = self._key(key)
        now = utcnow()
        with self.session_factory.begin() as db:
            values = dict(key=key, count=0, expires_at=now + timedelta(seconds=ttl))
            if db.bind.dialect.name == 'mysql':
                stmt = mysql_insert(LoginRateCounter).values(**values)
                db.execute(stmt.on_duplicate_key_update(key=stmt.inserted.key))
            else:
                stmt = sqlite_insert(LoginRateCounter).values(**values)
                db.execute(stmt.on_conflict_do_nothing(index_elements=['key']))
            row = db.scalar(select(LoginRateCounter).where(LoginRateCounter.key == key).with_for_update())
            if row.expires_at <= now:
                row.count = 0
                row.expires_at = now + timedelta(seconds=ttl)
            row.count += 1
            return row.count

    def get(self, key):
        from .domain import utcnow
        from .models import LoginRateCounter
        with self.session_factory() as db:
            row = db.get(LoginRateCounter, self._key(key))
            return row.count if row and row.expires_at > utcnow() else 0

    def expire(self, key, ttl):
        from datetime import timedelta
        from sqlalchemy import update
        from .domain import utcnow
        from .models import LoginRateCounter
        with self.session_factory.begin() as db:
            db.execute(update(LoginRateCounter).where(LoginRateCounter.key == self._key(key)).values(expires_at=utcnow()+timedelta(seconds=ttl)))

    def delete(self, key):
        from sqlalchemy import delete
        from .models import LoginRateCounter
        with self.session_factory.begin() as db:
            db.execute(delete(LoginRateCounter).where(LoginRateCounter.key == self._key(key)))


_counter = _DatabaseCounter()


def _counter_call(method, *args):
    from sqlalchemy.exc import SQLAlchemyError
    try:
        return getattr(_counter, method)(*args)
    except SQLAlchemyError:
        raise HTTPException(503, detail='登录保护服务暂不可用，请稍后重试')


def _incr(key, ttl): return _counter_call('incr', key, ttl)
def _get(key): return _counter_call('get', key)
def _expire(key, ttl): return _counter_call('expire', key, ttl)
def _delete(key): return _counter_call('delete', key)


def _parse_ip(value: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address((value or "").strip())
    except ValueError:
        return None


def _is_trusted(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return any(ip in network for network in settings.trusted_proxies)


def client_ip(request: Request) -> str:
    """Only trust X-Forwarded-For / X-Real-IP when the direct peer is a configured proxy."""
    peer = _parse_ip(request.client.host if request.client else None)
    if peer is None:
        return "unknown"
    if not _is_trusted(peer):
        return str(peer)
    forwarded = [_parse_ip(part) for part in request.headers.get("x-forwarded-for", "").split(",")]
    for hop in reversed([ip for ip in forwarded if ip is not None]):
        if not _is_trusted(hop):
            return str(hop)
    real_ip = _parse_ip(request.headers.get("x-real-ip"))
    return str(real_ip or peer)


def _failure_key(scope: str, username: str) -> str:
    return f"login-fail:{scope}:{username.strip().lower()}"


def check_login_allowed(request: Request, scope: str, username: str) -> str:
    ip = client_ip(request)
    bucket = int(time.time() // 60)
    if _incr(f"login-ip:{scope}:{ip}:{bucket}", 90) > settings.login_ip_limit_per_minute:
        raise HTTPException(429, detail={"code": "RATE_LIMITED", "message": "登录尝试过多，请稍后再试"})
    if _get(_failure_key(scope, username)) >= settings.login_max_failures:
        raise HTTPException(429, detail={
            "code": "ACCOUNT_LOCKED",
            "message": f"密码错误次数过多，账号已锁定 {settings.login_lock_minutes} 分钟",
        })
    return ip


def record_login_failure(scope: str, username: str) -> None:
    key = _failure_key(scope, username)
    lock_seconds = settings.login_lock_minutes * 60
    if _incr(key, lock_seconds) >= settings.login_max_failures:
        _expire(key, lock_seconds)


def reset_login_failures(scope: str, username: str) -> None:
    _delete(_failure_key(scope, username))
