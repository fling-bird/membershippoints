"""points naming: rename cash-style columns, drop legacy reward rules

Revision ID: f1c4a9d2b6e3
Revises: e3b8f4a1c2d7
Create Date: 2026-10-22 11:40:00
"""

from datetime import datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1c4a9d2b6e3"
down_revision: Union[str, None] = "e3b8f4a1c2d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

LEDGER_OLD = ("TASK_REWARD", "WITHDRAWAL_FREEZE", "WITHDRAWAL_UNFREEZE", "WITHDRAWAL_PAID", "ADJUSTMENT")
LEDGER_NEW = ("CHECKIN_ISSUE", "REDEEM_FREEZE", "REDEEM_RETURN", "REDEEM_COMPLETE", "ADJUSTMENT")
REDEMPTION_OLD = ("SUBMITTED", "APPROVED", "REJECTED", "PAID")
REDEMPTION_NEW = ("SUBMITTED", "APPROVED", "REJECTED", "COMPLETED")

POINTS_ACCOUNT_COLUMNS = [
    ("cap_fen", "total_points"),
    ("earned_fen", "issued_points"),
    ("available_fen", "available_points"),
    ("frozen_fen", "frozen_points"),
    ("paid_fen", "redeemed_points"),
]
LEDGER_COLUMNS = [
    ("amount_fen", "points"),
    ("available_delta_fen", "available_delta"),
    ("frozen_delta_fen", "frozen_delta"),
    ("withdrawal_id", "redemption_id"),
]
LEDGER_INDEXES = [
    ("ix_reward_ledger_account_id", "ix_points_ledger_account_id"),
    ("ix_reward_ledger_created_at", "ix_points_ledger_created_at"),
    ("ix_reward_ledger_withdrawal_id", "ix_points_ledger_redemption_id"),
]
CYCLE_INDEXES = [
    ("ix_reward_cycle_account_id", "ix_points_cycle_account_id"),
    ("ix_reward_cycle_ends_at", "ix_points_cycle_ends_at"),
]
REDEMPTION_COLUMNS = [
    ("amount_fen", "points"),
    ("payment_reference", "reference_no"),
    ("paid_at", "completed_at"),
]
REDEMPTION_INDEXES = [
    ("ix_withdrawal_account_id", "ix_points_redemption_account_id"),
    ("ix_withdrawal_status", "ix_points_redemption_status"),
]
OLD_ACCOUNT_CHECKS = {
    "ck_reward_cap_nonnegative": "cap_fen >= 0",
    "ck_reward_earned_nonnegative": "earned_fen >= 0",
    "ck_reward_balances_nonnegative": "available_fen >= 0 AND frozen_fen >= 0 AND paid_fen >= 0",
    "ck_reward_balance_conservation": "earned_fen = available_fen + frozen_fen + paid_fen",
}
NEW_ACCOUNT_CHECKS = {
    "ck_points_total_nonnegative": "total_points >= 0",
    "ck_points_issued_nonnegative": "issued_points >= 0",
    "ck_points_balances_nonnegative": "available_points >= 0 AND frozen_points >= 0 AND redeemed_points >= 0",
    "ck_points_balance_conservation": "issued_points = available_points + frozen_points + redeemed_points",
}


def _rename_columns(table: str, pairs: list[tuple[str, str]], reverse: bool = False) -> None:
    for old, new in pairs:
        source, target = (new, old) if reverse else (old, new)
        op.execute(f"ALTER TABLE {table} RENAME COLUMN {source} TO {target}")


def _rename_indexes(table: str, pairs: list[tuple[str, str]], reverse: bool = False) -> None:
    for old, new in pairs:
        source, target = (new, old) if reverse else (old, new)
        op.execute(f"ALTER TABLE {table} RENAME INDEX {source} TO {target}")


def _drop_checks(table: str, names) -> None:
    for name in names:
        op.execute(f"ALTER TABLE {table} DROP CHECK {name}")


def _create_checks(table: str, checks: dict[str, str]) -> None:
    for name, condition in checks.items():
        op.create_check_constraint(name, table, condition)


