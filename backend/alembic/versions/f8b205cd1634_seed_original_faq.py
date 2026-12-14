"""Import the four previously built-in help entries as editable published FAQs."""
from datetime import datetime
from alembic import op
import sqlalchemy as sa

revision = 'f8b205cd1634'
down_revision = 'e7a194bc0523'
branch_labels = None
depends_on = None

ENTRIES = [
    ('关闭客户端是否会暂停任务？', '不会。任务由服务端计时，到期后自动结算。'),
    ('到期后为什么还没有积分？', '任务到期会先释放接单名额，积分可能需要等待结算。长时间未入账请联系运营并提供任务编号。'),
    ('更换电脑如何登录？', '账号绑定单个设备，请联系运营解绑后在新设备登录。'),
    ('能否自动续接或取消已领取任务？', '需要主动选单领取。异常任务请联系运营处理。'),
]


def upgrade():
    connection = op.get_bind()
    faq = sa.table('faq', sa.column('question', sa.String), sa.column('answer', sa.Text),
                   sa.column('status', sa.String), sa.column('sort_order', sa.Integer),
                   sa.column('revision', sa.Integer), sa.column('created_by', sa.BigInteger),
                   sa.column('created_at', sa.DateTime), sa.column('updated_at', sa.DateTime))
    now = datetime.utcnow()
    for index, (question, answer) in enumerate(ENTRIES, 1):
        # Preserve existing edits and publication decisions; 0 denotes a system import.
        if connection.execute(sa.select(faq.c.question).where(faq.c.question == question)).first():
            continue
        connection.execute(faq.insert().values(question=question, answer=answer,
            status='PUBLISHED', sort_order=index * 10, revision=1,
            created_by=0, created_at=now, updated_at=now))


def downgrade():
    # Content may have been edited after import. Never delete operator-managed data.
    pass
