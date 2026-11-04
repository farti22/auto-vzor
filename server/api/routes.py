# Публичное API. Streamlit в ui/ только для демо.

import logging

import requests
from fastapi import APIRouter, Form, HTTPException, UploadFile
from fastapi.responses import Response

from contracts.schemas import DetectionResult, Event, RegisterStream, Session
from services import detector_client, frames, outstream, store, streams

log = logging.getLogger("routes")

router = APIRouter()


@router.get("/health")
def health() -> dict:
    """Проверить, что сервис запущен."""
    return {"status": "ok"}


@router.get("/models")
def models() -> list[str]:
    """Модели с диска детектора. Для регистрации потока."""
    return detector_client.models()


@router.post("/streams", status_code=201)
def create_stream(stream: RegisterStream) -> Session:
    """Зарегистрировать файл или RTSP. Возвращает session_id на весь поток."""
    try:
        return streams.register(stream)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/sessions")
def sessions(active: bool = True) -> list[Session]:
    """Потоки. По умолчанию только активные; active=false — вся история."""
    return store.list_sessions(active_only=active)


@router.get("/sessions/{session_id}")
def session(session_id: str) -> Session:
    """Один поток."""
    found = store.get_session(session_id)
    if found is None:
        raise HTTPException(404, "Сессия не найдена")
    return found


@router.get("/sessions/{session_id}/detections")
def detections(session_id: str) -> DetectionResult:
    """Последний разобранный кадр."""
    result = frames.last_result(session_id)
    if result is None:
        raise HTTPException(404, "Детекций пока нет")
    return result


@router.get("/sessions/{session_id}/preview")
def preview(session_id: str) -> Response:
    """Последний JPEG с рамками (отладка; в проде смотрят HLS)."""
    image = frames.preview(session_id)
    if image is None:
        raise HTTPException(404, "Кадра пока нет")
    return Response(content=image, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/events")
def events(session_id: str, since: float = 0) -> list[Event]:
    """События сессии из SQLite."""
    return store.list_events(session_id, since)


@router.post("/frames")
async def push_frame(result: str = Form(), preview: UploadFile | None = None) -> list[Event]:
    """Кадр от детектора: JSON + preview JPEG."""
    parsed = DetectionResult.model_validate_json(result)
    image = await preview.read() if preview else b""
    return frames.accept(parsed, image)


@router.post("/sessions/{session_id}/done")
def session_done(session_id: str) -> dict:
    """Файл доигран: помечаем сессию завершённой, гасим ffmpeg и HLS."""
    store.mark_done(session_id)
    outstream.stop(session_id)
    return {"status": "ok"}


@router.delete("/streams/{session_id}")
def stop_stream(session_id: str) -> dict:
    """Остановить поток, когда клиент закончил."""
    if not store.delete_session(session_id):
        raise HTTPException(404, "Сессия не найдена")
    try:
        detector_client.stop(session_id)
    except requests.RequestException:
        log.warning("детектор не остановил воркер %s", session_id[:8])
    outstream.stop(session_id)
    return {"status": "ok"}
