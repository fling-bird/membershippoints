"""Daily sign-in bonus and monthly account renewal."""
from alembic import op
import sqlalchemy as sa

revision = 'd3f81a6c2b90'
down_revision = 'c1e538fa4967'
branch_labels = None
depends_on = None

LEDGER_OLD = ('CHECKIN_ISSUE', 'REDEEM_FREEZE', 'REDEEM_RETURN', 'REDEEM_COMPLETE', 'ADJUSTMENT')
LEDGER_NEW = LEDGER_OLD + ('DAILY_SIGNIN', 'RENEWAL_FEE')
SETTINGS = [
    ('signin_enabled', sa.Boolean(), '0'),
    ('signin_rate_bps', sa.Integer(), '10'),
    ('signin_min_points', sa.Integer(), '1'),
    ('signin_max_points', sa.Integer(), '500'),
    ('renewal_enabled', sa.Boolean(), '0'),
    ('renewal_fee_points', sa.Integer(), '0'),
    ('renewal_free_days', sa.Integer(), '30'),
]


def upgrade():
    with op.batch_alter_table('login_account') as batch:
        batch.add_column(sa.Column('expires_at', sa.DateTime(), nullable=True))
        batch.create_index('ix_login_account_expires_at', ['expires_at'])
    with op.batch_alter_table('platform_settings') as batch:
        for name, type_, default in SETTINGS:
            batch.add_column(sa.Column(name, type_, nullable=False, server_default=default))
    if op.get_bind().dialect.name == 'mysql':
        op.alter_column('points_ledger', 'entry_type', existing_type=sa.Enum(*LEDGER_OLD, name='ledgertype'),
                        type_=sa.Enum(*LEDGER_NEW, name='ledgertype'), existing_nullable=False)


def downgrade():
    if op.get_bind().dialect.name == 'mysql':
        op.alter_column('points_ledger', 'entry_type', existing_type=sa.Enum(*LEDGER_NEW, name='ledgertype'),
                        type_=sa.Enum(*LEDGER_OLD, name='ledgertype'), existing_nullable=False)
    with op.batch_alter_table('platform_settings') as batch:
        for name, _, _ in reversed(SETTINGS):
            batch.drop_column(name)
    with op.batch_alter_table('login_account') as batch:
        batch.drop_index('ix_login_account_expires_at')
        batch.drop_column('expires_at')
