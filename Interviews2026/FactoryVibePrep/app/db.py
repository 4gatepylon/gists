import os
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

# Anchored to the project root so the DB location doesn't depend on the cwd.
ARTIFACTS_DIR = Path(__file__).resolve().parent.parent / ".artifacts"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{ARTIFACTS_DIR / 'app.db'}")


def make_engine(url: str = DATABASE_URL, **kwargs):
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args, **kwargs)
    if url.startswith("sqlite"):
        # SQLite ignores foreign keys unless enabled per connection.
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

    return engine


engine = make_engine()


def create_db_and_tables() -> None:
    ARTIFACTS_DIR.mkdir(exist_ok=True)
    SQLModel.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
