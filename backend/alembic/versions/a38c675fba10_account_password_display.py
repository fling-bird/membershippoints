"""Encrypted member credentials for audited admin display."""
from alembic import op
import sqlalchemy as sa
revision = 'a38c675fba10'
down_revision = 'f27b564efa09'
branch_labels = None
depends_on = None


def upgrade():
    columns = {column['name'] for column in sa.inspect(op.get_bind()).get_columns('login_account')}
    if 'password_encrypted' not in columns:
        op.add_column('login_account', sa.Column('password_encrypted', sa.Text(), nullable=True))
    # Existing hashes cannot be reversed. Never reset passwords during migration.


def downgrade():
    op.drop_column('login_account', 'password_encrypted')
