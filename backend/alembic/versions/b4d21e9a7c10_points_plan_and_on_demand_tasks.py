"""points plan and on-demand task generation

Revision ID: b4d21e9a7c10
Revises: 8f3c0c7f31a2
Create Date: 2026-10-21 22:20:00
"""

from datetime import datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b4d21e9a7c10"
down_revision: Union[str, None] = "8f3c0c7f31a2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "points_plan",
        sa.Column("id", PK, autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("mode", sa.Enum("REGULAR", "DECAY", name="planmode"), nullable=False),
        sa.Column("monthly_ratio_bps", sa.Integer(), nullable=False),
        sa.Column("duration_months", sa.Integer(), nullable=True),
        sa.Column("tasks_per_cycle", sa.Integer(), nullable=False),
        sa.Column("task_hours", sa.Integer(), nullable=False),
        sa.Column("status", sa.Enum("DRAFT", "PUBLISHED", "PAUSED", name="planstatus"), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("monthly_ratio_bps > 0", name="ck_plan_monthly_ratio_positive"),
        sa.CheckConstraint("tasks_per_cycle > 0", name="ck_plan_tasks_positive"),
        sa.CheckConstraint("task_hours > 0", name="ck_plan_task_hours_positive"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version"),
    )
    op.create_index(op.f("ix_points_plan_status"), "points_plan", ["status"], unique=False)

    now = datetime.utcnow()
    op.bulk_insert(
        sa.table(
            "points_plan",
            sa.column("name", sa.String),
            sa.column("version", sa.Integer),
            sa.column("mode", sa.String),
            sa.column("monthly_ratio_bps", sa.Integer),
            sa.column("duration_months", sa.Integer),
            sa.column("tasks_per_cycle", sa.Integer),
            sa.column("task_hours", sa.Integer),
            sa.column("status", sa.String),
            sa.column("published_at", sa.DateTime),
            sa.column("created_at", sa.DateTime),
        ),
        [
            {
                "name": "常规签到",
                "version": 1,
                "mode": "REGULAR",
                "monthly_ratio_bps": 1000,
                "duration_months": None,
                "tasks_per_cycle": 10,
                "task_hours": 24,
                "status": "PUBLISHED",
                "published_at": now,
                "created_at": now,
            },
            {
                "name": "衰减18个月",
                "version": 2,
                "mode": "DECAY",
                "monthly_ratio_bps": 1000,
                "duration_months": 18,
                "tasks_per_cycle": 10,
                "task_hours": 24,
                "status": "PUBLISHED",
                "published_at": now,
                "created_at": now,
            },
        ],
    )

    with op.batch_alter_table("login_account") as batch_op:
        batch_op.add_column(sa.Column("plan_id", PK, nullable=True))
    op.execute(
        sa.text(
            "UPDATE login_account SET plan_id = ("
            "SELECT id FROM points_plan WHERE mode = 'DECAY' ORDER BY version DESC LIMIT 1"
            ")"
        )
    )
    with op.batch_alter_table("login_account") as batch_op:
        batch_op.alter_column("plan_id", existing_type=PK, nullable=False)
        batch_op.create_foreign_key("fk_login_account_plan_id", "points_plan", ["plan_id"], ["id"])
        batch_op.create_index("ix_login_account_plan_id", ["plan_id"])

    with op.batch_alter_table("reward_cycle") as batch_op:
        batch_op.add_column(sa.Column("mode", sa.String(length=20), nullable=False, server_default="DECAY"))
        batch_op.add_column(sa.Column("quota_points", sa.BigInteger(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("task_quota", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("issued_points", sa.BigInteger(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("plan_snapshot", sa.JSON(), nullable=True))

    op.execute(
        sa.text(
            """
            UPDATE reward_cycle
            SET issued_points = COALESCE((
                    SELECT SUM(reward_fen) FROM task_order
                    WHERE task_order.cycle_id = reward_cycle.id AND task_order.status = 'COMPLETED'
                ), 0),
                quota_points = COALESCE((
                    SELECT SUM(reward_fen) FROM task_order
                    WHERE task_order.cycle_id = reward_cycle.id
                ), 0),
                task_quota = (
                    SELECT COUNT(*) FROM task_order WHERE task_order.cycle_id = reward_cycle.id
                )
            """
        )
    )

    with op.batch_alter_table("task_order") as batch_op:
        batch_op.add_column(sa.Column("points", sa.BigInteger(), nullable=False, server_default="0"))
    op.execute(sa.text("UPDATE task_order SET points = reward_fen WHERE reward_fen > 0"))

    with op.batch_alter_table("reward_account") as batch_op:
        batch_op.drop_constraint("ck_reward_earned_range", type_="check")
        batch_op.create_check_constraint("ck_reward_earned_nonnegative", "earned_fen >= 0")


def downgrade() -> None:
    with op.batch_alter_table("reward_account") as batch_op:
        batch_op.drop_constraint("ck_reward_earned_nonnegative", type_="check")
        batch_op.create_check_constraint(
            "ck_reward_earned_range", "earned_fen >= 0 AND earned_fen <= cap_fen"
        )
    with op.batch_alter_table("task_order") as batch_op:
        batch_op.drop_column("points")
    with op.batch_alter_table("reward_cycle") as batch_op:
        batch_op.drop_column("plan_snapshot")
        batch_op.drop_column("issued_points")
        batch_op.drop_column("task_quota")
        batch_op.drop_column("quota_points")
        batch_op.drop_column("mode")
    with op.batch_alter_table("login_account") as batch_op:
        batch_op.drop_constraint("fk_login_account_plan_id", type_="foreignkey")
        batch_op.drop_index("ix_login_account_plan_id")
        batch_op.drop_column("plan_id")
    op.drop_index(op.f("ix_points_plan_status"), table_name="points_plan")
    op.drop_table("points_plan")
