from datetime import date, datetime, time, timedelta, timezone

import pytest

from app.scheduling import (
    is_bookable_slot,
    overlaps,
    periods_overlap,
    slots_for_day,
    slots_in_window,
    to_local,
)

FRI = date(2026, 10, 2)
M15 = timedelta(minutes=15)
H2 = timedelta(hours=2)
DINNER = [(time(17), time(23))]


def at(h: int, m: int = 0, day: date = FRI) -> datetime:
    return datetime.combine(day, time(h, m))


@pytest.mark.parametrize(
    "a,b,expected",
    [
        ((18, 20), (19, 21), True),
        ((18, 20), (17, 19), True),
        ((18, 20), (18, 20), True),
        ((18, 20), (20, 22), False),  # back to back
        ((18, 20), (16, 18), False),
    ],
)
def test_overlaps(a, b, expected):
    assert overlaps(at(a[0]), at(a[1]), at(b[0]), at(b[1])) is expected


def test_slots_15_minute_grid():
    slots = slots_for_day(FRI, DINNER, M15)
    assert slots[0] == at(17) and slots[1] == at(17, 15)
    assert slots[-1] == at(21)  # last start whose 2h booking ends by close
    assert len(slots) == 17


def test_slots_2_hour_grid_drops_partial_tail():
    assert slots_for_day(FRI, [(time(17), time(22))], H2) == [at(17), at(19)]


def test_slots_multiple_periods_and_too_short_period():
    periods = [(time(17), time(19)), (time(11), time(13)), (time(14), time(15))]
    assert slots_for_day(FRI, periods, H2) == [at(11), at(17)]


def test_slots_in_window_spans_days_and_skips_closed_days():
    hours = {FRI.weekday(): DINNER}  # only Fridays
    slots = slots_in_window(at(20, 30), at(21, 0, FRI + timedelta(days=7)), hours, H2)
    assert slots == [at(21), at(17, day=FRI + timedelta(days=7)), at(19, day=FRI + timedelta(days=7))]


@pytest.mark.parametrize(
    "start,ok",
    [(at(17), True), (at(17, 15), True), (at(17, 10), False), (at(21), True), (at(21, 15), False)],
)
def test_is_bookable_slot(start, ok):
    assert is_bookable_slot(start, {FRI.weekday(): DINNER}, M15) is ok


def test_periods_overlap():
    assert periods_overlap([(time(17), time(20)), (time(19), time(23))])
    assert not periods_overlap([(time(11), time(15)), (time(15), time(23))])


def test_to_local():
    aware = datetime(2026, 10, 2, 2, 0, tzinfo=timezone.utc)
    assert to_local(aware, "America/Los_Angeles") == datetime(2026, 10, 1, 19, 0)
    assert to_local(at(19), "America/Los_Angeles") == at(19)
