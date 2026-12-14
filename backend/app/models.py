from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

PKType = BigInteger().with_variant(Integer, "sqlite")

def utcnow() -> datetime:
    return datetime.utcnow()


class AccountStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class PlanMode(str, enum.Enum):
    REGULAR = "REGULAR"
    DECAY = "DECAY"


class PlanStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    PAUSED = "PAUSED"


class TaskStatus(str, enum.Enum):
    AVAILABLE = "AVAILABLE"
    CLAIMED = "CLAIMED"
    COMPLETED = "COMPLETED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class RedemptionStatus(str, enum.Enum):
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    COMPLETED = "COMPLETED"


class LedgerType(str, enum.Enum):
    CHECKIN_ISSUE = "CHECKIN_ISSUE"
    REDEEM_FREEZE = "REDEEM_FREEZE"
    REDEEM_RETURN = "REDEEM_RETURN"
    REDEEM_COMPLETE = "REDEEM_COMPLETE"
    ADJUSTMENT = "ADJUSTMENT"
    DAILY_SIGNIN = "DAILY_SIGNIN"
    RENEWAL_FEE = "RENEWAL_FEE"


class Customer(Base):
    __tablename__ = "customer"
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    phone_encrypted: Mapped[str] = mapped_column(Text)
    phone_hash: Mapped[str] = mapped_column(String(64), index=True)
    id_number_encrypted: Mapped[str] = mapped_column(Text)
    id_number_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    province: Mapped[Optional[str]] = mapped_column(String(100))
    city: Mapped[Optional[str]] = mapped_column(String(100))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    account_prefix: Mapped[Optional[str]] = mapped_column(String(12), unique=True)
    account_seq: Mapped[int] = mapped_column(Integer, default=0)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    accounts: Mapped[list[LoginAccount]] = relationship(back_populates="customer")


