from fastapi import APIRouter, Depends
from sqlmodel import Session, text

from app.db import get_session

router = APIRouter(tags=["health"])


@router.get("/")
def hello() -> dict[str, str]:
    return {"message": "Hello, world"}


@router.get("/health")
def health(session: Session = Depends(get_session)) -> dict[str, str]:
    session.exec(text("SELECT 1"))
    return {"status": "ok", "db": "ok"}
