"""Admin routes: restaurants, operating hours, and table inventory."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, delete, select

from app.db import get_session
from app.deps import future_reservations, get_restaurant, lock_restaurant
from app.models import (
    DiningTableCreate,
    DiningTableRead,
    DiningTableTable,
    DiningTableUpdate,
    OperatingHoursBase,
    OperatingHoursIn,
    OperatingHoursTable,
    RestaurantCreate,
    RestaurantRead,
    RestaurantTable,
)
from app.scheduling import Period, get_now, is_bookable_slot, periods_overlap, to_local

router = APIRouter(prefix="/restaurants", tags=["admin"])


@router.post("", response_model=RestaurantRead, status_code=status.HTTP_201_CREATED)
def create_restaurant(body: RestaurantCreate, session: Session = Depends(get_session)) -> RestaurantTable:
    restaurant = RestaurantTable.model_validate(body)
    session.add(restaurant)
    session.commit()
    session.refresh(restaurant)
    return restaurant


@router.get("", response_model=list[RestaurantRead])
def list_restaurants(session: Session = Depends(get_session)) -> list[RestaurantTable]:
    return list(session.exec(select(RestaurantTable)).all())


@router.get("/{restaurant_id}", response_model=RestaurantRead)
def read_restaurant(restaurant: RestaurantTable = Depends(get_restaurant)) -> RestaurantTable:
    return restaurant


# --- Operating hours ---------------------------------------------------------


@router.get("/{restaurant_id}/hours", response_model=list[OperatingHoursBase])
def get_hours(
    restaurant: RestaurantTable = Depends(get_restaurant), session: Session = Depends(get_session)
) -> list[OperatingHoursTable]:
    query = (
        select(OperatingHoursTable)
        .where(OperatingHoursTable.restaurant_id == restaurant.id)
        .order_by(OperatingHoursTable.weekday, OperatingHoursTable.open_time)
    )
    return list(session.exec(query).all())


@router.put("/{restaurant_id}/hours", response_model=list[OperatingHoursBase])
def replace_hours(
    body: list[OperatingHoursIn],
    restaurant: RestaurantTable = Depends(get_restaurant),
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
) -> list[OperatingHoursTable]:
    """Replace the whole weekly schedule. Rejected if it would orphan a future reservation."""
    new_hours: dict[int, list[Period]] = {}
    for h in body:
        new_hours.setdefault(h.weekday, []).append((h.open_time, h.close_time))
    if any(periods_overlap(p) for p in new_hours.values()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Periods overlap on the same weekday")

    lock_restaurant(session, restaurant.id)
    orphaned = [
        r.id
        for r in future_reservations(session, restaurant.id, to_local(now, restaurant.timezone))
        if not is_bookable_slot(r.start_at, new_hours, restaurant.slot_interval)
    ]
    if orphaned:
        session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"New hours would orphan future reservations: {orphaned}"
        )

    session.exec(delete(OperatingHoursTable).where(OperatingHoursTable.restaurant_id == restaurant.id))
    rows = [OperatingHoursTable(restaurant_id=restaurant.id, **h.model_dump()) for h in body]
    session.add_all(rows)
    session.commit()
    return get_hours(restaurant, session)


# --- Tables ------------------------------------------------------------------


@router.post(
    "/{restaurant_id}/tables", response_model=DiningTableRead, status_code=status.HTTP_201_CREATED
)
def create_table(
    body: DiningTableCreate,
    restaurant: RestaurantTable = Depends(get_restaurant),
    session: Session = Depends(get_session),
) -> DiningTableTable:
    table = DiningTableTable(restaurant_id=restaurant.id, **body.model_dump())
    session.add(table)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Table {body.name!r} already exists") from None
    session.refresh(table)
    return table


@router.get("/{restaurant_id}/tables", response_model=list[DiningTableRead])
def list_tables(
    restaurant: RestaurantTable = Depends(get_restaurant), session: Session = Depends(get_session)
) -> list[DiningTableTable]:
    query = (
        select(DiningTableTable)
        .where(DiningTableTable.restaurant_id == restaurant.id)
        .order_by(DiningTableTable.id)
    )
    return list(session.exec(query).all())


@router.patch("/{restaurant_id}/tables/{table_id}", response_model=DiningTableRead)
def update_table(
    table_id: int,
    body: DiningTableUpdate,
    restaurant: RestaurantTable = Depends(get_restaurant),
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
) -> DiningTableTable:
    """Tables are deactivated rather than deleted so reservation history stays intact."""
    lock_restaurant(session, restaurant.id)
    table = session.get(DiningTableTable, table_id)
    if table is None or table.restaurant_id != restaurant.id:
        session.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Table not found")

    upcoming = future_reservations(
        session, restaurant.id, to_local(now, restaurant.timezone), table_id=table.id
    )
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    blocked = []
    if changes.get("is_active") is False:
        blocked = [r.id for r in upcoming]
    elif "seats" in changes:
        blocked = [r.id for r in upcoming if r.party_size > changes["seats"]]
    if blocked:
        session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Change conflicts with future reservations: {blocked}"
        )

    table.sqlmodel_update(changes)
    session.add(table)
    session.commit()
    session.refresh(table)
    return table