class PointsPlan(Base):
    __tablename__ = "points_plan"
    __table_args__ = (
        CheckConstraint("monthly_ratio_bps > 0", name="ck_plan_monthly_ratio_positive"),
        CheckConstraint("tasks_per_cycle > 0", name="ck_plan_tasks_positive"),
        CheckConstraint("task_hours > 0", name="ck_plan_task_hours_positive"),
    )
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(Integer, unique=True)
    mode: Mapped[PlanMode] = mapped_column(Enum(PlanMode), default=PlanMode.DECAY)
    monthly_ratio_bps: Mapped[int] = mapped_column(Integer)
    duration_months: Mapped[Optional[int]] = mapped_column(Integer)
    tasks_per_cycle: Mapped[int] = mapped_column(Integer)
    task_hours: Mapped[int] = mapped_column(Integer)
    task_points: Mapped[Optional[int]] = mapped_column(BigInteger)
    cycle_hours: Mapped[Optional[int]] = mapped_column(Integer)
    stages: Mapped[Optional[list]] = mapped_column(JSON)
    status: Mapped[PlanStatus] = mapped_column(Enum(PlanStatus), default=PlanStatus.DRAFT, index=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TaskSettings(Base):
    __tablename__ = "task_settings"
    __table_args__ = (CheckConstraint("id = 1", name="ck_task_settings_singleton"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    plan_id: Mapped[Optional[int]] = mapped_column(ForeignKey("points_plan.id"))
    market_size: Mapped[int] = mapped_column(Integer, default=100, server_default="100")
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    min_task_hours: Mapped[Optional[int]] = mapped_column(Integer)
    max_task_hours: Mapped[Optional[int]] = mapped_column(Integer)
    min_unit_points: Mapped[Optional[int]] = mapped_column(BigInteger)
    max_unit_points: Mapped[Optional[int]] = mapped_column(BigInteger)
    ip_lines: Mapped[Optional[list]] = mapped_column(JSON)
    task_types: Mapped[Optional[list]] = mapped_column(JSON)
    pool_target: Mapped[int] = mapped_column(Integer, default=10000, server_default="10000")
    pool_low: Mapped[int] = mapped_column(Integer, default=3000, server_default="3000")
    pool_batch: Mapped[int] = mapped_column(Integer, default=1000, server_default="1000")
    pool_auto: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    pool_refilling: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    pool_last_run: Mapped[Optional[datetime]] = mapped_column(DateTime)
    pool_last_error: Mapped[Optional[str]] = mapped_column(String(1000))


class MarketOrder(Base):
    __tablename__ = "market_order"
    __table_args__ = (Index("ix_market_sample", "status", "sample_key"), Index("ix_market_claimed", "claimed_at"), Index("ix_market_created", "created_at"))
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    status: Mapped[str] = mapped_column(String(16), default="AVAILABLE")
    batch_id: Mapped[Optional[int]] = mapped_column(ForeignKey('generation_batch.id'), index=True)
    ip_line: Mapped[Optional[str]] = mapped_column(String(100))
    task_type: Mapped[Optional[str]] = mapped_column(String(100))
    sample_key: Mapped[int] = mapped_column(BigInteger)
    duration_seconds: Mapped[int] = mapped_column(BigInteger)
    unit_points: Mapped[Optional[int]] = mapped_column(BigInteger)
    points: Mapped[int] = mapped_column(BigInteger)
    config_revision: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    claimed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    claimed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("login_account.id"))


class LoginAccount(Base):
    __tablename__ = "login_account"
    __table_args__ = (CheckConstraint("max_active_tasks > 0", name="ck_account_max_active_positive"),)
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customer.id"), index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("points_plan.id"), index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    password_encrypted: Mapped[Optional[str]] = mapped_column(Text)
    start_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    status: Mapped[AccountStatus] = mapped_column(Enum(AccountStatus), default=AccountStatus.ACTIVE)
    device_id: Mapped[Optional[str]] = mapped_column(String(128), index=True)
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    max_active_tasks: Mapped[int] = mapped_column(Integer, default=70, server_default="70")
    # NULL means the renewal feature has not started for this account yet.
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    customer: Mapped[Customer] = relationship(back_populates="accounts")
    plan: Mapped[PointsPlan] = relationship()
    points_account: Mapped[PointsAccount] = relationship(back_populates="account", uselist=False)


class PointsAccount(Base):
    __tablename__ = "points_account"
    __table_args__ = (
        CheckConstraint("total_points >= 0", name="ck_points_total_nonnegative"),
        CheckConstraint("issued_points >= 0", name="ck_points_issued_nonnegative"),
        CheckConstraint("available_points >= 0 AND frozen_points >= 0 AND redeemed_points >= 0", name="ck_points_balances_nonnegative"),
        CheckConstraint("issued_points = available_points + frozen_points + redeemed_points", name="ck_points_balance_conservation"),
    )
    account_id: Mapped[int] = mapped_column(ForeignKey("login_account.id"), primary_key=True)
    total_points: Mapped[int] = mapped_column(BigInteger)
    issued_points: Mapped[int] = mapped_column(BigInteger, default=0)
    available_points: Mapped[int] = mapped_column(BigInteger, default=0)
    frozen_points: Mapped[int] = mapped_column(BigInteger, default=0)
    redeemed_points: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    account: Mapped[LoginAccount] = relationship(back_populates="points_account")


class PointsCycle(Base):
    __tablename__ = "points_cycle"
    __table_args__ = (
        UniqueConstraint("account_id", "cycle_index", name="uq_cycle_account_index"),
        CheckConstraint("target_seconds > 0", name="ck_cycle_target_positive"),
        CheckConstraint("credited_seconds >= 0 AND credited_seconds <= target_seconds", name="ck_cycle_credit_range"),
    )
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("login_account.id"), index=True)
    cycle_index: Mapped[int] = mapped_column(Integer)
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    target_seconds: Mapped[int] = mapped_column(BigInteger)
    credited_seconds: Mapped[int] = mapped_column(BigInteger, default=0)
    mode: Mapped[str] = mapped_column(String(20), default=PlanMode.REGULAR.value)
    quota_points: Mapped[int] = mapped_column(BigInteger, default=0)
    task_quota: Mapped[int] = mapped_column(Integer, default=0)
    issued_points: Mapped[int] = mapped_column(BigInteger, default=0)
    plan_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TaskOrder(Base):
    __tablename__ = "task_order"
    __table_args__ = (
        UniqueConstraint("cycle_id", "sequence", name="uq_task_cycle_sequence"),
        CheckConstraint("duration_seconds > 0", name="ck_task_duration_positive"),
        Index("ix_task_due", "status", "due_at"),
    )
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("login_account.id"), index=True)
    cycle_id: Mapped[int] = mapped_column(ForeignKey("points_cycle.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    market_slot: Mapped[Optional[int]] = mapped_column(Integer)
    pool_order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("market_order.id"), unique=True)
    duration_seconds: Mapped[int] = mapped_column(BigInteger)
    points: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[TaskStatus] = mapped_column(Enum(TaskStatus), default=TaskStatus.AVAILABLE)
    claimed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    due_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    issued_points: Mapped[int] = mapped_column(BigInteger, default=0)
    completion_attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_completion_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime, index=True)
    last_completion_error: Mapped[Optional[str]] = mapped_column(Text)
    rule_snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PointsLedger(Base):
    __tablename__ = "points_ledger"
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("login_account.id"), index=True)
    entry_type: Mapped[LedgerType] = mapped_column(Enum(LedgerType))
    points: Mapped[int] = mapped_column(BigInteger)
    available_delta: Mapped[int] = mapped_column(BigInteger, default=0)
    frozen_delta: Mapped[int] = mapped_column(BigInteger, default=0)
    task_id: Mapped[Optional[int]] = mapped_column(ForeignKey("task_order.id"), unique=True)
    redemption_id: Mapped[Optional[int]] = mapped_column(BigInteger, index=True)
    business_key: Mapped[str] = mapped_column(String(128), unique=True)
    note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Redemption(Base):
    __tablename__ = "points_redemption"
    __table_args__ = (
        CheckConstraint("points > 0", name="ck_redemption_points_positive"),
        UniqueConstraint("reference_no", name="uq_redemption_reference_no"),
    )
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("login_account.id"), index=True)
    product_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    product_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    points: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[RedemptionStatus] = mapped_column(Enum(RedemptionStatus), index=True)
    reviewer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("admin_user.id"))
    reference_no: Mapped[Optional[str]] = mapped_column(String(128))
    review_note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class AdjustmentStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class PointsAdjustment(Base):
    __tablename__ = "points_adjustment"
    __table_args__ = (CheckConstraint("delta_points <> 0", name="ck_adjustment_delta_nonzero"),)
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("login_account.id"), index=True)
    delta_points: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[AdjustmentStatus] = mapped_column(Enum(AdjustmentStatus), default=AdjustmentStatus.PENDING, index=True)
    requested_by: Mapped[int] = mapped_column(ForeignKey("admin_user.id"))
    reviewed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("admin_user.id"))
    review_note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    account: Mapped[LoginAccount] = relationship()


