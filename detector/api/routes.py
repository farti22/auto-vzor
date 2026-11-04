# HTTP-ручки детектора.

from fastapi import APIRouter, HTTPException

from contracts.schemas import DetectionResult, StartSession
from core.errors import ModelLoadError, ModelNotFound, VideoNotFound
from services import catalog, sessions

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/models")
def models() -> list[str]:
    return catalog.list_models()


@router.post("/sessions")
def start(session: StartSession) -> DetectionResult:
    try:
        return sessions.start(session)
    except ModelNotFound:
        raise HTTPException(404, "Модель не найдена")
    except VideoNotFound:
        raise HTTPException(404, "Видео не найдено")
    except ModelLoadError as exc:
        raise HTTPException(
            400,
            "Модель не загрузилась. Детали: " + str(exc),
        ) from exc
