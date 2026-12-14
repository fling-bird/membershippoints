"""Use one task configuration for all accounts; retain historical snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "b83f120ade05"
down_revision = "a2c7d911ee04"
branch_labels = None
depends_on = None


def upgrade():
    # Development startup may already have created this table via create_all.
    # Adopt that table without resetting its existing configuration.
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("task_settings"):
        op.create_table(
            "task_settings",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
            sa.Column("plan_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("points_plan.id"), nullable=True),
            sa.CheckConstraint("id = 1", name="ck_task_settings_singleton"),
        )
    elif not {"id", "plan_id"}.issubset({column["name"] for column in inspector.get_columns("task_settings")}):
        raise RuntimeError("Existing task_settings table has an incompatible structure")
    # Do not choose between different historical rewards on behalf of the operator.
    # New claims resume after the operator saves the unified configuration.
    op.execute("INSERT INTO task_settings (id, plan_id) SELECT 1, NULL WHERE NOT EXISTS (SELECT 1 FROM task_settings WHERE id = 1)")


def downgrade():
    op.drop_table("task_settings")
