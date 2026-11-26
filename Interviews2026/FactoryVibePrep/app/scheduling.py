"""Pure scheduling rules. No HTTP or DB here, so everything is unit-testable."""

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone
from itertools import pairwise
from zoneinfo import ZoneInfo

DURATION = timedelta(hours=2)
DEFAULT_INTERVAL_MINUTES = 15
MAX_SEARCH_WINDOW = timedelta(days=31)

Period = tuple[time, time]


def get_now() -> datetime:
    """Current UTC time. A FastAPI dependency so tests can freeze the clock."""
    return datetime.now(timezone.utc)


def to_local(dt: datetime, tz: str) -> datetime:
    """Naive restaurant-local datetime. Naive input is assumed to already be local."""
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(ZoneInfo(tz)).replace(tzinfo=None)


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """Half-open intervals: back-to-back bookings do not overlap."""
    return a_start < b_end and b_start < a_end


def periods_overlap(periods: Iterable[Period]) -> bool:
    return any(prev[1] > cur[0] for prev, cur in pairwise(sorted(periods)))


def slots_for_day(day: date, periods: Iterable[Period], interval: timedelta) -> list[datetime]:
    """Slot starts on an `interval` grid from each opening time, while the full booking fits before close."""
    slots = []
    for open_t, close_t in sorted(periods):
        start, close = datetime.combine(day, open_t), datetime.combine(day, close_t)
        while start + DURATION <= close:
            slots.append(start)
            start += interval
    return slots


def slots_in_window(
    start: datetime,
    end: datetime,
    hours_by_weekday: dict[int, list[Period]],
    interval: timedelta,
) -> list[datetime]:
    """Slot starts whose full booking lies within [start, end]."""
    slots = []
    day = start.date()
    while day <= end.date():
        for s in slots_for_day(day, hours_by_weekday.get(day.weekday(), []), interval):
            if s >= start and s + DURATION <= end:
                slots.append(s)
        day += timedelta(days=1)
    return slots


def is_bookable_slot(
    start: datetime, hours_by_weekday: dict[int, list[Period]], interval: timedelta
) -> bool:
    periods = hours_by_weekday.get(start.weekday(), [])
    return start in slots_for_day(start.date(), periods, interval)
