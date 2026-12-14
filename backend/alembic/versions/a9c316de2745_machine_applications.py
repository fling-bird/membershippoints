"""Machine opening requests, independent from account provisioning."""
from alembic import op
import sqlalchemy as sa
revision = 'a9c316de2745'
down_revision = 'f8b205cd1634'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('machine_application',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), primary_key=True, autoincrement=True),
        sa.Column('account_id', sa.BigInteger(), sa.ForeignKey('login_account.id'), nullable=False),
        sa.Column('phone_encrypted', sa.Text(), nullable=False),
        sa.Column('address_encrypted', sa.Text(), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('handled_by', sa.BigInteger(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint('quantity > 0', name='ck_machine_quantity_positive'))
    op.create_index('ix_machine_application_account_id', 'machine_application', ['account_id'])
    op.create_index('ix_machine_application_status', 'machine_application', ['status'])


def downgrade():
    op.drop_table('machine_application')
