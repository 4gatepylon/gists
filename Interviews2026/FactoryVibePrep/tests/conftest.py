from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

from app import seed
from app.db import get_session, make_engine
from app.main import app
from app.scheduling import get_now


class Clock:
    """Frozen, settable replacement for app.scheduling.get_now."""

    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock():
    # Thursday 2026-10-01 12:00 UTC.
    return Clock(datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc))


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
def client(session, clock):
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_now] = clock
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def demo_client(session, client):
    seed.demo(session)
    return client
