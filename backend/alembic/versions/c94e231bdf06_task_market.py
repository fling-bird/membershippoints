"""Configurable reusable task market entries."""
from alembic import op
import sqlalchemy as sa

revision = "c94e231bdf06"
down_revision = "b83f120ade05"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("task_settings", sa.Column("market_size", sa.Integer(), nullable=False, server_default="100"))
    op.add_column("task_settings", sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("task_order", sa.Column("market_slot", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("task_order", "market_slot")
    op.drop_column("task_settings", "revision")
    op.drop_column("task_settings", "market_size")
