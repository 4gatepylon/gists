from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel

from app.db import get_session, make_engine
from app.main import app
from app.scheduling import get_now

DAY = "2026-10-02"  # Friday; the frozen clock is Thursday 2026-10-01 12:00 UTC
EVERY_DAY_DINNER = [{"weekday": d, "open_time": "17:00", "close_time": "23:00"} for d in range(7)]
TABLES = [  # created in this order, so ids are 1..4
    {"name": "A2", "seats": 2, "location": "main"},
    {"name": "B2", "seats": 2, "location": "patio"},
    {"name": "C4", "seats": 4, "location": "patio"},
    {"name": "D8", "seats": 8, "location": "main"},
]


def setup_restaurant(client: TestClient) -> str:
    rid = client.post("/restaurants", json={"name": "Test", "timezone": "UTC"}).json()["id"]
    assert client.put(f"/restaurants/{rid}/hours", json=EVERY_DAY_DINNER).status_code == 200
    for t in TABLES:
        assert client.post(f"/restaurants/{rid}/tables", json=t).status_code == 201
    return f"/restaurants/{rid}"


@pytest.fixture
def base(client) -> str:
    return setup_restaurant(client)


def book(client, base, hhmm="19:00", party=2, day=DAY, **extra):
    body = {"start_at": f"{day}T{hhmm}:00", "party_size": party, "guest_name": "Ada", **extra}
    return client.post(f"{base}/reservations", json=body)


def table_name(client, base, reservation) -> str:
    tables = {t["id"]: t["name"] for t in client.get(f"{base}/tables").json()}
    return tables[reservation["table_id"]]


# --- Booking -----------------------------------------------------------------


def test_book_returns_two_hour_reservation(client, base):
    r = book(client, base, "19:15")
    assert r.status_code == 201
    body = r.json()
    assert body["start_at"] == f"{DAY}T19:15:00"
    assert body["end_at"] == f"{DAY}T21:15:00"
    assert body["status"] == "reserved"


def test_best_fit_smallest_table_then_lowest_id(client, base):
    names = [table_name(client, base, book(client, base, party=2).json()) for _ in range(4)]
    assert names == ["A2", "B2", "C4", "D8"]
    assert book(client, base, party=2).status_code == 409


def test_party_of_three_skips_two_tops(client, base):
    assert table_name(client, base, book(client, base, party=3).json()) == "C4"


def test_party_larger_than_any_table(client, base):
    assert book(client, base, party=9).status_code == 409


def test_overlapping_starts_on_15_minute_grid(client, base):
    first = book(client, base, "19:00").json()
    overlapping = book(client, base, "20:45").json()
    back_to_back = book(client, base, "21:00").json()
    assert table_name(client, base, first) == "A2"
    assert table_name(client, base, overlapping) == "B2"
    assert table_name(client, base, back_to_back) == "A2"


def test_location_preference(client, base):
    assert table_name(client, base, book(client, base, location="patio").json()) == "B2"
    assert book(client, base, location="rooftop").status_code == 409


@pytest.mark.parametrize(
    "hhmm,party,day,code",
    [
        ("19:10", 2, DAY, 422),  # off the 15-minute grid
        ("21:15", 2, DAY, 422),  # would end after close
        ("12:00", 2, DAY, 422),  # restaurant closed
        ("18:00", 2, "2026-09-30", 422),  # in the past
        ("19:00", 0, DAY, 422),
    ],
)
def test_booking_validation(client, base, hhmm, party, day, code):
    assert book(client, base, hhmm, party, day).status_code == code


def test_timezone_aware_start_is_converted(client):
    rid = client.post("/restaurants", json={"name": "LA", "timezone": "America/Los_Angeles"}).json()["id"]
    client.put(f"/restaurants/{rid}/hours", json=EVERY_DAY_DINNER)
    client.post(f"/restaurants/{rid}/tables", json=TABLES[0])
    body = {"start_at": "2026-10-03T02:00:00Z", "party_size": 2, "guest_name": "Ada"}
    r = client.post(f"/restaurants/{rid}/reservations", json=body)
    assert r.status_code == 201
    assert r.json()["start_at"] == f"{DAY}T19:00:00"


