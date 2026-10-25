# HTTP-ручки анализатора.

from fastapi import APIRouter

from contracts.schemas import DetectionResult, Event
from services import engine, store

router = APIRouter()


@router.get("/health")
def health() -> dict:
    """Проверить, что сервис запущен."""
    return {"status": "ok"}


@router.post("/frames")
def frames(result: DetectionResult) -> list[Event]:
    """Решить по найденным объектам, надо ли предупредить водителя."""
    new_events = engine.analyze(result)
    store.add(new_events)
    return new_events


@router.get("/events")
def list_events(session_id: str) -> list[Event]:
    """Показать все предупреждения за поездку."""
    return store.by_session(session_id)
