import importlib.util
from pathlib import Path
from sqlalchemy import select, create_engine, text
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models import LoginAccount, AdminUser, Role, AuditLog
from app.security import decrypt_account_password, verify_password, hash_password
from test_workspace_operations import setup, session


def test_password_display_tracks_creation_reset_and_member_change():
    client, admin, users, _ = setup()
    accounts=client.get('/admin/accounts',headers=admin).json()['items']
    account_id=accounts[0]['id']
    assert accounts[0]['password_recorded'] is True
    assert 'password_encrypted' not in accounts[0] and 'password' not in accounts[0]
    password=client.post(f'/admin/accounts/{account_id}/password/reveal',headers=admin).json()['password']
    with session(client) as db:
        account=db.get(LoginAccount,account_id)
        assert verify_password(password,account.password_hash)
        assert account.password_encrypted != password
    changed=' NewPassword with spaces '
    result=client.post('/v1/workspace/password',headers=users[0],json={'current_password':password,'new_password':changed})
    assert result.status_code==200,result.text
    assert client.post(f'/admin/accounts/{account_id}/password/reveal',headers=admin).json()['password']==changed
    reset=client.post(f'/admin/accounts/{account_id}/reset-password',headers=admin,json={}).json()['temporary_password']
    assert client.post(f'/admin/accounts/{account_id}/password/reveal',headers=admin).json()['password']==reset
    response=client.post('/admin/accounts/batch',headers=admin,json={'ids':[account_id],'action':'reset_password'})
    fresh=response.json()['credentials'][0]['initial_password']
    assert client.post(f'/admin/accounts/{account_id}/password/reveal',headers=admin).json()['password']==fresh
    with session(client) as db:
        logs=list(db.scalars(select(AuditLog).where(AuditLog.action=='ACCOUNT_PASSWORD_VIEWED')))
        assert len(logs)==4
        assert all(x.details is None for x in logs)


def test_legacy_password_unavailable_and_read_only_role_cannot_reveal():
    client,admin,_,_=setup()
    with session(client) as db:
        account=db.scalar(select(LoginAccount).order_by(LoginAccount.id));account_id=account.id
        original_hash=account.password_hash;account.password_encrypted=None
        role=Role(code='VIEWER',name='只读',permissions=['account:read']);db.add(role);db.flush()
        db.add(AdminUser(username='viewer',password_hash=hash_password('ViewerPassword123'),role_id=role.id));db.commit()
    assert client.post(f'/admin/accounts/{account_id}/password/reveal',headers=admin).status_code==409
    login=client.post('/admin/auth/login',json={'username':'viewer','password':'ViewerPassword123'}).json()
    viewer={'Authorization':f"Bearer {login['access_token']}"}
    assert client.post(f'/admin/accounts/{account_id}/password/reveal',headers=viewer).status_code==403
    with session(client) as db:assert db.get(LoginAccount,account_id).password_hash==original_hash


def test_password_column_migration_is_repeatable_and_preserves_existing_hashes():
    path=Path(__file__).parents[1]/'alembic/versions/a38c675fba10_account_password_display.py'
    spec=importlib.util.spec_from_file_location('password_migration',path);migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    engine=create_engine('sqlite://')
    with engine.begin() as db:
        db.execute(text('CREATE TABLE login_account (id INTEGER PRIMARY KEY, password_hash TEXT NOT NULL)'))
        db.execute(text("INSERT INTO login_account VALUES (1,'existing-hash')"))
        migration.op=Operations(MigrationContext.configure(db));migration.upgrade();migration.upgrade()
        assert db.execute(text('SELECT password_hash,password_encrypted FROM login_account')).one()==('existing-hash',None)