def test_unknown_restaurant(client):
    assert book(client, "/restaurants/999").status_code == 404
    assert client.get("/restaurants/999/availability", params={
        "start": f"{DAY}T17:00", "end": f"{DAY}T23:00", "party_size": 2
    }).status_code == 404


# --- Availability ------------------------------------------------------------


def search(client, base, start, end, party=2, **extra):
    params = {"start": f"{DAY}T{start}", "end": f"{DAY}T{end}", "party_size": party, **extra}
    return client.get(f"{base}/availability", params=params)


def test_availability_lists_grid_starts_with_best_fit_order(client, base):
    slots = search(client, base, "18:00", "20:30").json()
    assert [s["start_at"][11:16] for s in slots] == ["18:00", "18:15", "18:30"]
    assert [t["name"] for t in slots[0]["tables"]] == ["A2", "B2", "C4", "D8"]


def test_availability_excludes_overlapping_bookings(client, base):
    book(client, base, "19:00", party=8)  # D8 busy 19:00-21:00
    slots = search(client, base, "17:00", "23:00", party=5).json()
    starts = [s["start_at"][11:16] for s in slots]
    assert starts == ["17:00", "21:00"]


def test_cancelled_booking_frees_availability(client, base):
    rid = book(client, base, "19:00", party=8).json()["id"]
    client.post(f"{base}/reservations/{rid}/cancel")
    assert len(search(client, base, "17:00", "23:00", party=5).json()) == 17


def test_availability_validation_and_past_clipping(client, base, clock):
    assert search(client, base, "20:00", "19:00").status_code == 422
    too_long = {"start": f"{DAY}T00:00", "end": "2026-12-01T00:00", "party_size": 2}
    assert client.get(f"{base}/availability", params=too_long).status_code == 422
    clock.now = datetime(2026, 10, 2, 20, 0, tzinfo=timezone.utc)
    starts = [s["start_at"][11:16] for s in search(client, base, "17:00", "23:00").json()]
    assert starts == ["20:00", "20:15", "20:30", "20:45", "21:00"]


def test_availability_closed_day(client, base):
    client.put(f"{base}/hours", json=[{"weekday": 4, "open_time": "17:00", "close_time": "23:00"}])
    saturday = {"start": "2026-10-03T00:00", "end": "2026-10-04T00:00", "party_size": 2}
    assert client.get(f"{base}/availability", params=saturday).json() == []


# --- Lookup and cancel -------------------------------------------------------


def test_cancel_is_idempotent(client, base):
    rid = book(client, base).json()["id"]
    first = client.post(f"{base}/reservations/{rid}/cancel")
    second = client.post(f"{base}/reservations/{rid}/cancel")
    assert first.status_code == second.status_code == 200
    assert second.json()["status"] == "cancelled"


def test_cannot_cancel_started_reservation(client, base, clock):
    rid = book(client, base, "19:00").json()["id"]
    clock.now = datetime(2026, 10, 2, 19, 30, tzinfo=timezone.utc)
    assert client.post(f"{base}/reservations/{rid}/cancel").status_code == 409


def test_reservation_lookup_is_scoped_to_restaurant(client, base):
    rid = book(client, base).json()["id"]
    other = client.post("/restaurants", json={"name": "Other"}).json()["id"]
    assert client.get(f"{base}/reservations/{rid}").status_code == 200
    assert client.get(f"/restaurants/{other}/reservations/{rid}").status_code == 404
    assert client.get(f"{base}/reservations/999").status_code == 404


