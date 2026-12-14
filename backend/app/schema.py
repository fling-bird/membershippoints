"""Fail fast with actionable migration guidance, before startup ORM queries."""
from sqlalchemy import inspect
from .database import Base


def verify_schema(engine):
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    missing = []
    for table in Base.metadata.sorted_tables:
        if table.name not in tables:
            missing.append(table.name)
            continue
        columns = {column['name'] for column in inspector.get_columns(table.name)}
        missing.extend(f'{table.name}.{column.name}' for column in table.columns if column.name not in columns)
    if missing:
        raise RuntimeError('数据库结构尚未升级，缺少：' + ', '.join(missing[:8]) + '。请在 backend 目录执行 python -m alembic upgrade head，再重启 API、Worker 和 Beat。AUTO_CREATE_SCHEMA 不会更新已有表。')
