# Публичное API. Streamlit в ui/ только для демо.

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from contracts.schemas import DetectionResult, Event, RegisterStream, Session
from core.config import RECORDINGS_DIR, VIDEOS_DIR
from services import detector_client, frames, outstream, store, streams


class _MetricPoint(BaseModel):
    point: str
    n: int
    sum: float
    max: float
    counts: list[int]


class _MetricsBody(BaseModel):
    service: str
    points: list[_MetricPoint]


router = APIRouter()


@router.get("/health")
def health() -> dict:
    """Проверить, что сервис запущен."""
    return {"status": "ok"}


@router.get("/models")
def models() -> list[str]:
    """Модели с диска детектора. Для регистрации потока."""
    return detector_client.models()


@router.get("/settings")
def settings() -> list[dict]:
    """Реестр параметров с метаданными и текущими значениями. Для формы в UI."""
    return store.settings_items()


@router.put("/settings")
def update_settings(payload: dict[str, Any]) -> list[dict]:
    """Сохранить настройки: только известные ключи, типы и диапазоны проверяются."""
    try:
        store.save_settings(payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return store.settings_items()


@router.post("/settings/reset")
def reset_settings(payload: dict[str, Any] = Body(default_factory=dict)) -> list[dict]:
    """Откат к дефолтам. Без тела сбрасывается всё; {"keys": [...]} сбрасывает выбранные параметры."""
    try:
        store.reset_settings(payload.get("keys"))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return store.settings_items()


@router.post("/metrics")
def push_metrics(body: _MetricsBody) -> dict:
    """Окна гистограмм от внешних сервисов (detector)."""
    store.add_metrics(body.service, [item.model_dump() for item in body.points])
    return {"status": "ok"}


@router.get("/metrics")
def metrics(minutes: int = 10) -> dict:
    """Сумма корзин за последние minutes минут. Для графиков в UI."""
    return store.list_metrics(minutes)


@router.post("/streams", status_code=201)
def create_stream(stream: RegisterStream) -> Session:
    """Зарегистрировать файл или RTSP. Возвращает session_id на весь поток."""
    try:
        return streams.register(stream)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/sessions")
def sessions(active: bool = True) -> list[Session]:
    """Потоки. По умолчанию только активные; active=false: вся история."""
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
    """Последний JPEG с рамками для отладки."""
    image = frames.preview(session_id)
    if image is None:
        raise HTTPException(404, "Кадра пока нет")
    return Response(content=image, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


def _file_response(path: Path | None, missing: str) -> FileResponse:
    if path is None or not path.is_file():
        raise HTTPException(404, missing)
    return FileResponse(path, media_type="video/mp4")


@router.get("/videos/{name}")
def video(name: str) -> FileResponse:
    """Исходное видео сессии для архива (progressive download, seek по Range)."""
    return _file_response(VIDEOS_DIR / Path(name).name, "Видео не найдено")


@router.get("/recordings/{session_id}")
def recording(session_id: str) -> FileResponse:
    """Запись выходного потока сессии от MediaMTX (последний файл)."""
    folder = RECORDINGS_DIR / f"{Path(session_id).name}_out"
    files = sorted(folder.glob("*.mp4")) if folder.is_dir() else []
    return _file_response(files[-1] if files else None, "Запись не найдено")


@router.get("/events")
def events(session_id: str, since: float = 0) -> list[Event]:
    """События сессии из SQLite."""
    return store.list_events(session_id, since)


@router.post("/frames")
async def push_frame(
    result: str = Form(),
    preview: UploadFile | None = None,
    twinlite: UploadFile | None = None,
) -> list[Event]:
    """Кадр от детектора: JSON + preview JPEG + опциональная маска TwinLite."""
    parsed = DetectionResult.model_validate_json(result)
    image = await preview.read() if preview else b""
    mask = await twinlite.read() if twinlite else b""
    return await run_in_threadpool(frames.accept, parsed, image, mask)


@router.post("/sessions/{session_id}/done")
def session_done(session_id: str) -> dict:
    """Файл доигран: помечаем сессию завершённой и гасим выходной ffmpeg."""
    store.mark_done(session_id)
    outstream.stop(session_id)
    return {"status": "ok"}


@router.delete("/streams/{session_id}")
def stop_stream(session_id: str) -> dict:
    """Остановить поток, когда клиент закончил."""
    if not streams.stop_session(session_id, delete=True):
        raise HTTPException(404, "Сессия не найдена")
    return {"status": "ok"}
