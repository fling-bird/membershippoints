import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import ratelimit
from app.database import Base


@pytest.fixture(autouse=True)
def isolated_login_limits(monkeypatch):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    from app.models import LoginRateCounter
    LoginRateCounter.__table__.create(engine)
    monkeypatch.setattr(ratelimit, '_counter', ratelimit._DatabaseCounter(sessionmaker(bind=engine)))
    yield
    engine.dispose()


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as session:
        from app.models import ServicePolicy
        session.add(ServicePolicy(id=1,redemption_description='测试兑换内容',redemption_delivery='测试人工交付'))
        session.commit()
        yield session
    Base.metadata.drop_all(engine)
