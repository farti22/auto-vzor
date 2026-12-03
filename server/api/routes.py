# Публичное API. Streamlit в ui/ только для демо.
# Теги OpenAPI: Клиент (интегратор), Админка, Внутреннее (сервисы).

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from api.auth import optional_client
from contracts.schemas import (
    ApiKeyInfo,
    Client,
    CreateApiKey,
    CreateClient,
    CreatedApiKey,
    DetectionResult,
    Event,
    RegisterStream,
    Session,
)
from core.config import RECORDINGS_DIR, VIDEOS_DIR
from services import clients, detector_client, frames, outstream, store, streams

TAG_CLIENT = "Клиент"
TAG_ADMIN = "Админка"
TAG_INTERNAL = "Внутреннее"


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


@router.get("/health", tags=[TAG_CLIENT])
def health() -> dict:
    """Проверить, что сервис запущен."""
    return {"status": "ok"}


@router.get("/models", tags=[TAG_CLIENT])
def models() -> list[str]:
    """Доступные модели детекции. Нужны при регистрации потока."""
    return detector_client.models()


@router.get("/settings", tags=[TAG_ADMIN])
def settings() -> list[dict]:
    """Реестр параметров с метаданными и текущими значениями. Для формы в UI."""
    return store.settings_items()


@router.put("/settings", tags=[TAG_ADMIN])
def update_settings(payload: dict[str, Any]) -> list[dict]:
    """Сохранить настройки: только известные ключи, типы и диапазоны проверяются."""
    try:
        store.save_settings(payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return store.settings_items()


@router.post("/settings/reset", tags=[TAG_ADMIN])
def reset_settings(payload: dict[str, Any] = Body(default_factory=dict)) -> list[dict]:
    """Откат к дефолтам. Без тела сбрасывается всё; {"keys": [...]} сбрасывает выбранные параметры."""
    try:
        store.reset_settings(payload.get("keys"))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return store.settings_items()


@router.post("/metrics", tags=[TAG_INTERNAL])
def push_metrics(body: _MetricsBody) -> dict:
    """Окна гистограмм от внешних сервисов (detector)."""
    store.add_metrics(body.service, [item.model_dump() for item in body.points])
    return {"status": "ok"}


@router.get("/metrics", tags=[TAG_ADMIN])
def metrics(minutes: int = 10) -> dict:
    """Сумма корзин за последние minutes минут. Для графиков в UI."""
    return store.list_metrics(minutes)


@router.get("/clients", tags=[TAG_ADMIN])
def list_clients() -> list[Client]:
    """Клиенты-интеграторы (автопарки / партнёры)."""
    return clients.list_clients()


@router.post("/clients", status_code=201, tags=[TAG_ADMIN])
def create_client(body: CreateClient) -> Client:
    """Создать клиента. Ключи выпускаются отдельно."""
    try:
        return clients.create_client(body.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/clients/{client_id}/keys", tags=[TAG_ADMIN])
def list_client_keys(client_id: str) -> list[ApiKeyInfo]:
    """Ключи клиента. Секрет не возвращается."""
    if clients.get_client(client_id) is None:
        raise HTTPException(404, "Клиент не найден")
    return clients.list_keys(client_id)


@router.post("/clients/{client_id}/keys", status_code=201, tags=[TAG_ADMIN])
def create_client_key(client_id: str, body: CreateApiKey) -> CreatedApiKey:
    """Выпустить ключ test/prod. Полный api_key в ответе один раз."""
    try:
        return clients.create_key(client_id, body.environment, body.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/keys/{key_id}/revoke", tags=[TAG_ADMIN])
def revoke_client_key(key_id: str) -> dict:
    """Отозвать ключ. Повторный вызов безопасен."""
    if not clients.revoke_key(key_id):
        raise HTTPException(404, "Ключ не найден или уже отозван")
    return {"status": "ok"}


@router.post("/streams", status_code=201, tags=[TAG_CLIENT])
def create_stream(
    stream: RegisterStream,
    caller: Annotated[dict | None, Depends(optional_client)],
) -> Session:
    """Открыть сессию (файл или RTSP). Заголовок `X-Api-Key`. В ответе session_id и URL выхода."""
    try:
        client_id = caller["client_id"] if caller else ""
        return streams.register(stream, client_id=client_id)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/sessions", tags=[TAG_CLIENT])
def sessions(active: bool = True) -> list[Session]:
    """Список потоков. По умолчанию только активные; active=false: вся история."""
    return store.list_sessions(active_only=active)


@router.get("/sessions/{session_id}", tags=[TAG_CLIENT])
def session(session_id: str) -> Session:
    """Одна сессия: статус и URL выходного потока."""
    found = store.get_session(session_id)
    if found is None:
        raise HTTPException(404, "Сессия не найдена")
    return found


@router.get("/sessions/{session_id}/detections", tags=[TAG_CLIENT])
def detections(session_id: str) -> DetectionResult:
    """Последний разобранный кадр (детекции, полоса)."""
    result = frames.last_result(session_id)
    if result is None:
        raise HTTPException(404, "Детекций пока нет")
    return result


@router.get("/sessions/{session_id}/preview", tags=[TAG_ADMIN])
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


@router.get("/videos/{name}", tags=[TAG_ADMIN])
def video(name: str) -> FileResponse:
    """Исходное видео сессии для архива (progressive download, seek по Range)."""
    return _file_response(VIDEOS_DIR / Path(name).name, "Видео не найдено")


@router.get("/recordings/{session_id}", tags=[TAG_ADMIN])
def recording(session_id: str) -> FileResponse:
    """Запись выходного потока сессии от MediaMTX (последний файл)."""
    folder = RECORDINGS_DIR / f"{Path(session_id).name}_out"
    files = sorted(folder.glob("*.mp4")) if folder.is_dir() else []
    return _file_response(files[-1] if files else None, "Запись не найдено")


@router.get("/events", tags=[TAG_CLIENT])
def events(
    session_id: str,
    since: float = 0,
    _caller: Annotated[dict | None, Depends(optional_client)] = None,
) -> list[Event]:
    """Polling событий сессии. Передавайте since = timestamp последнего события."""
    return store.list_events(session_id, since)


@router.post("/frames", tags=[TAG_INTERNAL])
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


@router.post("/sessions/{session_id}/done", tags=[TAG_INTERNAL])
def session_done(session_id: str) -> dict:
    """Файл доигран: помечаем сессию завершённой и гасим выходной ffmpeg."""
    store.mark_done(session_id)
    outstream.stop(session_id)
    return {"status": "ok"}


@router.delete("/streams/{session_id}", tags=[TAG_CLIENT])
def stop_stream(session_id: str) -> dict:
    """Закрыть сессию, когда клиент закончил."""
    if not streams.stop_session(session_id, delete=True):
        raise HTTPException(404, "Сессия не найдена")
    return {"status": "ok"}
