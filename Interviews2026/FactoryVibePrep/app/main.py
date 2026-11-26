from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.db import create_db_and_tables
from app.routers import health, items, reservations, restaurants


@asynccontextmanager
async def lifespan(_: FastAPI):
    create_db_and_tables()
    yield


app = FastAPI(title="Restaurant Reservations API", lifespan=lifespan)
app.include_router(health.router)
app.include_router(items.router)
app.include_router(restaurants.router)
app.include_router(reservations.router)
