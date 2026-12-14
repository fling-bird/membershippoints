"""Shared login counters independent of Redis."""
from alembic import op
import sqlalchemy as sa
revision = 'd6e983ab0142'
down_revision = 'c5d872fa9031'
branch_labels = None
depends_on = None

def upgrade():
    if not sa.inspect(op.get_bind()).has_table('login_rate_counter'):
        op.create_table('login_rate_counter', sa.Column('key', sa.String(64), primary_key=True), sa.Column('count', sa.Integer(), nullable=False), sa.Column('expires_at', sa.DateTime(), nullable=False))
        op.create_index('ix_login_rate_counter_expires_at', 'login_rate_counter', ['expires_at'])

def downgrade():
    op.drop_table('login_rate_counter')
