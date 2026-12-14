from test_api import make_client


def test_edit_user_invalidates_session_and_status_can_be_restored():
    client = make_client()
    from app.database import get_db
    from app.models import Role
    from app.permissions import ROLE_DEFINITIONS
    gen = client.app.dependency_overrides[get_db](); db = next(gen)
    try:
        db.add(Role(code='AUDITOR', name='审计员', permissions=ROLE_DEFINITIONS['AUDITOR']['permissions']))
        db.commit()
    finally:
        gen.close()
    session = client.post('/admin/auth/login', json={'username': 'admin', 'password': 'StrongPassword123'}).json()
    headers = {'Authorization': f"Bearer {session['access_token']}"}
    roles = client.get('/admin/roles', headers=headers).json()['items']
    assert roles
    created = client.post('/admin/admins', headers=headers, json={'username': 'editor', 'password': 'EditorPassword123', 'role_code': 'SUPER_ADMIN'})
    assert created.status_code == 200
    uid = created.json()['id']
    old = client.post('/admin/auth/login', json={'username': 'editor', 'password': 'EditorPassword123'}).json()
    old_headers = {'Authorization': f"Bearer {old['access_token']}"}
    assert client.patch(f'/admin/admins/{uid}', headers=headers, json={'username': 'renamed', 'role_code': 'AUDITOR'}).status_code == 200
    assert client.get('/admin/me', headers=old_headers).status_code == 401
    assert client.post('/admin/auth/login', json={'username': 'renamed', 'password': 'EditorPassword123'}).status_code == 200
    assert client.patch(f'/admin/admins/{uid}', headers=headers, json={'username': 'admin', 'role_code': 'AUDITOR'}).status_code == 409
    assert client.patch(f'/admin/admins/{uid}', headers=headers, json={'username': 'renamed', 'role_code': 'AUDITOR', 'password': 'NewPassword123'}).status_code == 200
    assert client.post('/admin/auth/login', json={'username': 'renamed', 'password': 'NewPassword123'}).status_code == 200
    for active in [False, True]:
        assert client.patch(f'/admin/admins/{uid}/status', headers=headers, json={'is_active': active}).status_code == 200
        response = client.post('/admin/auth/login', json={'username': 'renamed', 'password': 'NewPassword123'})
        assert (response.status_code == 200) == active
    current = client.get('/admin/me', headers=headers).json()
    assert client.patch(f"/admin/admins/{current['id']}", headers=headers, json={'username': 'admin', 'role_code': 'AUDITOR'}).status_code == 409
    assert client.patch(f"/admin/admins/{current['id']}/status", headers=headers, json={'is_active': False}).status_code == 409
    auditor = client.post('/admin/auth/login', json={'username': 'renamed', 'password': 'NewPassword123'}).json()
    assert client.patch(f'/admin/admins/{uid}', headers={'Authorization': f"Bearer {auditor['access_token']}"}, json={'username': 'renamed', 'role_code': 'SUPER_ADMIN'}).status_code == 403
