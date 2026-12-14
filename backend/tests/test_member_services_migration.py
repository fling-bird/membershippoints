import importlib.util
from pathlib import Path
from sqlalchemy import create_engine,text,inspect
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_member_services_migration_preserves_announcement_and_existing_accounts():
    engine=create_engine('sqlite://')
    path=Path(__file__).parents[1]/'alembic/versions/b49d786acb21_member_services.py'
    spec=importlib.util.spec_from_file_location('member_migration',path);migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    with engine.begin() as db:
        db.execute(text('CREATE TABLE login_account (id INTEGER PRIMARY KEY, username TEXT)'))
        db.execute(text("INSERT INTO login_account VALUES (7,'keep-account')"))
        db.execute(text('CREATE TABLE admin_user (id INTEGER PRIMARY KEY)'))
        db.execute(text('CREATE TABLE platform_settings (id INTEGER PRIMARY KEY, announcement TEXT)'))
        db.execute(text("INSERT INTO platform_settings VALUES (1,'已有公告需要保留')"))
        migration.op=Operations(MigrationContext.configure(db));migration.upgrade()
        assert db.execute(text('SELECT content,status FROM announcement')).one()==('已有公告需要保留','PUBLISHED')
        assert db.execute(text('SELECT username FROM login_account WHERE id=7')).scalar()=='keep-account'
        assert set(['feedback','member_message','client_release','scheduler_heartbeat'])<=set(inspect(db).get_table_names())