def test_list_reservations_filters(client, base):
    kept = book(client, base, "19:00").json()["id"]
    cancelled = book(client, base, "17:00").json()["id"]
    client.post(f"{base}/reservations/{cancelled}/cancel")
    book(client, base, "19:00", day="2026-10-03")
    by_day = client.get(f"{base}/reservations", params={"date": DAY}).json()
    assert [r["id"] for r in by_day] == [cancelled, kept]
    active = client.get(f"{base}/reservations", params={"date": DAY, "status": "reserved"}).json()
    assert [r["id"] for r in active] == [kept]


# --- Admin -------------------------------------------------------------------


@pytest.mark.parametrize(
    "hours",
    [
        [{"weekday": 0, "open_time": "23:00", "close_time": "17:00"}],
        [{"weekday": 7, "open_time": "17:00", "close_time": "23:00"}],
        [
            {"weekday": 0, "open_time": "11:00", "close_time": "15:00"},
            {"weekday": 0, "open_time": "14:00", "close_time": "18:00"},
        ],
    ],
)
def test_invalid_hours(client, base, hours):
    assert client.put(f"{base}/hours", json=hours).status_code == 422


def test_hours_change_cannot_orphan_future_reservations(client, base):
    book(client, base, "17:00")
    later = [{"weekday": d, "open_time": "18:00", "close_time": "23:00"} for d in range(7)]
    assert client.put(f"{base}/hours", json=later).status_code == 409
    wider = [{"weekday": d, "open_time": "16:00", "close_time": "23:30"} for d in range(7)]
    assert client.put(f"{base}/hours", json=wider).status_code == 200


def test_invalid_timezone_and_interval(client):
    assert client.post("/restaurants", json={"name": "X", "timezone": "Mars/Base"}).status_code == 422
    assert client.post("/restaurants", json={"name": "X", "slot_interval_minutes": 0}).status_code == 422


def test_custom_slot_interval(client):
    rid = client.post("/restaurants", json={"name": "X", "slot_interval_minutes": 60}).json()["id"]
    base = f"/restaurants/{rid}"
    client.put(f"{base}/hours", json=EVERY_DAY_DINNER)
    client.post(f"{base}/tables", json=TABLES[0])
    starts = [s["start_at"][11:16] for s in search(client, base, "17:00", "23:00").json()]
    assert starts == ["17:00", "18:00", "19:00", "20:00", "21:00"]
    assert book(client, base, "17:15").status_code == 422


def test_duplicate_table_name(client, base):
    assert client.post(f"{base}/tables", json=TABLES[0]).status_code == 409


def test_table_changes_blocked_by_future_reservations(client, base):
    rid = book(client, base, party=8).json()["id"]
    d8 = f"{base}/tables/4"
    assert client.patch(d8, json={"is_active": False}).status_code == 409
    assert client.patch(d8, json={"seats": 6}).status_code == 409
    assert client.patch(d8, json={"location": "patio"}).status_code == 200

    client.post(f"{base}/reservations/{rid}/cancel")
    assert client.patch(d8, json={"is_active": False}).json()["is_active"] is False
    assert book(client, base, party=8).status_code == 409


def test_unknown_table(client, base):
    assert client.patch(f"{base}/tables/999", json={"seats": 2}).status_code == 404


# --- Concurrency -------------------------------------------------------------


def test_concurrent_bookings_never_double_book(tmp_path, clock):
    # A file DB gives each request its own connection, so requests really contend.
    engine = make_engine(f"sqlite:///{tmp_path / 'race.db'}")
    SQLModel.metadata.create_all(engine)

    def per_request_session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = per_request_session
    app.dependency_overrides[get_now] = clock
    try:
        client = TestClient(app)
        base = setup_restaurant(client)
        # Different but overlapping starts, so the unique index can't be what saves us.
        starts = ["19:00", "19:15", "19:30", "19:45", "20:00", "20:15", "20:30", "20:45"]
        with ThreadPoolExecutor(len(starts)) as pool:
            codes = list(pool.map(lambda s: book(client, base, s, party=8).status_code, starts))
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

    assert sorted(codes) == [201] + [409] * 7
