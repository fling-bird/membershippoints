"""Shared finite order inventory and refill settings."""
from alembic import op
import sqlalchemy as sa
revision = 'e16a453dfa08'
down_revision = 'd05f342ceg07'
branch_labels = None
depends_on = None


def upgrade():
    existing = {column['name'] for column in sa.inspect(op.get_bind()).get_columns('task_settings')}
    for name, default in [('pool_target', '10000'), ('pool_low', '3000'), ('pool_batch', '1000')]:
        if name not in existing:
            op.add_column('task_settings', sa.Column(name, sa.Integer(), nullable=False, server_default=default))
    for name, default in [('pool_auto', '1'), ('pool_refilling', '0')]:
        if name not in existing:
            op.add_column('task_settings', sa.Column(name, sa.Boolean(), nullable=False, server_default=default))
    if 'pool_last_run' not in existing:
        op.add_column('task_settings', sa.Column('pool_last_run', sa.DateTime(), nullable=True))
    if 'pool_last_error' not in existing:
        op.add_column('task_settings', sa.Column('pool_last_error', sa.String(1000), nullable=True))
    pk = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')
    if not sa.inspect(op.get_bind()).has_table('market_order'):
        op.create_table('market_order',
            sa.Column('id', pk, primary_key=True, autoincrement=True),
            sa.Column('status', sa.String(16), nullable=False),
            sa.Column('sample_key', sa.BigInteger(), nullable=False),
            sa.Column('duration_seconds', sa.BigInteger(), nullable=False),
            sa.Column('unit_points', sa.BigInteger(), nullable=True),
            sa.Column('points', sa.BigInteger(), nullable=False),
            sa.Column('config_revision', sa.Integer(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('claimed_at', sa.DateTime(), nullable=True),
            sa.Column('claimed_by', pk, sa.ForeignKey('login_account.id'), nullable=True))
        op.create_index('ix_market_sample', 'market_order', ['status', 'sample_key'])
        op.create_index('ix_market_claimed', 'market_order', ['claimed_at'])
        op.create_index('ix_market_created', 'market_order', ['created_at'])
    if 'pool_order_id' not in {column['name'] for column in sa.inspect(op.get_bind()).get_columns('task_order')}:
        with op.batch_alter_table('task_order') as batch:
            batch.add_column(sa.Column('pool_order_id', pk, nullable=True))
            batch.create_foreign_key('fk_task_pool_order', 'market_order', ['pool_order_id'], ['id'])
            batch.create_unique_constraint('uq_task_pool_order', ['pool_order_id'])


def downgrade():
    with op.batch_alter_table('task_order') as batch:
        batch.drop_constraint('uq_task_pool_order', type_='unique')
        batch.drop_constraint('fk_task_pool_order', type_='foreignkey')
        batch.drop_column('pool_order_id')
    op.drop_table('market_order')
    for name in ('pool_last_error', 'pool_last_run', 'pool_refilling', 'pool_auto', 'pool_batch', 'pool_low', 'pool_target'):
        op.drop_column('task_settings', name)
