"""Member workspace, generation batches and operational monitoring."""
from alembic import op
import sqlalchemy as sa
revision = 'f27b564efa09'
down_revision = 'e16a453dfa08'
branch_labels = None
depends_on = None


def _ensure_table(name, *columns):
    # create_all or an interrupted MySQL DDL migration may already have created it.
    if not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns)


def _ensure_index(name, table, columns):
    indexes = sa.inspect(op.get_bind()).get_indexes(table)
    if not any(index['name'] == name or index['column_names'] == columns for index in indexes):
        op.create_index(name, table, columns)


def upgrade():
    pk = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')
    _ensure_table('generation_batch', sa.Column('id', pk, primary_key=True, autoincrement=True), sa.Column('config_revision', sa.Integer(), nullable=False), sa.Column('config_snapshot', sa.JSON(), nullable=False), sa.Column('generated', sa.Integer(), nullable=False), sa.Column('created_at', sa.DateTime(), nullable=False))
    _ensure_index('ix_generation_batch_created_at','generation_batch',['created_at'])
    inspector = sa.inspect(op.get_bind())
    columns = {column['name'] for column in inspector.get_columns('market_order')}
    foreign_keys = inspector.get_foreign_keys('market_order')
    indexes = inspector.get_indexes('market_order')
    with op.batch_alter_table('market_order') as batch:
        if 'batch_id' not in columns:
            batch.add_column(sa.Column('batch_id', pk, nullable=True))
        if not any(fk['constrained_columns'] == ['batch_id'] and fk['referred_table'] == 'generation_batch' and fk['referred_columns'] == ['id'] for fk in foreign_keys):
            batch.create_foreign_key('fk_market_generation_batch','generation_batch',['batch_id'],['id'])
        if not any(index['column_names'] == ['batch_id'] for index in indexes):
            batch.create_index('ix_market_order_batch_id',['batch_id'])
    _ensure_table('platform_settings', sa.Column('id', sa.Integer(), primary_key=True), sa.Column('claim_paused', sa.Boolean(), nullable=False, server_default='0'), sa.Column('pause_message', sa.String(500), nullable=False), sa.Column('support_text', sa.Text(), nullable=False), sa.Column('announcement', sa.Text(), nullable=False), sa.Column('latest_version', sa.String(32), nullable=False), sa.Column('download_url', sa.String(500), nullable=False), sa.Column('release_notes', sa.Text(), nullable=False), sa.Column('settlement_delay_seconds', sa.Integer(), nullable=False), sa.Column('scheduler_stale_seconds', sa.Integer(), nullable=False))
    if not op.get_bind().scalar(sa.text("SELECT id FROM platform_settings WHERE id = 1")):
        op.execute(sa.text("INSERT INTO platform_settings (id,claim_paused,pause_message,support_text,announcement,latest_version,download_url,release_notes,settlement_delay_seconds,scheduler_stale_seconds) VALUES (1,0,'订单领取暂时暂停，请稍后再试。','请联系为您开户的运营人员。','','1.0.0','','',300,60)"))
    _ensure_table('operational_alert', sa.Column('id',pk,primary_key=True,autoincrement=True),sa.Column('code',sa.String(64),nullable=False),sa.Column('message',sa.String(1000),nullable=False),sa.Column('opened_at',sa.DateTime(),nullable=False),sa.Column('acknowledged_at',sa.DateTime()),sa.Column('acknowledged_by',sa.BigInteger()),sa.Column('note',sa.String(500)),sa.Column('resolved_at',sa.DateTime()))
    _ensure_index('ix_operational_alert_code','operational_alert',['code'])
    _ensure_index('ix_operational_alert_resolved_at','operational_alert',['resolved_at'])
    _ensure_table('market_observation',sa.Column('id',pk,primary_key=True,autoincrement=True),sa.Column('kind',sa.String(32),nullable=False),sa.Column('created_at',sa.DateTime(),nullable=False))
    _ensure_index('ix_market_observation_kind','market_observation',['kind'])
    _ensure_index('ix_market_observation_created_at','market_observation',['created_at'])
    _ensure_table('notification_read',sa.Column('account_id',pk,sa.ForeignKey('login_account.id'),primary_key=True),sa.Column('read_at',sa.DateTime(),nullable=False))


def downgrade():
    op.drop_table('notification_read')
    op.drop_table('market_observation')
    op.drop_table('operational_alert')
    op.drop_table('platform_settings')
    with op.batch_alter_table('market_order') as batch:
        batch.drop_index('ix_market_order_batch_id')
        batch.drop_constraint('fk_market_generation_batch',type_='foreignkey')
        batch.drop_column('batch_id')
    op.drop_table('generation_batch')
