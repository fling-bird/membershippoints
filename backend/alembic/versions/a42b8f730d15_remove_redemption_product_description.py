"""Remove unused marketplace product description."""
from alembic import op
import sqlalchemy as sa

revision = 'a42b8f730d15'
down_revision = 'a41d9e7c2b10'
branch_labels = None
depends_on = None


def upgrade():
    columns = {column['name'] for column in sa.inspect(op.get_bind()).get_columns('redemption_product')}
    if 'description' in columns:
        op.drop_column('redemption_product', 'description')


def downgrade():
    columns = {column['name'] for column in sa.inspect(op.get_bind()).get_columns('redemption_product')}
    if 'description' not in columns:
        op.add_column('redemption_product', sa.Column('description', sa.Text(), nullable=False, server_default=''))
