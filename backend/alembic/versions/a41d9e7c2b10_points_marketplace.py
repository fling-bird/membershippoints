"""Add configurable points marketplace and redemption product snapshots."""
from alembic import op
import sqlalchemy as sa

revision = 'a41d9e7c2b10'
down_revision = 'd3f81a6c2b90'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    policy_columns = {column['name'] for column in inspector.get_columns('service_policy')}
    if 'redemption_enabled' not in policy_columns:
        op.add_column('service_policy', sa.Column('redemption_enabled', sa.Boolean(), nullable=False, server_default=sa.false()))
    if not inspector.has_table('redemption_product'):
        op.create_table('redemption_product',
            sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), primary_key=True, autoincrement=True),
            sa.Column('name', sa.String(length=150), nullable=False),
            sa.Column('description', sa.Text(), nullable=False),
            sa.Column('points', sa.BigInteger(), nullable=False),
            sa.Column('is_enabled', sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
        )
    indexes = {index['name'] for index in sa.inspect(bind).get_indexes('redemption_product')}
    if 'ix_redemption_product_is_enabled' not in indexes:
        op.create_index('ix_redemption_product_is_enabled', 'redemption_product', ['is_enabled'])
    redemption_columns = {column['name'] for column in sa.inspect(bind).get_columns('points_redemption')}
    if 'product_id' not in redemption_columns:
        op.add_column('points_redemption', sa.Column('product_id', sa.BigInteger(), nullable=True))
    if 'product_name' not in redemption_columns:
        op.add_column('points_redemption', sa.Column('product_name', sa.String(length=150), nullable=True))
    indexes = {index['name'] for index in sa.inspect(bind).get_indexes('points_redemption')}
    if 'ix_points_redemption_product_id' not in indexes:
        op.create_index('ix_points_redemption_product_id', 'points_redemption', ['product_id'])


def downgrade():
    op.drop_index('ix_points_redemption_product_id', table_name='points_redemption')
    op.drop_column('points_redemption', 'product_name')
    op.drop_column('points_redemption', 'product_id')
    op.drop_index('ix_redemption_product_is_enabled', table_name='redemption_product')
    op.drop_table('redemption_product')
    op.drop_column('service_policy', 'redemption_enabled')
