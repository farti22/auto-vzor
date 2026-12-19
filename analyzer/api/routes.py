# HTTP-ручки анализатора.

from fastapi import APIRouter

from contracts.schemas import DetectionResult, Event
from services import engine

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.post("/frames")
def frames(result: DetectionResult) -> list[Event]:
    return engine.analyze(result)
