"""Daily sign-in bonus and monthly account renewal."""
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .domain import DomainError, add_anchor_months, shanghai_local, utcnow
from .models import AuditLog, LedgerType, LoginAccount, PointsAccount, PointsLedger
from .operations import platform_settings

MAX_PREPAID_MONTHS = 12


def signin_points(available: int, settings) -> int:
    return min(settings.signin_max_points, max(settings.signin_min_points, available * settings.signin_rate_bps // 10_000))


def is_expired(account: LoginAccount, settings, now: datetime) -> bool:
    return bool(settings.renewal_enabled and account.expires_at and account.expires_at <= now)


def ensure_active_period(db: Session, account: LoginAccount, now: datetime) -> None:
    if is_expired(account, platform_settings(db), now):
        raise DomainError("ACCOUNT_EXPIRED", "账号已到期，续费后可继续接单和签到", 409)


def initial_expiry(db: Session, now: datetime) -> datetime | None:
    settings = platform_settings(db)
    return now + timedelta(days=settings.renewal_free_days) if settings.renewal_enabled else None


def start_renewal(db: Session, now: datetime) -> int:
    """Give every account without a period its free first period."""
    settings = platform_settings(db)
    result = db.execute(update(LoginAccount).where(LoginAccount.expires_at.is_(None))
                        .values(expires_at=now + timedelta(days=settings.renewal_free_days)))
    return result.rowcount


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _lock(db: Session, account_id: int) -> tuple[LoginAccount, PointsAccount]:
    account = db.scalar(select(LoginAccount).where(LoginAccount.id == account_id).with_for_update())
    if not account:
        raise DomainError("ACCOUNT_NOT_FOUND", "账号不存在", 404)
    wallet = db.scalar(select(PointsAccount).where(PointsAccount.account_id == account_id).with_for_update())
    return account, wallet


def daily_signin(db: Session, account_id: int, now: datetime | None = None) -> dict:
    now = now or utcnow()
    settings = platform_settings(db)
    if not settings.signin_enabled:
        raise DomainError("SIGNIN_DISABLED", "每日签到暂未开放", 409)
    account, wallet = _lock(db, account_id)
    ensure_active_period(db, account, now)
    day = shanghai_local(now).date().isoformat()
    key = f"signin:{account_id}:{day}"
    if db.scalar(select(PointsLedger.id).where(PointsLedger.business_key == key)):
        raise DomainError("SIGNIN_DONE", "今天已经签到过了，明天再来", 409)
    base = wallet.available_points
    points = signin_points(base, settings)
    wallet.issued_points += points
    wallet.available_points += points
    try:
        with db.begin_nested():
            db.add(PointsLedger(account_id=account_id, entry_type=LedgerType.DAILY_SIGNIN, points=points,
                                available_delta=points, business_key=key,
                                note=f"签到时可用 {base} 积分，比例 {settings.signin_rate_bps / 100:g}%"))
    except IntegrityError as exc:
        raise DomainError("SIGNIN_DONE", "今天已经签到过了，明天再来", 409) from exc
    return {"sign_date": day, "points": points, "base_points": base, "available_points": wallet.available_points}


def renew_account(db: Session, account_id: int, now: datetime | None = None) -> dict:
    now = now or utcnow()
    settings = platform_settings(db)
    if not settings.renewal_enabled:
        raise DomainError("RENEWAL_DISABLED", "账号续费暂未开放", 409)
    account, wallet = _lock(db, account_id)
    before = account.expires_at
    after = add_anchor_months(max(now, before or now), 1)
    if after > add_anchor_months(now, MAX_PREPAID_MONTHS):
        raise DomainError("RENEWAL_TOO_FAR", f"最多提前续费到 {MAX_PREPAID_MONTHS} 个月后", 409)
    fee = settings.renewal_fee_points
    if wallet.available_points < fee:
        raise DomainError("RENEWAL_INSUFFICIENT", f"可用积分不足，续费需要 {fee} 积分", 409)
    account.expires_at = after
    if fee:
        wallet.issued_points -= fee
        wallet.available_points -= fee
        db.add(PointsLedger(account_id=account_id, entry_type=LedgerType.RENEWAL_FEE, points=-fee, available_delta=-fee,
                            business_key=f"renewal:{account_id}:{after.isoformat()}",
                            note=f"续费 1 个月，有效期至 {shanghai_local(after):%Y-%m-%d %H:%M}"))
    db.add(AuditLog(actor_type="ACCOUNT", actor_id=account_id, action="ACCOUNT_RENEWED", target_type="login_account",
                    target_id=str(account_id), details={"fee_points": fee, "expires_before": _iso(before), "expires_after": _iso(after)}))
    from .member_services import notify
    notify(db, account_id, f"renewal:{after.isoformat()}", "账号已续费", f"有效期延长至 {shanghai_local(after):%Y-%m-%d %H:%M}", -fee)
    return {"expires_at": after, "fee_points": fee, "available_points": wallet.available_points}


def extend_account(db: Session, account_id: int, days: int, reason: str, admin_id: int, now: datetime | None = None) -> LoginAccount:
    now = now or utcnow()
    account, _ = _lock(db, account_id)
    before = account.expires_at
    account.expires_at = max(now, before or now) + timedelta(days=days)
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin_id, action="ACCOUNT_EXTENDED", target_type="login_account",
                    target_id=str(account_id), details={"days": days, "reason": reason, "expires_before": _iso(before), "expires_after": _iso(account.expires_at)}))
    from .member_services import notify
    notify(db, account_id, f"extend:{account_id}:{account.expires_at.isoformat()}", "账号有效期已延长",
           f"运营已延长 {days} 天，有效期至 {shanghai_local(account.expires_at):%Y-%m-%d %H:%M}")
    return account


def membership_status(db: Session, account: LoginAccount, wallet: PointsAccount, now: datetime) -> dict:
    settings = platform_settings(db)
    day = shanghai_local(now).date().isoformat()
    signed = bool(db.scalar(select(PointsLedger.id).where(PointsLedger.business_key == f"signin:{account.id}:{day}")))
    return {
        "signin_enabled": settings.signin_enabled,
        "signed_today": signed,
        "signin_preview_points": signin_points(wallet.available_points, settings),
        "signin_rate_bps": settings.signin_rate_bps,
        "signin_min_points": settings.signin_min_points,
        "signin_max_points": settings.signin_max_points,
        "renewal_enabled": settings.renewal_enabled,
        "renewal_fee_points": settings.renewal_fee_points,
        "expires_at": account.expires_at if settings.renewal_enabled else None,
        "expired": is_expired(account, settings, now),
    }
