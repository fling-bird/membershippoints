"""Fixed task rewards and configurable account concurrency.

Existing claimed task snapshots remain payable. Legacy plans must be
reconfigured explicitly: their points used to depend on each account's base.
"""
from alembic import op
import sqlalchemy as sa

revision = "a2c7d911ee04"
down_revision = "f1c4a9d2b6e3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("points_plan", sa.Column("task_points", sa.BigInteger(), nullable=True))
    with op.batch_alter_table("login_account") as batch:
        batch.add_column(sa.Column("max_active_tasks", sa.Integer(), nullable=False, server_default="70"))
        batch.create_check_constraint("ck_account_max_active_positive", "max_active_tasks > 0")
    op.execute("UPDATE points_plan SET status = 'PAUSED' WHERE status = 'PUBLISHED'")


def downgrade():
    with op.batch_alter_table("login_account") as batch:
        batch.drop_constraint("ck_account_max_active_positive", type_="check")
        batch.drop_column("max_active_tasks")
    op.drop_column("points_plan", "task_points")
