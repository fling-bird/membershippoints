"""Business lines, three-level leaders and optional admin assignments."""
from alembic import op
import sqlalchemy as sa
revision = 'c1e538fa4967'
down_revision = 'b0d427ef3856'
branch_labels = None
depends_on = None

def upgrade():
    pk = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')
    op.create_table('business_line', sa.Column('id', pk, primary_key=True, autoincrement=True),
        sa.Column('name', sa.String(100), nullable=False, unique=True),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_table('business_leader', sa.Column('id', pk, primary_key=True, autoincrement=True),
        sa.Column('line_id', sa.BigInteger(), sa.ForeignKey('business_line.id'), nullable=False),
        sa.Column('parent_id', sa.BigInteger(), sa.ForeignKey('business_leader.id'), nullable=True),
        sa.Column('name', sa.String(100), nullable=False), sa.Column('level', sa.Integer(), nullable=False),
        sa.CheckConstraint('level >= 1 AND level <= 3', name='ck_business_leader_level'))
    op.create_index('ix_business_leader_line_id', 'business_leader', ['line_id'])
    op.create_index('ix_business_leader_parent_id', 'business_leader', ['parent_id'])
    with op.batch_alter_table('admin_user') as batch:
        batch.add_column(sa.Column('business_line_id', sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column('business_leader_id', sa.BigInteger(), nullable=True))
        batch.create_foreign_key('fk_admin_business_line', 'business_line', ['business_line_id'], ['id'])
        batch.create_foreign_key('fk_admin_business_leader', 'business_leader', ['business_leader_id'], ['id'])
        batch.create_index('ix_admin_user_business_line_id', ['business_line_id'])
        batch.create_index('ix_admin_user_business_leader_id', ['business_leader_id'])

def downgrade():
    with op.batch_alter_table('admin_user') as batch:
        batch.drop_constraint('fk_admin_business_leader', type_='foreignkey')
        batch.drop_constraint('fk_admin_business_line', type_='foreignkey')
        batch.drop_index('ix_admin_user_business_leader_id')
        batch.drop_index('ix_admin_user_business_line_id')
        batch.drop_column('business_leader_id')
        batch.drop_column('business_line_id')
    op.drop_table('business_leader')
    op.drop_table('business_line')
