from datetime import datetime, time, timedelta, timezone
from enum import Enum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import NaiveDatetime, field_validator, model_validator
from sqlalchemy import Index, UniqueConstraint, text
from sqlmodel import Field, SQLModel

from app.scheduling import DEFAULT_INTERVAL_MINUTES


class ItemBase(SQLModel):
    name: str = Field(min_length=1, max_length=100)


class ItemTable(ItemBase, table=True):
    __tablename__ = "item"
    id: int | None = Field(default=None, primary_key=True)


class ItemCreate(ItemBase):
    pass


class ItemRead(ItemBase):
    id: int


# --- Restaurants -------------------------------------------------------------


class RestaurantBase(SQLModel):
    name: str = Field(min_length=1, max_length=100)
    timezone: str = Field(default="UTC", description="IANA name; all local times use it")
    slot_interval_minutes: int = Field(
        default=DEFAULT_INTERVAL_MINUTES,
        ge=5,
        le=120,
        description="spacing of bookable start times, counted from each opening time",
    )

    @property
    def slot_interval(self) -> timedelta:
        return timedelta(minutes=self.slot_interval_minutes)


class RestaurantTable(RestaurantBase, table=True):
    __tablename__ = "restaurant"
    id: int | None = Field(default=None, primary_key=True)


class RestaurantCreate(RestaurantBase):
    @field_validator("timezone")
    @classmethod
    def _valid_timezone(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"unknown timezone {v!r}") from None
        return v


class RestaurantRead(RestaurantBase):
    id: int


# --- Operating hours ---------------------------------------------------------


class OperatingHoursBase(SQLModel):
    weekday: int = Field(ge=0, le=6, description="0 = Monday … 6 = Sunday")
    open_time: time
    close_time: time


class OperatingHoursTable(OperatingHoursBase, table=True):
    __tablename__ = "operating_hours"
    id: int | None = Field(default=None, primary_key=True)
    restaurant_id: int = Field(foreign_key="restaurant.id", index=True)


class OperatingHoursIn(OperatingHoursBase):
    @model_validator(mode="after")
    def _open_before_close(self):
        if self.open_time >= self.close_time:
            raise ValueError("open_time must be before close_time (no overnight periods)")
        return self


# --- Dining tables -----------------------------------------------------------


class DiningTableBase(SQLModel):
    name: str = Field(min_length=1, max_length=50)
    seats: int = Field(ge=1, le=100)
    location: str = Field(default="main", min_length=1, max_length=50)


class DiningTableTable(DiningTableBase, table=True):
    __tablename__ = "dining_table"
    __table_args__ = (UniqueConstraint("restaurant_id", "name"),)
    id: int | None = Field(default=None, primary_key=True)
    restaurant_id: int = Field(foreign_key="restaurant.id", index=True)
    is_active: bool = True


class DiningTableCreate(DiningTableBase):
    pass


class DiningTableUpdate(SQLModel):
    seats: int | None = Field(default=None, ge=1, le=100)
    location: str | None = Field(default=None, min_length=1, max_length=50)
    is_active: bool | None = None


class DiningTableRead(DiningTableBase):
    id: int
    restaurant_id: int
    is_active: bool


# --- Reservations ------------------------------------------------------------


class ReservationStatus(str, Enum):
    reserved = "reserved"
    cancelled = "cancelled"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ReservationTable(SQLModel, table=True):
    __tablename__ = "reservation"
    # Partial backstop only: overlapping bookings with different starts are prevented by
    # the locked overlap check in the booking route.
    __table_args__ = (
        Index(
            "uq_reservation_active_slot",
            "table_id",
            "start_at",
            unique=True,
            sqlite_where=text("status = 'reserved'"),
            postgresql_where=text("status = 'reserved'"),
        ),
    )
    id: int | None = Field(default=None, primary_key=True)
    table_id: int = Field(foreign_key="dining_table.id", index=True)
    start_at: NaiveDatetime = Field(index=True, description="restaurant-local wall-clock time")
    end_at: NaiveDatetime
    party_size: int
    guest_name: str
    status: ReservationStatus = ReservationStatus.reserved
    created_at: datetime = Field(default_factory=_utcnow)


class ReservationCreate(SQLModel):
    start_at: datetime = Field(description="slot start; naive = restaurant-local time")
    party_size: int = Field(ge=1, le=100)
    guest_name: str = Field(min_length=1, max_length=100)
    location: str | None = Field(default=None, description="optional preferred location")


class ReservationRead(SQLModel):
    id: int
    table_id: int
    start_at: NaiveDatetime
    end_at: NaiveDatetime
    party_size: int
    guest_name: str
    status: ReservationStatus
    created_at: datetime


class SlotAvailability(SQLModel):
    start_at: NaiveDatetime
    end_at: NaiveDatetime
    tables: list[DiningTableRead] = Field(description="free tables that fit, best fit first")
