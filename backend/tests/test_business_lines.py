from test_api import make_client


def setup():
    client = make_client()
    from app.database import get_db
    from app.models import Role
    gen = client.app.dependency_overrides[get_db]()
    db = next(gen)
    db.add(Role(code='OPERATOR', name='运营', permissions=['dashboard:read']))
    db.commit()
    gen.close()
    token = client.post('/admin/auth/login', json={'username': 'admin', 'password': 'StrongPassword123'}).json()['access_token']
    return client, {'Authorization': f'Bearer {token}'}


def test_hierarchy_limits_assignments_and_deletion_guards():
    c, h = setup()
    base = '/admin/business-lines'
    created = c.post(base, headers=h, json={'name': '业务 A', 'leader_name': '一级甲'})
    assert created.status_code == 200
    line_id = created.json()['id']
    line = c.get(base, headers=h).json()['items'][0]
    root = line['leaders'][0]['id']
    path = f'{base}/{line_id}'
    children = []
    for i in range(3):
        r = c.post(path + '/leaders', headers=h, json={'name': f'二级{i}', 'parent_id': root})
        assert r.status_code == 200
        children.append(r.json()['id'])
    third = c.post(path + '/leaders', headers=h, json={'name': '三级甲', 'parent_id': children[0]}).json()['id']
    assert c.post(path + '/leaders', headers=h, json={'name': '第四级', 'parent_id': third}).status_code == 422
    assert c.delete(path + f'/leaders/{root}', headers=h).status_code == 409
    assert c.delete(path + f'/leaders/{children[0]}', headers=h).status_code == 409
    other = c.post(base, headers=h, json={'name': '业务 B', 'leader_name': '一级乙'}).json()['id']
    assert c.post(f'{base}/{other}/leaders', headers=h, json={'name': '跨线', 'parent_id': root}).status_code == 422
    payload = {'username': 'business_user', 'password': 'StrongPassword123', 'role_code': 'OPERATOR',
               'business_line_id': line_id, 'business_leader_id': third}
    bad = {**payload, 'business_line_id': other}
    assert c.post('/admin/admins', headers=h, json=bad).status_code == 422
    assert c.post('/admin/admins', headers=h, json={**payload, 'business_line_id': None}).status_code == 422
    user = c.post('/admin/admins', headers=h, json=payload)
    assert user.status_code == 200
    uid = user.json()['id']
    assert c.delete(path, headers=h).status_code == 409
    assert c.delete(path + f'/leaders/{third}', headers=h).status_code == 409
    # Name changes preserve user linkage.
    assert c.patch(path + f'/leaders/{third}', headers=h, json={'name': '三级新名'}).status_code == 200
    assert c.patch(f'/admin/admins/{uid}', headers=h, json={'username': 'business_user', 'role_code': 'OPERATOR'}).status_code == 200
    user = next(x for x in c.get('/admin/admins', headers=h).json()['items'] if x['id'] == uid)
    assert user['business_line_id'] == line_id and user['business_leader_name'] == '三级新名'
    assert c.patch(f'/admin/admins/{uid}', headers=h, json={'username': 'business_user', 'role_code': 'OPERATOR', 'business_line_id': None}).status_code == 200
    assert c.delete(path, headers=h).status_code == 200
    assert c.get(base, headers=h).json()['items'][0]['id'] == other


def test_optional_assignment_names_and_permissions():
    c, h = setup()
    base = '/admin/business-lines'
    assert c.post(base, headers=h, json={'name':' ', 'leader_name':'甲'}).status_code == 422
    assert c.post(base, headers=h, json={'name':'业务', 'leader_name':' '}).status_code == 422
    assert c.post(base, headers=h, json={'name':'业务', 'leader_name':'甲'}).status_code == 200
    assert c.post(base, headers=h, json={'name':'业务', 'leader_name':'乙'}).status_code == 409
    payload = {'username':'optional_user','password':'StrongPassword123','role_code':'OPERATOR'}
    assert c.post('/admin/admins', headers=h, json=payload).status_code == 200
    token = c.post('/admin/auth/login', json={'username':payload['username'],'password':payload['password']}).json()['access_token']
    unauthorized = {'Authorization': f'Bearer {token}'}
    assert c.get(base, headers=unauthorized).status_code == 403
    assert c.post(base, headers=unauthorized, json={'name':'越权业务','leader_name':'甲'}).status_code == 403


def test_business_migration_keeps_existing_users():
    import importlib.util
    from pathlib import Path
    from sqlalchemy import create_engine, inspect, text
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path = Path(__file__).resolve().parents[1] / 'alembic/versions/c1e538fa4967_business_lines.py'
    spec = importlib.util.spec_from_file_location('business_migration', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with create_engine('sqlite://').begin() as connection:
        connection.execute(text('CREATE TABLE admin_user (id INTEGER PRIMARY KEY, username VARCHAR(64))'))
        connection.execute(text("INSERT INTO admin_user VALUES (1, 'existing')"))
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade()
            assert inspect(connection).has_table('business_leader')
            assert connection.execute(text('SELECT username, business_line_id, business_leader_id FROM admin_user')).one() == ('existing', None, None)
            module.downgrade()
            assert not inspect(connection).has_table('business_line')
            assert connection.execute(text('SELECT username FROM admin_user')).scalar_one() == 'existing'
