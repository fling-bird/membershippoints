"""points plan monthly hours and decay stages

Revision ID: e3b8f4a1c2d7
Revises: d7a1c5e2f901
Create Date: 2026-10-21 23:50:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e3b8f4a1c2d7"
down_revision: Union[str, None] = "d7a1c5e2f901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("points_plan") as batch_op:
        batch_op.add_column(sa.Column("cycle_hours", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("stages", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("points_plan") as batch_op:
        batch_op.drop_column("stages")
        batch_op.drop_column("cycle_hours")
