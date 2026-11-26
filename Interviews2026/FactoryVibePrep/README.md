# FastAPI + SQLite restaurant reservations

A FastAPI + SQLModel (SQLAlchemy 2 + Pydantic v2) + SQLite app, managed with `uv`.
It started as a hello world (`/`, `/health`, `/items`) and now implements the
restaurant reservations practice problem below.

## Layout

```
FactoryVibePrep/
├── pyproject.toml        # deps (uv add <pkg>), pytest config
├── smoke.sh              # curl a running server end to end: ./smoke.sh [base_url] (needs jq)
├── .artifacts/           # gitignored; everything the app writes (app.db)
├── app/
│   ├── main.py           # FastAPI app; creates tables on startup; include_router(...) for every router
│   ├── db.py             # engine from DATABASE_URL (default .artifacts/app.db), get_session dependency
│   ├── models.py         # SQLModel classes: *Table (table=True) + request/response schemas
│   ├── scheduling.py     # pure rules: 2h duration, slot grid, overlap, timezone, get_now clock
│   ├── deps.py           # get_restaurant dependency, lock_restaurant, shared queries
│   ├── seed.py           # named data scenarios: SCENARIOS = {"demo": ..., "restaurant": ...}
│   └── routers/          # one file per resource: new routes go here
│       ├── health.py     # GET /, GET /health (runs SELECT 1)
│       ├── items.py      # POST /items, GET /items, GET /items/{id}: CRUD template to copy
│       ├── restaurants.py   # admin: restaurants, operating hours, table inventory
│       └── reservations.py  # guests: availability search, book, look up, cancel
└── tests/
    ├── conftest.py       # fresh in-memory SQLite per test; `client`, `demo_client`, frozen `clock`
    ├── test_health.py
    ├── test_items.py     # one test file per router
    ├── test_scheduling.py    # unit tests for app/scheduling.py (no HTTP, no DB)
    └── test_reservations.py  # API edge cases + a concurrent double-booking test
```

## Reservations API