def _remap_enum(table: str, column: str, current: tuple, target: tuple, mapping: dict[str, str], name: str) -> None:
    union = tuple(dict.fromkeys(current + target))
    op.alter_column(table, column, existing_type=sa.Enum(*current, name=name), type_=sa.Enum(*union, name=name), existing_nullable=False)
    for old, new in mapping.items():
        op.execute(sa.text(f"UPDATE {table} SET {column} = :new WHERE {column} = :old").bindparams(new=new, old=old))
    op.alter_column(table, column, existing_type=sa.Enum(*union, name=name), type_=sa.Enum(*target, name=name), existing_nullable=False)


def _foreign_key_name(table: str, column: str) -> str | None:
    return op.get_bind().execute(sa.text(
        "SELECT CONSTRAINT_NAME FROM information_schema.KEY_COLUMN_USAGE "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table AND COLUMN_NAME = :column "
        "AND REFERENCED_TABLE_NAME IS NOT NULL"
    ), {"table": table, "column": column}).scalar()


def _replace_role_permissions(old: str, new: str) -> None:
    op.execute(sa.text(
        "UPDATE role SET permissions = CAST(REPLACE(CAST(permissions AS CHAR), :old, :new) AS JSON)"
    ).bindparams(old=old, new=new))


def upgrade() -> None:
    fk = _foreign_key_name("login_account", "rule_id")
    if fk:
        op.drop_constraint(fk, "login_account", type_="foreignkey")
    op.drop_column("login_account", "rule_id")
    op.drop_column("login_account", "paid_fen")
    _rename_columns("login_account", [("paid_at", "start_at")])
    _rename_indexes("login_account", [("ix_login_account_paid_at", "ix_login_account_start_at")])
    op.drop_table("reward_rule_version")

    _drop_checks("reward_account", OLD_ACCOUNT_CHECKS)
    op.rename_table("reward_account", "points_account")
    op.drop_column("points_account", "exact_earned_fen")
    _rename_columns("points_account", POINTS_ACCOUNT_COLUMNS)
    _create_checks("points_account", NEW_ACCOUNT_CHECKS)

    op.rename_table("reward_cycle", "points_cycle")
    op.drop_column("points_cycle", "exact_reward_fen")
    _rename_indexes("points_cycle", CYCLE_INDEXES)

    _rename_columns("task_order", [("reward_fen", "issued_points")])

    op.rename_table("reward_ledger", "points_ledger")
    _rename_columns("points_ledger", LEDGER_COLUMNS)
    _rename_indexes("points_ledger", LEDGER_INDEXES)
    _remap_enum("points_ledger", "entry_type", LEDGER_OLD, LEDGER_NEW, dict(zip(LEDGER_OLD, LEDGER_NEW)), "ledgertype")

    _drop_checks("withdrawal", ["ck_withdrawal_amount_positive"])
    op.drop_constraint("uq_withdrawal_payment_reference", "withdrawal", type_="unique")
    op.rename_table("withdrawal", "points_redemption")
    _rename_columns("points_redemption", REDEMPTION_COLUMNS)
    _rename_indexes("points_redemption", REDEMPTION_INDEXES)
    op.create_check_constraint("ck_redemption_points_positive", "points_redemption", "points > 0")
    op.create_unique_constraint("uq_redemption_reference_no", "points_redemption", ["reference_no"])
    _remap_enum("points_redemption", "status", REDEMPTION_OLD, REDEMPTION_NEW, {"PAID": "COMPLETED"}, "redemptionstatus")

    _replace_role_permissions("withdrawal:", "redemption:")

    op.execute("UPDATE customer SET tags = JSON_ARRAY() WHERE tags IS NULL")
    op.alter_column("customer", "tags", existing_type=sa.JSON(), nullable=False)
    op.execute("UPDATE points_cycle SET plan_snapshot = JSON_OBJECT() WHERE plan_snapshot IS NULL")
    op.alter_column("points_cycle", "plan_snapshot", existing_type=sa.JSON(), nullable=False)


