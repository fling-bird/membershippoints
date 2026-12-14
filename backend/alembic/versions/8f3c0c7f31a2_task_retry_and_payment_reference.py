"""task retry metadata and unique payment reference

Revision ID: 8f3c0c7f31a2
Revises: c319767e0030
Create Date: 2026-10-21 22:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8f3c0c7f31a2"
down_revision: Union[str, None] = "c319767e0030"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "task_order",
        sa.Column("completion_attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("task_order", sa.Column("next_completion_retry_at", sa.DateTime(), nullable=True))
    op.add_column("task_order", sa.Column("last_completion_error", sa.Text(), nullable=True))
    op.create_index(
        op.f("ix_task_order_next_completion_retry_at"),
        "task_order",
        ["next_completion_retry_at"],
        unique=False,
    )
    with op.batch_alter_table("withdrawal") as batch_op:
        batch_op.create_unique_constraint(
            "uq_withdrawal_payment_reference", ["payment_reference"]
        )


def downgrade() -> None:
    with op.batch_alter_table("withdrawal") as batch_op:
        batch_op.drop_constraint("uq_withdrawal_payment_reference", type_="unique")
    op.drop_index(op.f("ix_task_order_next_completion_retry_at"), table_name="task_order")
    op.drop_column("task_order", "last_completion_error")
    op.drop_column("task_order", "next_completion_retry_at")
    op.drop_column("task_order", "completion_attempts")
