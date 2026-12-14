"""Backend-managed frequently asked questions."""
from alembic import op
import sqlalchemy as sa
revision = 'e7a194bc0523'
down_revision = 'd6e983ab0142'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('faq',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), primary_key=True, autoincrement=True),
        sa.Column('question', sa.String(200), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('sort_order', sa.Integer(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False))
    op.create_index('ix_faq_status', 'faq', ['status'])


def downgrade():
    op.drop_table('faq')
