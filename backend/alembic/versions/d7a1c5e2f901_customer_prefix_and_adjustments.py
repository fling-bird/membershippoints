"""customer account prefix, tags and points adjustments

Revision ID: d7a1c5e2f901
Revises: b4d21e9a7c10
Create Date: 2026-10-21 23:10:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7a1c5e2f901"
down_revision: Union[str, None] = "b4d21e9a7c10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    with op.batch_alter_table("customer") as batch_op:
        batch_op.add_column(sa.Column("account_prefix", sa.String(length=12), nullable=True))
        batch_op.add_column(sa.Column("account_seq", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("tags", sa.JSON(), nullable=True))
        batch_op.create_unique_constraint("uq_customer_account_prefix", ["account_prefix"])

    op.create_table(
        "points_adjustment",
        sa.Column("id", PK, autoincrement=True, nullable=False),
        sa.Column("account_id", PK, nullable=False),
        sa.Column("delta_points", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Enum("PENDING", "APPROVED", "REJECTED", name="adjustmentstatus"), nullable=False),
        sa.Column("requested_by", PK, nullable=False),
        sa.Column("reviewed_by", PK, nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("delta_points <> 0", name="ck_adjustment_delta_nonzero"),
        sa.ForeignKeyConstraint(["account_id"], ["login_account.id"]),
        sa.ForeignKeyConstraint(["requested_by"], ["admin_user.id"]),
        sa.ForeignKeyConstraint(["reviewed_by"], ["admin_user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_points_adjustment_account_id"), "points_adjustment", ["account_id"], unique=False)
    op.create_index(op.f("ix_points_adjustment_status"), "points_adjustment", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_points_adjustment_status"), table_name="points_adjustment")
    op.drop_index(op.f("ix_points_adjustment_account_id"), table_name="points_adjustment")
    op.drop_table("points_adjustment")
    with op.batch_alter_table("customer") as batch_op:
        batch_op.drop_constraint("uq_customer_account_prefix", type_="unique")
        batch_op.drop_column("tags")
        batch_op.drop_column("account_seq")
        batch_op.drop_column("account_prefix")
