from test_api import make_client
from test_pool import session_headers
from test_member_services import write


def test_faq_publication_order_idempotence_and_revision():
    c = make_client()
    admin, users = session_headers(c)
    url = '/admin/services/faqs'
    body = dict(question='如何接单？', answer='进入订单市场选择订单。', sort_order=10)
    item = write(c, url, admin, body, key='faq-create-once').json()
    assert write(c, url, admin, body, key='faq-create-once').json()['id'] == item['id']
    assert c.get('/v1/workspace/help', headers=users[0]).json()['faq'] == []
    assert write(c, url, users[0], body).status_code == 403
    assert write(c, url, admin, body | {'question': '   '}).status_code == 422
    edit_url = f"{url}/{item['id']}"
    live = write(c, edit_url, admin, item | {'status': 'PUBLISHED'}, 'put').json()
    assert c.get('/v1/workspace/help', headers=users[0]).json()['faq'][0]['question'] == body['question']
    assert write(c, edit_url, admin, item, 'put').status_code == 409
    earlier = write(c, url, admin, body | {'question': '如何查看任务？', 'sort_order': 0, 'status': 'PUBLISHED'}).json()
    assert c.get('/v1/workspace/help', headers=users[0]).json()['faq'][0]['id'] == earlier['id']
    assert write(c, edit_url, admin, live | {'status': 'OFFLINE'}, 'put').status_code == 200
    assert len(c.get('/v1/workspace/help', headers=users[0]).json()['faq']) == 1


def test_faq_migration_round_trip():
    import importlib.util
    from pathlib import Path
    from sqlalchemy import create_engine, inspect
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path = Path(__file__).resolve().parents[1] / 'alembic/versions/e7a194bc0523_managed_faq.py'
    spec = importlib.util.spec_from_file_location('faq_migration', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with create_engine('sqlite://').begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade()
            assert inspect(connection).has_table('faq')
            assert {c['name'] for c in inspect(connection).get_columns('faq')} >= {'question', 'answer', 'status', 'revision', 'sort_order'}
            module.downgrade()
            assert not inspect(connection).has_table('faq')


def test_seed_original_faq_preserves_existing_content():
    import importlib.util
    from pathlib import Path
    from sqlalchemy import create_engine, select
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from app.models import FAQ
    path = Path(__file__).resolve().parents[1] / 'alembic/versions/f8b205cd1634_seed_original_faq.py'
    spec = importlib.util.spec_from_file_location('faq_seed', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with create_engine('sqlite://').begin() as connection:
        FAQ.__table__.create(connection)
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade()
            connection.execute(FAQ.__table__.update().where(FAQ.question == module.ENTRIES[0][0]).values(answer='运营修改的内容', status='OFFLINE'))
            module.upgrade()
            rows = connection.execute(select(FAQ.__table__).order_by(FAQ.sort_order)).mappings().all()
            assert len(rows) == 4
            assert rows[0]['answer'] == '运营修改的内容'
            assert rows[0]['status'] == 'OFFLINE'
            assert all(row['status'] == 'PUBLISHED' for row in rows[1:])