class Role(Base):
    __tablename__ = "role"
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    permissions: Mapped[list] = mapped_column(JSON)
    is_system: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BusinessLine(Base):
    __tablename__ = "business_line"
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BusinessLeader(Base):
    __tablename__ = "business_leader"
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("business_line.id"), index=True)
    parent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("business_leader.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    level: Mapped[int] = mapped_column(Integer)
    __table_args__ = (CheckConstraint("level >= 1 AND level <= 3", name="ck_business_leader_level"),)


class AdminUser(Base):
    __tablename__ = "admin_user"
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role_id: Mapped[int] = mapped_column(ForeignKey("role.id"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    business_line_id: Mapped[Optional[int]] = mapped_column(ForeignKey("business_line.id"), index=True)
    business_leader_id: Mapped[Optional[int]] = mapped_column(ForeignKey("business_leader.id"), index=True)
    role: Mapped[Role] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    actor_type: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(String(100), index=True)
    target_type: Mapped[str] = mapped_column(String(50))
    target_id: Mapped[Optional[str]] = mapped_column(String(64))
    details: Mapped[Optional[dict]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class OutboxEvent(Base):
    __tablename__ = "outbox_event"
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(36), unique=True)
    event_type: Mapped[str] = mapped_column(String(100), index=True)
    aggregate_id: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_retry_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_record"
    __table_args__ = (UniqueConstraint("scope", "idempotency_key", name="uq_idempotency_scope_key"),)
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(100))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="PROCESSING")
    response_json: Mapped[Optional[dict]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class GenerationBatch(Base):
    __tablename__ = 'generation_batch'
    replenishment_method: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    config_revision: Mapped[int] = mapped_column(Integer)
    config_snapshot: Mapped[dict] = mapped_column(JSON)
    generated: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class PlatformSettings(Base):
    __tablename__ = 'platform_settings'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    claim_paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default='0')
    pause_message: Mapped[str] = mapped_column(String(500), default='订单领取暂时暂停，请稍后再试。')
    support_text: Mapped[str] = mapped_column(Text, default='请联系为您开户的运营人员。')
    announcement: Mapped[str] = mapped_column(Text, default='')
    latest_version: Mapped[str] = mapped_column(String(32), default='1.0.0')
    download_url: Mapped[str] = mapped_column(String(500), default='')
    release_notes: Mapped[str] = mapped_column(Text, default='')
    settlement_delay_seconds: Mapped[int] = mapped_column(Integer, default=300)
    scheduler_stale_seconds: Mapped[int] = mapped_column(Integer, default=60)
    signin_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default='0')
    signin_rate_bps: Mapped[int] = mapped_column(Integer, default=10, server_default='10')
    signin_min_points: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    signin_max_points: Mapped[int] = mapped_column(Integer, default=500, server_default='500')
    renewal_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default='0')
    renewal_fee_points: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    renewal_free_days: Mapped[int] = mapped_column(Integer, default=30, server_default='30')


