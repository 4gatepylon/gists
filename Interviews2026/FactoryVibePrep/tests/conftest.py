import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

from app import seed
from app.db import get_session, make_engine
from app.main import app


@pytest.fixture
def engine():
    # StaticPool reuses one connection; otherwise each connection gets its own empty in-memory DB.
    engine = make_engine("sqlite://", poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def demo_client(session, client):
    seed.demo(session)
    return client
