# HTTP-ручки детектора. Сами только принимают запрос и отдают ответ.

from fastapi import APIRouter, HTTPException

from contracts.schemas import DetectionResult, StartSession
from core.errors import ModelNotFound, VideoNotFound
from services import catalog, sessions

router = APIRouter()


@router.get("/health")
def health() -> dict:
    """Проверить, что сервис запущен."""
    return {"status": "ok"}


@router.get("/models")
def models() -> list[str]:
    """Какие модели лежат в папке models на диске."""
    return catalog.list_models()


@router.get("/videos")
def videos() -> list[str]:
    """Какие видео лежат в папке data на диске."""
    return catalog.list_videos()


@router.post("/sessions")
def start(session: StartSession) -> DetectionResult:
    """Разобрать видео с диска или поток и отдать найденные объекты в анализатор."""
    try:
        return sessions.start(session)
    except ModelNotFound:
        raise HTTPException(404, "Модель не найдена")
    except VideoNotFound:
        raise HTTPException(404, "Видео не найдено")


@router.get("/sessions/{session_id}")
def last_result(session_id: str) -> DetectionResult:
    """Показать последний разобранный кадр сессии."""
    result = sessions.last(session_id)
    if result is None:
        raise HTTPException(404, "Сессия не найдена")
    return result