class OperationalAlert(Base):
    __tablename__ = 'operational_alert'
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), index=True)
    message: Mapped[str] = mapped_column(String(1000))
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    acknowledged_by: Mapped[Optional[int]] = mapped_column(BigInteger)
    note: Mapped[Optional[str]] = mapped_column(String(500))
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, index=True)


class MarketObservation(Base):
    __tablename__ = 'market_observation'
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class NotificationRead(Base):
    __tablename__ = 'notification_read'
    account_id: Mapped[int] = mapped_column(ForeignKey('login_account.id'), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Announcement(Base):
    __tablename__ = 'announcement'
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='DRAFT', index=True)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    ends_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AnnouncementRead(Base):
    __tablename__ = 'announcement_read'
    account_id: Mapped[int] = mapped_column(ForeignKey('login_account.id'), primary_key=True)
    announcement_id: Mapped[int] = mapped_column(ForeignKey('announcement.id'), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer)
    read_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MemberMessage(Base):
    __tablename__ = 'member_message'
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('login_account.id'), index=True)
    event_key: Mapped[str] = mapped_column(String(128), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    points: Mapped[int] = mapped_column(BigInteger, default=0)
    task_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    redemption_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Feedback(Base):
    __tablename__ = 'feedback'
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('login_account.id'), index=True)
    category: Mapped[str] = mapped_column(String(30))
    subject: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    task_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    redemption_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(20), default='OPEN', index=True)
    assigned_to: Mapped[Optional[int]] = mapped_column(ForeignKey('admin_user.id'))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class FeedbackReply(Base):
    __tablename__ = 'feedback_reply'
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    feedback_id: Mapped[int] = mapped_column(ForeignKey('feedback.id'), index=True)
    actor_type: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[int] = mapped_column(BigInteger)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SchedulerHeartbeat(Base):
    __tablename__ = 'scheduler_heartbeat'
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    succeeded_at: Mapped[datetime] = mapped_column(DateTime)
    details: Mapped[dict] = mapped_column(JSON)


class ServicePolicy(Base):
    __tablename__ = 'service_policy'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    redemption_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    redemption_description: Mapped[str] = mapped_column(Text, default='')
    redemption_delivery: Mapped[str] = mapped_column(Text, default='')
    redemption_hours: Mapped[int] = mapped_column(Integer, default=72)
    support_text: Mapped[str] = mapped_column(Text, default='请联系为您开户的运营人员核验身份并处理密码重置或设备解绑。')
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    reminder_interval_seconds: Mapped[int] = mapped_column(Integer, default=60)
    revision: Mapped[int] = mapped_column(Integer, default=1)


class RedemptionProduct(Base):
    __tablename__ = 'redemption_product'
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    points: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClientRelease(Base):
    __tablename__ = 'client_release'
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    version: Mapped[str] = mapped_column(String(32), unique=True)
    channel: Mapped[str] = mapped_column(String(20), default='TEST')
    status: Mapped[str] = mapped_column(String(20), default='DRAFT', index=True)
    download_url: Mapped[str] = mapped_column(String(500))
    sha256: Mapped[str] = mapped_column(String(64))
    notes: Mapped[str] = mapped_column(Text)
    min_supported_version: Mapped[str] = mapped_column(String(32), default='1.0.0')
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LoginRateCounter(Base):
    __tablename__ = 'login_rate_counter'
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)


class FAQ(Base):
    __tablename__ = 'faq'
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    question: Mapped[str] = mapped_column(String(200))
    answer: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='DRAFT', index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MachineApplication(Base):
    __tablename__ = 'machine_application'
    id: Mapped[int] = mapped_column(PKType, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('login_account.id'), index=True)
    phone_encrypted: Mapped[str] = mapped_column(Text)
    address_encrypted: Mapped[str] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default='SUBMITTED', index=True)
    note: Mapped[str] = mapped_column(Text, default='')
    revision: Mapped[int] = mapped_column(Integer, default=1)
    handled_by: Mapped[Optional[int]] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    __table_args__ = (CheckConstraint('quantity > 0', name='ck_machine_quantity_positive'),)
