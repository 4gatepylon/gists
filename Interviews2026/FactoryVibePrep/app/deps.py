"""Shared FastAPI dependencies and DB helpers for restaurant routes."""

from datetime import datetime

from fastapi import Depends, HTTPException, status
from sqlmodel import Session, select, update

from app.db import get_session
from app.models import (
    DiningTableTable,
    OperatingHoursTable,
    ReservationStatus,
    ReservationTable,
    RestaurantTable,
)
from app.scheduling import Period


def get_restaurant(restaurant_id: int, session: Session = Depends(get_session)) -> RestaurantTable:
    restaurant = session.get(RestaurantTable, restaurant_id)
    if restaurant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Restaurant not found")
    return restaurant


def lock_restaurant(session: Session, restaurant_id: int) -> None:
    """Serialize writes that must check-then-act for one restaurant.

    A no-op UPDATE takes SQLite's database write lock (and a row lock on Postgres)
    for the rest of the transaction, so concurrent bookings queue instead of racing.
    It must run before the reads it protects.
    """
    session.exec(
        update(RestaurantTable).where(RestaurantTable.id == restaurant_id).values(name=RestaurantTable.name)
    )


def hours_by_weekday(session: Session, restaurant_id: int) -> dict[int, list[Period]]:
    rows = session.exec(
        select(OperatingHoursTable).where(OperatingHoursTable.restaurant_id == restaurant_id)
    ).all()
    hours: dict[int, list[Period]] = {}
    for h in rows:
        hours.setdefault(h.weekday, []).append((h.open_time, h.close_time))
    return hours


def future_reservations(
    session: Session, restaurant_id: int, after: datetime, table_id: int | None = None
) -> list[ReservationTable]:
    query = (
        select(ReservationTable)
        .join(DiningTableTable)
        .where(
            DiningTableTable.restaurant_id == restaurant_id,
            ReservationTable.status == ReservationStatus.reserved,
            ReservationTable.start_at > after,
        )
    )
    if table_id is not None:
        query = query.where(ReservationTable.table_id == table_id)
    return list(session.exec(query).all())
