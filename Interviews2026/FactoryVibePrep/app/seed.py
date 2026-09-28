"""Fill the database with a named scenario.

    uv run python -m app.seed demo
    uv run python -m app.seed demo --reset

Scenario functions take a Session so tests can reuse them as fixtures.
"""

import argparse
from collections.abc import Callable

from sqlmodel import Session, SQLModel

from app.db import create_db_and_tables, engine
from app.models import Item


def demo(session: Session) -> None:
    session.add_all([Item(name="widget"), Item(name="gadget"), Item(name="gizmo")])
    session.commit()


SCENARIOS: dict[str, Callable[[Session], None]] = {
    "demo": demo,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scenario", choices=sorted(SCENARIOS))
    parser.add_argument("--reset", action="store_true", help="drop and recreate all tables first")
    args = parser.parse_args()

    create_db_and_tables()
    if args.reset:
        SQLModel.metadata.drop_all(engine)
        SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        SCENARIOS[args.scenario](session)
    print(f"Seeded '{args.scenario}' into {engine.url}")


if __name__ == "__main__":
    main()
