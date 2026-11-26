"""Fill the database with a named scenario.

    uv run python -m app.seed demo
    uv run python -m app.seed restaurant --reset

Scenario functions take a Session so tests can reuse them as fixtures.
"""

import argparse
from collections.abc import Callable
from datetime import time

from sqlmodel import Session, SQLModel

from app.db import create_db_and_tables, engine
from app.models import DiningTableTable, ItemTable, OperatingHoursTable, RestaurantTable


def demo(session: Session) -> None:
    session.add_all([ItemTable(name="widget"), ItemTable(name="gadget"), ItemTable(name="gizmo")])
    session.commit()


def restaurant(session: Session) -> None:
    """One restaurant: dinner 17:00–23:00 daily, weekend lunch 11:00–15:00, 15-min start grid."""
    r = RestaurantTable(name="Demo Bistro", timezone="America/Los_Angeles")
    session.add(r)
    session.flush()
    dinner = [(d, time(17), time(23)) for d in range(7)]
    weekend_lunch = [(d, time(11), time(15)) for d in (5, 6)]
    hours = [
        OperatingHoursTable(restaurant_id=r.id, weekday=d, open_time=open_t, close_time=close_t)
        for d, open_t, close_t in dinner + weekend_lunch
    ]
    tables = [
        DiningTableTable(restaurant_id=r.id, name=name, seats=seats, location=location)
        for name, seats, location in [
            ("T1", 2, "main"),
            ("T2", 2, "patio"),
            ("T3", 4, "main"),
            ("T4", 4, "patio"),
            ("T5", 6, "main"),
            ("T6", 8, "private"),
        ]
    ]
    session.add_all(hours + tables)
    session.commit()


SCENARIOS: dict[str, Callable[[Session], None]] = {
    "demo": demo,
    "restaurant": restaurant,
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
