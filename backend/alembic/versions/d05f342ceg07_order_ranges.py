"""Task duration and hourly points ranges; preserve existing fixed rewards."""
from alembic import op
import sqlalchemy as sa

revision = "d05f342ceg07"
down_revision = "c94e231bdf06"
branch_labels = None
depends_on = None


def upgrade():
    for name, type_ in [("min_task_hours", sa.Integer()), ("max_task_hours", sa.Integer()),
                        ("min_unit_points", sa.BigInteger()), ("max_unit_points", sa.BigInteger())]:
        op.add_column("task_settings", sa.Column(name, type_, nullable=True))


def downgrade():
    for name in ("max_unit_points", "min_unit_points", "max_task_hours", "min_task_hours"):
        op.drop_column("task_settings", name)
