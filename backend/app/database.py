from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
# Queue claims rely on explicit account/order locks. READ COMMITTED avoids
# empty-range gap locks blocking unrelated accounts' task inserts on MySQL.
isolation = {"isolation_level": "READ COMMITTED"} if settings.database_url.startswith("mysql") else {}
engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=connect_args, **isolation)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
