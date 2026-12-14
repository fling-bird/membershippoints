"""Member service management and scheduling health."""
from alembic import op
import sqlalchemy as sa
revision='b49d786acb21'
down_revision='a38c675fba10'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('announcement',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=True, autoincrement=True),
        sa.Column('title', sa.String(length=200), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('content', sa.Text(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('status', sa.String(length=20), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('pinned', sa.Boolean(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('starts_at', sa.DateTime(), nullable=True, primary_key=False, autoincrement='auto'),
        sa.Column('ends_at', sa.DateTime(), nullable=True, primary_key=False, autoincrement='auto'),
        sa.Column('revision', sa.Integer(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('created_by', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('created_at', sa.DateTime(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('updated_at', sa.DateTime(), nullable=False, primary_key=False, autoincrement='auto'),
    )
    op.create_index('ix_announcement_status', 'announcement', ['status'], unique=False)
    op.create_table('announcement_read',
        sa.Column('account_id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=True, autoincrement='auto'),
        sa.Column('announcement_id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=True, autoincrement='auto'),
        sa.Column('revision', sa.Integer(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('read_at', sa.DateTime(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.ForeignKeyConstraint(['announcement_id'], ['announcement.id']),
        sa.ForeignKeyConstraint(['account_id'], ['login_account.id']),
    )
    op.create_table('member_message',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=True, autoincrement=True),
        sa.Column('account_id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('event_key', sa.String(length=128), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('title', sa.String(length=200), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('content', sa.Text(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('points', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('task_id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True, primary_key=False, autoincrement='auto'),
        sa.Column('redemption_id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True, primary_key=False, autoincrement='auto'),
        sa.Column('created_at', sa.DateTime(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.ForeignKeyConstraint(['account_id'], ['login_account.id']),
        sa.UniqueConstraint('event_key'),
    )
    op.create_index('ix_member_message_account_id', 'member_message', ['account_id'], unique=False)
    op.create_index('ix_member_message_created_at', 'member_message', ['created_at'], unique=False)
    op.create_table('feedback',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=True, autoincrement=True),
        sa.Column('account_id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('category', sa.String(length=30), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('subject', sa.String(length=200), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('content', sa.Text(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('task_id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True, primary_key=False, autoincrement='auto'),
        sa.Column('redemption_id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True, primary_key=False, autoincrement='auto'),
        sa.Column('status', sa.String(length=20), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('assigned_to', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True, primary_key=False, autoincrement='auto'),
        sa.Column('revision', sa.Integer(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('created_at', sa.DateTime(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('updated_at', sa.DateTime(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.ForeignKeyConstraint(['account_id'], ['login_account.id']),
        sa.ForeignKeyConstraint(['assigned_to'], ['admin_user.id']),
    )
    op.create_index('ix_feedback_status', 'feedback', ['status'], unique=False)
    op.create_index('ix_feedback_account_id', 'feedback', ['account_id'], unique=False)
    op.create_table('feedback_reply',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=True, autoincrement=True),
        sa.Column('feedback_id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('actor_type', sa.String(length=20), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('actor_id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('content', sa.Text(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('created_at', sa.DateTime(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.ForeignKeyConstraint(['feedback_id'], ['feedback.id']),
    )
    op.create_index('ix_feedback_reply_feedback_id', 'feedback_reply', ['feedback_id'], unique=False)
    op.create_table('scheduler_heartbeat',
        sa.Column('name', sa.String(length=64), nullable=False, primary_key=True, autoincrement='auto'),
        sa.Column('succeeded_at', sa.DateTime(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('details', sa.JSON(), nullable=False, primary_key=False, autoincrement='auto'),
    )
    op.create_table('service_policy',
        sa.Column('id', sa.Integer(), nullable=False, primary_key=True, autoincrement=False),
        sa.Column('redemption_description', sa.Text(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('redemption_delivery', sa.Text(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('redemption_hours', sa.Integer(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('support_text', sa.Text(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('reminders_enabled', sa.Boolean(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('reminder_interval_seconds', sa.Integer(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('revision', sa.Integer(), nullable=False, primary_key=False, autoincrement='auto'),
    )
    op.create_table('client_release',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=True, autoincrement=True),
        sa.Column('version', sa.String(length=32), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('channel', sa.String(length=20), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('status', sa.String(length=20), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('download_url', sa.String(length=500), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('sha256', sa.String(length=64), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('notes', sa.Text(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('min_supported_version', sa.String(length=32), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('revision', sa.Integer(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('created_by', sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False, primary_key=False, autoincrement='auto'),
        sa.Column('created_at', sa.DateTime(), nullable=False, primary_key=False, autoincrement='auto'),
        sa.UniqueConstraint('version'),
    )
    op.create_index('ix_client_release_status', 'client_release', ['status'], unique=False)
    # Preserve the existing announcement as a published record.
    conn=op.get_bind()
    old=conn.execute(sa.text('SELECT announcement FROM platform_settings WHERE id=1')).scalar()
    if old and old.strip():
        conn.execute(sa.text("INSERT INTO announcement (title, content, status, pinned, revision, created_by, created_at, updated_at) VALUES (:title,:content,'PUBLISHED',1,1,0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"),dict(title='平台公告',content=old))

def downgrade():
    op.drop_table('client_release')
    op.drop_table('service_policy')
    op.drop_table('scheduler_heartbeat')
    op.drop_table('feedback_reply')
    op.drop_table('feedback')
    op.drop_table('member_message')
    op.drop_table('announcement_read')
    op.drop_table('announcement')
