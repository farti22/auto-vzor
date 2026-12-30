# HTTP-ручки детектора.

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from contracts import logfile
from contracts.schemas import DetectionResult, StartSession
from core.config import LOG_PATH
from core.errors import ModelLoadError, ModelNotFound, StreamMissing
from services import catalog, sessions, worker

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/logs")
def list_logs(
    level: Annotated[str, Query()] = "",
    limit: Annotated[int, Query(ge=1, le=500)] = 300,
) -> list[dict]:
    return logfile.read(LOG_PATH, "detector", level, limit)


@router.get("/models")
def models() -> list[str]:
    return catalog.list_models()


@router.get("/sessions")
def list_sessions() -> list[str]:
    """Какие сессии сейчас реально разбираются (для сверки с server)."""
    return worker.running()


@router.delete("/sessions/{session_id}")
def stop_session(session_id: str) -> dict:
    worker.stop(session_id)
    return {"status": "ok"}


@router.post("/sessions")
def start(session: StartSession) -> DetectionResult:
    try:
        return sessions.start(session)
    except ModelNotFound:
        raise HTTPException(404, "Модель не найдена")
    except StreamMissing:
        raise HTTPException(400, "Нужен RTSP URL")
    except ModelLoadError as exc:
        raise HTTPException(
            400,
            "Модель не загрузилась. Детали: " + str(exc),
        ) from exc
