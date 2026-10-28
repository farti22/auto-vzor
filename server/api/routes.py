# Публичное API. Streamlit в ui/ только для демо.

from fastapi import APIRouter, Form, HTTPException, UploadFile
from fastapi.responses import Response

from contracts.schemas import DetectionResult, Event, RegisterStream, Session
from services import detector_client, frames, outstream, store, streams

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
def sessions() -> list[Session]:
    """Все потоки. Для админа."""
    return store.list_sessions()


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
    """Файл доигран: останавливаем ffmpeg и HLS."""
    outstream.stop(session_id)
    return {"status": "ok"}


@router.delete("/streams/{session_id}")
def stop_stream(session_id: str) -> dict:
    """Остановить поток, когда клиент закончил."""
    if not store.delete_session(session_id):
        raise HTTPException(404, "Сессия не найдена")
    outstream.stop(session_id)
    return {"status": "ok"}
