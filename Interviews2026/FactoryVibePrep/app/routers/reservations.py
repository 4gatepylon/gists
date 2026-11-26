"""Guest-facing routes: search availability, book, look up, and cancel."""

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.db import get_session
from app.deps import get_restaurant, hours_by_weekday, lock_restaurant
from app.models import (
    DiningTableTable,
    ReservationCreate,
    ReservationRead,
    ReservationStatus,
    ReservationTable,
    RestaurantTable,
    SlotAvailability,
)
from app.scheduling import (
    DURATION,
    MAX_SEARCH_WINDOW,
    get_now,
    is_bookable_slot,
    overlaps,
    slots_in_window,
    to_local,
)

router = APIRouter(prefix="/restaurants/{restaurant_id}", tags=["reservations"])


def fitting_tables(
    session: Session, restaurant_id: int, party_size: int, location: str | None
) -> list[DiningTableTable]:
    """Active tables that seat the party, best fit (fewest seats) first."""
    query = select(DiningTableTable).where(
        DiningTableTable.restaurant_id == restaurant_id,
        DiningTableTable.is_active == True,  # noqa: E712
        DiningTableTable.seats >= party_size,
    )
    if location is not None:
        query = query.where(DiningTableTable.location == location)
    return list(session.exec(query.order_by(DiningTableTable.seats, DiningTableTable.id)).all())


def active_reservations(
    session: Session, table_ids: list[int], start: datetime, end: datetime
) -> list[ReservationTable]:
    """Active reservations on these tables that overlap [start, end)."""
    query = select(ReservationTable).where(
        col(ReservationTable.table_id).in_(table_ids),
        ReservationTable.status == ReservationStatus.reserved,
        ReservationTable.start_at < end,
        ReservationTable.end_at > start,
    )
    return list(session.exec(query).all())


@router.get("/availability", response_model=list[SlotAvailability])
def search_availability(
    start: datetime,
    end: datetime,
    party_size: int = Query(ge=1, le=100),
    location: str | None = None,
    restaurant: RestaurantTable = Depends(get_restaurant),
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
) -> list[SlotAvailability]:
    """Bookable start times whose 2h booking fits inside [start, end] with a free table that fits."""
    start, end = to_local(start, restaurant.timezone), to_local(end, restaurant.timezone)
    if end <= start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "end must be after start")
    if end - start > MAX_SEARCH_WINDOW:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Window may not exceed {MAX_SEARCH_WINDOW.days} days"
        )

    start = max(start, to_local(now, restaurant.timezone))
    hours = hours_by_weekday(session, restaurant.id)
    slots = slots_in_window(start, end, hours, restaurant.slot_interval)
    tables = fitting_tables(session, restaurant.id, party_size, location)
    if not slots or not tables:
        return []

    busy: dict[int, list[ReservationTable]] = {}
    for r in active_reservations(session, [t.id for t in tables], slots[0], slots[-1] + DURATION):
        busy.setdefault(r.table_id, []).append(r)

    result = []
    for s in slots:
        free = [
            t
            for t in tables
            if not any(overlaps(s, s + DURATION, r.start_at, r.end_at) for r in busy.get(t.id, []))
        ]
        if free:
            result.append(SlotAvailability(start_at=s, end_at=s + DURATION, tables=free))
    return result


@router.post("/reservations", response_model=ReservationRead, status_code=status.HTTP_201_CREATED)
def book(
    body: ReservationCreate,
    restaurant: RestaurantTable = Depends(get_restaurant),
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
) -> ReservationTable:
    """Book the best-fit free table for a slot. The server picks the table."""
    start = to_local(body.start_at, restaurant.timezone)
    if start <= to_local(now, restaurant.timezone):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "start_at is in the past")
    end = start + DURATION

    lock_restaurant(session, restaurant.id)
    hours = hours_by_weekday(session, restaurant.id)
    if not is_bookable_slot(start, hours, restaurant.slot_interval):
        session.rollback()
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "start_at is not a bookable slot; use /availability to find slot starts",
        )

    tables = fitting_tables(session, restaurant.id, body.party_size, body.location)
    busy_ids = {r.table_id for r in active_reservations(session, [t.id for t in tables], start, end)}
    free = [t for t in tables if t.id not in busy_ids]
    if not free:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "No table available for that slot and party size")

    reservation = ReservationTable(
        table_id=free[0].id,
        start_at=start,
        end_at=end,
        party_size=body.party_size,
        guest_name=body.guest_name,
    )
    session.add(reservation)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Table was just booked; please retry") from None
    session.refresh(reservation)
    return reservation


def get_reservation(
    reservation_id: int,
    restaurant: RestaurantTable = Depends(get_restaurant),
    session: Session = Depends(get_session),
) -> ReservationTable:
    query = (
        select(ReservationTable)
        .join(DiningTableTable)
        .where(ReservationTable.id == reservation_id, DiningTableTable.restaurant_id == restaurant.id)
    )
    reservation = session.exec(query).first()
    if reservation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reservation not found")
    return reservation


@router.get("/reservations", response_model=list[ReservationRead])
def list_reservations(
    day: date | None = Query(default=None, alias="date"),
    reservation_status: ReservationStatus | None = Query(default=None, alias="status"),
    restaurant: RestaurantTable = Depends(get_restaurant),
    session: Session = Depends(get_session),
) -> list[ReservationTable]:
    query = (
        select(ReservationTable)
        .join(DiningTableTable)
        .where(DiningTableTable.restaurant_id == restaurant.id)
    )
    if day is not None:
        midnight = datetime.combine(day, datetime.min.time())
        query = query.where(
            ReservationTable.start_at >= midnight, ReservationTable.start_at < midnight + timedelta(days=1)
        )
    if reservation_status is not None:
        query = query.where(ReservationTable.status == reservation_status)
    return list(session.exec(query.order_by(ReservationTable.start_at, ReservationTable.id)).all())


@router.get("/reservations/{reservation_id}", response_model=ReservationRead)
def read_reservation(reservation: ReservationTable = Depends(get_reservation)) -> ReservationTable:
    return reservation


@router.post("/reservations/{reservation_id}/cancel", response_model=ReservationRead)
def cancel(
    reservation: ReservationTable = Depends(get_reservation),
    restaurant: RestaurantTable = Depends(get_restaurant),
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
) -> ReservationTable:
    """Soft cancel. Idempotent: cancelling twice returns the same cancelled reservation."""
    if reservation.status == ReservationStatus.cancelled:
        return reservation
    if reservation.start_at <= to_local(now, restaurant.timezone):
        raise HTTPException(status.HTTP_409_CONFLICT, "Reservation has already started")
    reservation.status = ReservationStatus.cancelled
    session.add(reservation)
    session.commit()
    session.refresh(reservation)
    return reservation
