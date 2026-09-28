# FastAPI + SQLite hello world

A small FastAPI + SQLModel (SQLAlchemy 2 + Pydantic v2) + SQLite starter, managed with `uv`.

## Layout

```
FactoryVibePrep/
├── pyproject.toml        # deps (uv add <pkg>), pytest config
├── smoke.sh              # curl a running server end to end: ./smoke.sh [base_url]
├── .artifacts/           # gitignored; everything the app writes (app.db)
├── app/
│   ├── main.py           # FastAPI app; creates tables on startup; include_router(...) for every router
│   ├── db.py             # engine from DATABASE_URL (default .artifacts/app.db), get_session dependency
│   ├── models.py         # SQLModel classes: tables (table=True) + request/response schemas
│   ├── seed.py           # named data scenarios: SCENARIOS = {"demo": demo, ...}
│   └── routers/          # one file per resource: new routes go here
│       ├── health.py     # GET /, GET /health (runs SELECT 1)
│       └── items.py      # POST /items, GET /items, GET /items/{id}: CRUD template to copy
└── tests/
    ├── conftest.py       # fresh in-memory SQLite per test; `client`, plus `demo_client` (seeded)
    ├── test_health.py
    └── test_items.py     # one test file per router
```

## Run

Install dependencies into `.venv`:

```sh
uv sync
```

Start the server with auto-reload, then open Swagger UI at http://127.0.0.1:8000/docs (use it instead of Postman):

```sh
uv run fastapi dev app/main.py
```

In another terminal, seed data and hit the running server:

```sh
uv run python -m app.seed demo
./smoke.sh
```

Run tests (in-memory SQLite; `.artifacts/` is never touched):

```sh
uv run pytest -q
```

Reset the local DB (either works; tables are recreated on startup):

```sh
uv run python -m app.seed demo --reset
rm -rf .artifacts
```

## Extend (add a resource)

1. **Model** in `app/models.py`: copy the `Item` pattern.
   `FooBase` (shared fields), `Foo(FooBase, table=True)` (adds `id` + DB-only columns),
   `FooCreate` (request body), `FooRead` (response).
   Put DB-level rules on the table, e.g. `__table_args__ = (UniqueConstraint("a", "b"),)`.
2. **Router**: copy `app/routers/items.py` to `app/routers/foos.py`, set `prefix="/foos"`.
   Take `session: Session = Depends(get_session)`; raise `HTTPException(404 | 409, ...)` for errors.
3. **Register** in `app/main.py`: `app.include_router(foos.router)`.
4. **Seed** (optional): add a `def scenario(session)` to `app/seed.py` and register it in `SCENARIOS`.
   Reuse it in tests via a fixture like `demo_client` in `tests/conftest.py`.
5. **Test**: add `tests/test_foos.py` using the `client` fixture (and `session` to insert rows directly).
6. **Schema changes**: there are no migrations. Delete `.artifacts/` (or `--reset`) after changing a table.

Keep non-trivial logic (e.g. time-window overlap) in plain functions so you can unit test them without HTTP.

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