All routes are under `/restaurants`. Full schemas are in Swagger UI at `/docs`.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/restaurants` | Create a restaurant (`name`, `timezone`, `slot_interval_minutes` = 15) |
| `GET` | `/restaurants`, `/restaurants/{rid}` | List / read |
| `PUT` | `/restaurants/{rid}/hours` | Replace weekly hours: `[{weekday 0=Mon, open_time, close_time}]` |
| `GET` | `/restaurants/{rid}/hours` | Read hours |
| `POST` | `/restaurants/{rid}/tables` | Add a table (`name`, `seats`, `location`) |
| `GET` | `/restaurants/{rid}/tables` | List tables |
| `PATCH` | `/restaurants/{rid}/tables/{tid}` | Change `seats`, `location`, `is_active` |
| `GET` | `/restaurants/{rid}/availability?start=&end=&party_size=[&location=]` | Free start times in a window, each with fitting tables (best fit first) |
| `POST` | `/restaurants/{rid}/reservations` | Book `{start_at, party_size, guest_name, location?}`; server picks the table |
| `GET` | `/restaurants/{rid}/reservations[?date=&status=]` | List reservations |
| `GET` | `/restaurants/{rid}/reservations/{id}` | Read one |
| `POST` | `/restaurants/{rid}/reservations/{id}/cancel` | Cancel (idempotent) |

Rules:

- **Slots:** every booking lasts 2 hours. Start times fall on a grid (default every 15 minutes)
  counted from each opening time, and the whole 2 hours must end by closing time.
  With 17:00–23:00 hours, valid starts are 17:00, 17:15, …, 21:00.
- **Table choice:** the smallest active table with enough seats that has no overlapping active
  booking. Ties go to the lowest table id. An optional `location` restricts the choice.
- **Overlap:** half-open intervals, so 17:00–19:00 and 19:00–21:00 don't clash.
- **Times:** `start_at` without an offset is restaurant-local time. With an offset, it's converted
  to the restaurant's `timezone`. Stored times are restaurant-local; `created_at` is UTC.
- **Double booking:** booking takes a write lock on the restaurant row (`lock_restaurant`) before
  checking availability, so concurrent bookings queue. A partial unique index on
  `(table_id, start_at)` for active bookings is a backstop. On Postgres, an exclusion constraint
  on a time range would enforce this in the database.
- **Errors:** 404 unknown restaurant/table/reservation, 409 no table free or a conflicting admin
  change, 422 invalid input (off-grid start, outside hours, in the past, bad hours or timezone).
- **Admin safety:** changing hours, deactivating a table, or reducing its seats returns 409 if a
  future booking would no longer fit. Tables are deactivated, never deleted.
- **Not handled:** overnight hours (past midnight), holiday closures, combining tables.

## Run

Install dependencies into `.venv`:

```sh
uv sync
```

Start the server with auto-reload, then open Swagger UI at http://127.0.0.1:8000/docs (use it instead of Postman):

```sh
uv run fastapi dev app/main.py
```

In another terminal, seed a demo restaurant (id 1, six tables, dinner daily) or run the
smoke script, which creates its own restaurant and books, conflicts and cancels:

```sh
uv run python -m app.seed restaurant
./smoke.sh
```

Run tests (in-memory SQLite; `.artifacts/` is never touched):

```sh
uv run pytest -q
```

Reset the local DB (either works; tables are recreated on startup):

```sh
uv run python -m app.seed restaurant --reset
rm -rf .artifacts
```

## Extend (add a resource)

1. **Model** in `app/models.py`: copy the `Item*` pattern.
   `FooBase` (shared fields), `FooTable(FooBase, table=True)` (adds `id` + DB-only columns),
   `FooCreate` (request body), `FooRead` (response). Only `table=True` classes get the `Table`
   suffix, and each sets `__tablename__ = "foo"` (otherwise SQLModel would name it `footable`).
   Put DB-level rules on the table, e.g. `__table_args__ = (UniqueConstraint("a", "b"),)`.
2. **Router**: copy `app/routers/items.py` to `app/routers/foos.py`, set `prefix="/foos"`.
   Take `session: Session = Depends(get_session)`; raise `HTTPException(404 | 409, ...)` for errors.
3. **Register** in `app/main.py`: `app.include_router(foos.router)`.
4. **Seed** (optional): add a `def scenario(session)` to `app/seed.py` and register it in `SCENARIOS`.
   Reuse it in tests via a fixture like `demo_client` in `tests/conftest.py`.
5. **Test**: add `tests/test_foos.py` using the `client` fixture (and `session` to insert rows directly).
6. **Schema changes**: there are no migrations. Delete `.artifacts/` (or `--reset`) after changing a table.

Keep non-trivial logic (e.g. time-window overlap) in plain functions so you can unit test them
without HTTP, as `app/scheduling.py` does. Anything that depends on the current time should take
`now: datetime = Depends(get_now)` so tests can move the frozen `clock` fixture.

## Switch to Postgres

```sh
brew install postgresql@17 && brew services start postgresql@17 && createdb app
uv add "psycopg[binary]"
DATABASE_URL=postgresql+psycopg://localhost/app uv run fastapi dev app/main.py
```

---

## Task
During this interview, you will design and build a large-scale backend system using AI-assisted tools. Use the promo link https://app.factory.ai/?promo=REDACTED to sign-up for an extended Factory trial. Let your recruiter know immediately if this promo link does not work.
 
However, you are still welcome to use any additional AI tools at your own expense. Please ensure you have at least 20M tokens available to perform this interview. Please ensure you setup with “hello world” HTTP web-server with running a database (i.e Postgres, MySQL, SQLite, MongoDB). We recommend installing Postman for API testing.
 
A working development environment is required to proceed; if your setup is not functional, we will need to reschedule. For the best experience, we recommend an entry-level MacBook Pro or a machine with equivalent specifications.
 
To help you prepare, we’ve provided an optional practice problem below. You will be expected to solve a similar problem in 20 minutes during your onsite interview. Use this to ensure your AI coding tools are set up properly; while recommended for setup testing, completing the problem is entirely optional.

## Problem

### Restaurant reservations practice problem

Develop a backend API that manages restaurant dining reservations. The system must provide endpoints for searching available tables based on a specific time window and guest count, as well as a dedicated endpoint for booking. All reservations are fixed at two-hour intervals, and administrators should have the ability to configure both table inventory and operating hours. You have the autonomy to design the API schema, select an appropriate database, and implement robust logic to handle edge cases according to industry best practices.

We expect candidates to generate a working solution in 20 minutes. You may use any AI coding tool

### Algorithm specification
TODO(hadriano) let's improve this and flesh out the schema slightly more carefully.

Database tables:
1. A table for storing restaurants (by default, for now, there will be only one restaurant). This database table also has operating hours (which can be represented as a sequence of spans of time---i.e. `(start_time, end_time)`) per day. We can have on entry for each weekday.
2. A (database) table for storing (restaurant) tables. Each one has a number of seats that it can hold, a restaurant that it belongs to, and a location id.
3. A table for reservations. Each one says which table it is for, which restaurant it is for and the time (in the form of a span; obviosuly, it is a 2 hour span for now). It can also include cancellation state (reserved, cancelled)

TODO(hadriano) improve the algorithm specification.
- Book: take in a set of ranges which must be 2-hour ranges. Find the bookings/reservations in those ranges (end between start/end or start between start/end) from the bookings table and the set of available tables/locations from the tables table for the given restaurant. Take the set of locations that are not in those ranges and return a random table uniformly at random.
- Cancel: taken in booking ID and then remove the booking from the database (or set it to a cancelled state)