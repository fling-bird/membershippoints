import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text


@pytest.mark.parametrize("precreated", ["absent", "empty", "configured"])
def test_settings_migration_adopts_startup_table_without_reset(precreated):
    path = Path(__file__).parents[1] / "alembic/versions/b83f120ade05_global_task_settings.py"
    spec = importlib.util.spec_from_file_location("settings_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE points_plan (id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO points_plan VALUES (7)"))
        if precreated != "absent":
            connection.execute(text("CREATE TABLE task_settings (id INTEGER PRIMARY KEY, plan_id INTEGER REFERENCES points_plan(id), CHECK (id = 1))"))
        if precreated == "configured":
            connection.execute(text("INSERT INTO task_settings VALUES (1, 7)"))
        migration.op = Operations(MigrationContext.configure(connection))
        migration.upgrade()
        migration.upgrade()
        assert connection.execute(text("SELECT id, plan_id FROM task_settings")).all() == [(1, 7 if precreated == "configured" else None)]
    engine.dispose()
