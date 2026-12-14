import importlib.util
from pathlib import Path
import pytest
from sqlalchemy import create_engine, text, inspect
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models import Base


@pytest.mark.parametrize('state', ['old', 'startup_created', 'partial_column', 'already_complete'])
def test_operations_migration_recovers_without_resetting_data(state):
    engine=create_engine('sqlite://')
    path=Path(__file__).parents[1]/'alembic/versions/f27b564efa09_product_operations.py'
    spec=importlib.util.spec_from_file_location('product_migration',path)
    migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    with engine.begin() as db:
        db.execute(text('CREATE TABLE login_account (id INTEGER PRIMARY KEY)'))
        db.execute(text('CREATE TABLE market_order (id INTEGER PRIMARY KEY, points BIGINT NOT NULL)'))
        db.execute(text('INSERT INTO market_order VALUES (1, 321)'))
        if state in ('startup_created','partial_column','already_complete'):
            for name in ['generation_batch','platform_settings','operational_alert','market_observation','notification_read']:
                Base.metadata.tables[name].create(db)
        migration.op=Operations(MigrationContext.configure(db))
        if state=='partial_column':
            db.execute(text('ALTER TABLE market_order ADD COLUMN batch_id BIGINT'))
        if state=='already_complete':
            migration.upgrade()
            db.execute(text("UPDATE platform_settings SET announcement='keep this setting', claim_paused=1 WHERE id=1"))
        migration.upgrade()
        migration.upgrade()
        assert db.execute(text('SELECT id, points, batch_id FROM market_order')).one()==(1,321,None)
        assert db.scalar(text('SELECT COUNT(*) FROM platform_settings'))==1
        assert any(x['constrained_columns']==['batch_id'] for x in inspect(db).get_foreign_keys('market_order'))
        if state=='already_complete':
            assert db.execute(text('SELECT announcement, claim_paused FROM platform_settings')).one()==('keep this setting',1)
    engine.dispose()