def downgrade() -> None:
    op.alter_column("points_cycle", "plan_snapshot", existing_type=sa.JSON(), nullable=True)
    op.alter_column("customer", "tags", existing_type=sa.JSON(), nullable=True)
    _replace_role_permissions("redemption:", "withdrawal:")

    _remap_enum("points_redemption", "status", REDEMPTION_NEW, REDEMPTION_OLD, {"COMPLETED": "PAID"}, "withdrawalstatus")
    op.drop_constraint("uq_redemption_reference_no", "points_redemption", type_="unique")
    _drop_checks("points_redemption", ["ck_redemption_points_positive"])
    _rename_indexes("points_redemption", REDEMPTION_INDEXES, reverse=True)
    _rename_columns("points_redemption", REDEMPTION_COLUMNS, reverse=True)
    op.rename_table("points_redemption", "withdrawal")
    op.create_check_constraint("ck_withdrawal_amount_positive", "withdrawal", "amount_fen > 0")
    op.create_unique_constraint("uq_withdrawal_payment_reference", "withdrawal", ["payment_reference"])

    _remap_enum("points_ledger", "entry_type", LEDGER_NEW, LEDGER_OLD, dict(zip(LEDGER_NEW, LEDGER_OLD)), "ledgertype")
    _rename_indexes("points_ledger", LEDGER_INDEXES, reverse=True)
    _rename_columns("points_ledger", LEDGER_COLUMNS, reverse=True)
    op.rename_table("points_ledger", "reward_ledger")

    _rename_columns("task_order", [("reward_fen", "issued_points")], reverse=True)

    _rename_indexes("points_cycle", CYCLE_INDEXES, reverse=True)
    op.add_column("points_cycle", sa.Column("exact_reward_fen", sa.Numeric(precision=65, scale=18), nullable=False, server_default="0"))
    op.execute("UPDATE points_cycle SET exact_reward_fen = issued_points")
    op.rename_table("points_cycle", "reward_cycle")

    _drop_checks("points_account", NEW_ACCOUNT_CHECKS)
    _rename_columns("points_account", POINTS_ACCOUNT_COLUMNS, reverse=True)
    op.add_column("points_account", sa.Column("exact_earned_fen", sa.Numeric(precision=65, scale=18), nullable=False, server_default="0"))
    op.execute("UPDATE points_account SET exact_earned_fen = earned_fen")
    op.rename_table("points_account", "reward_account")
    _create_checks("reward_account", OLD_ACCOUNT_CHECKS)

    op.create_table(
        "reward_rule_version",
        sa.Column("id", PK, autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("monthly_rate_bps", sa.Integer(), nullable=False),
        sa.Column("total_cap_bps", sa.Integer(), nullable=False),
        sa.Column("stages", sa.JSON(), nullable=False),
        sa.Column("status", sa.Enum("DRAFT", "PUBLISHED", "ARCHIVED", name="rulestatus"), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("config_hash"),
        sa.UniqueConstraint("version"),
    )
    now = datetime.utcnow()
    op.bulk_insert(
        sa.table(
            "reward_rule_version",
            sa.column("name", sa.String), sa.column("version", sa.Integer),
            sa.column("monthly_rate_bps", sa.Integer), sa.column("total_cap_bps", sa.Integer),
            sa.column("stages", sa.JSON), sa.column("status", sa.String), sa.column("config_hash", sa.String),
            sa.column("published_at", sa.DateTime), sa.column("created_at", sa.DateTime),
        ),
        [{
            "name": "默认积分发放规则", "version": 1, "monthly_rate_bps": 400, "total_cap_bps": 7000,
            "stages": [{"start_cycle": 1, "end_cycle": None, "hours": 24}], "status": "PUBLISHED",
            "config_hash": "downgrade-placeholder", "published_at": now, "created_at": now,
        }],
    )
    _rename_indexes("login_account", [("ix_login_account_paid_at", "ix_login_account_start_at")], reverse=True)
    _rename_columns("login_account", [("paid_at", "start_at")], reverse=True)
    op.add_column("login_account", sa.Column("paid_fen", sa.BigInteger(), nullable=False, server_default="0"))
    op.execute("UPDATE login_account JOIN reward_account ON reward_account.account_id = login_account.id SET login_account.paid_fen = reward_account.cap_fen")
    op.add_column("login_account", sa.Column("rule_id", PK, nullable=True))
    op.execute("UPDATE login_account SET rule_id = (SELECT id FROM reward_rule_version ORDER BY version LIMIT 1)")
    op.alter_column("login_account", "rule_id", existing_type=PK, nullable=False)
    op.create_foreign_key("fk_login_account_rule_id", "login_account", "reward_rule_version", ["rule_id"], ["id"])
