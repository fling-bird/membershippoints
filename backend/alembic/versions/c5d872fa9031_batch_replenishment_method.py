"""Record replenishment method for new batches; preserve historical unknowns."""
from alembic import op
import sqlalchemy as sa

revision = 'c5d872fa9031'
down_revision = 'b49d786acb21'
branch_labels = None
depends_on = None


def upgrade():
    columns = {column['name'] for column in sa.inspect(op.get_bind()).get_columns('generation_batch')}
    if 'replenishment_method' not in columns:
        op.add_column('generation_batch', sa.Column('replenishment_method', sa.String(16), nullable=True))


def downgrade():
    op.drop_column('generation_batch', 'replenishment_method')
