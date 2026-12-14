"""Task attributes and customer region."""
from alembic import op
import sqlalchemy as sa
revision = 'b0d427ef3856'
down_revision = 'a9c316de2745'
branch_labels = None
depends_on = None

def upgrade():
    for name in ('ip_lines', 'task_types'):
        op.add_column('task_settings', sa.Column(name, sa.JSON(), nullable=True))
    for name in ('ip_line', 'task_type'):
        op.add_column('market_order', sa.Column(name, sa.String(100), nullable=True))
    for name in ('province', 'city'):
        op.add_column('customer', sa.Column(name, sa.String(100), nullable=True))

def downgrade():
    for name in ('province', 'city'):
        op.drop_column('customer', name)
    for name in ('ip_line', 'task_type'):
        op.drop_column('market_order', name)
    for name in ('ip_lines', 'task_types'):
        op.drop_column('task_settings', name)
