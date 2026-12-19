# Публичное API. Streamlit в ui/ только для демо.
# Теги OpenAPI: клиент, админка, служебные ручки.

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Form, HTTPException, Query, UploadFile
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


@router.get("/health", tags=[TAG_ADMIN], summary="Проверка сервиса")
def health() -> dict:
    """Проверить, что сервис запущен."""
    return {"status": "ok"}


@router.get("/overview", tags=[TAG_ADMIN], summary="Сводка")
def overview() -> dict:
    """Обработанное время по клиентам."""
    return {"clients": clients.usage()}


@router.get("/models", tags=[TAG_ADMIN], summary="Список моделей")
def models() -> list[str]:
    """Модели для отладочного запуска. Клиентский API модель не выбирает."""
    return detector_client.models()


@router.get("/settings", tags=[TAG_ADMIN], summary="Настройки")
def settings() -> list[dict]:
    """Реестр параметров с метаданными и текущими значениями. Для формы в UI."""
    return store.settings_items()


@router.put("/settings", tags=[TAG_ADMIN], summary="Сохранить настройки")
def update_settings(payload: dict[str, Any]) -> list[dict]:
    """Сохранить настройки: только известные ключи, типы и диапазоны проверяются."""
    try:
        store.save_settings(payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return store.settings_items()


@router.post("/settings/reset", tags=[TAG_ADMIN], summary="Сбросить настройки")
def reset_settings(payload: dict[str, Any] = Body(default_factory=dict)) -> list[dict]:
    """Откат к дефолтам. Без тела сбрасывается всё; {"keys": [...]} сбрасывает выбранные параметры."""
    try:
        store.reset_settings(payload.get("keys"))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return store.settings_items()


@router.post("/metrics", tags=[TAG_INTERNAL], summary="Принять замеры")
def push_metrics(body: _MetricsBody) -> dict:
    """Окна гистограмм от внешних сервисов (detector)."""
    store.add_metrics(body.service, [item.model_dump() for item in body.points])
    return {"status": "ok"}


@router.get("/metrics", tags=[TAG_ADMIN], summary="Замеры")
def metrics(minutes: int = 10) -> dict:
    """Сумма корзин за последние minutes минут. Для графиков в UI."""
    return store.list_metrics(minutes)


@router.get("/clients", tags=[TAG_ADMIN], summary="Клиенты")
def list_clients() -> list[Client]:
    """Клиенты внешнего API."""
    return clients.list_clients()


@router.post("/clients", status_code=201, tags=[TAG_ADMIN], summary="Создать клиента")
def create_client(body: CreateClient) -> Client:
    """Создать клиента. Ключи выпускаются отдельно."""
    try:
        return clients.create_client(body.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/clients/{client_id}/keys", tags=[TAG_ADMIN], summary="Ключи клиента")
def list_client_keys(client_id: str) -> list[ApiKeyInfo]:
    """Ключи клиента. Секрет не возвращается."""
    if clients.get_client(client_id) is None:
        raise HTTPException(404, "Клиент не найден")
    return clients.list_keys(client_id)


@router.post(
    "/clients/{client_id}/keys", status_code=201, tags=[TAG_ADMIN], summary="Выпустить ключ"
)
def create_client_key(client_id: str, body: CreateApiKey) -> CreatedApiKey:
    """Выпустить ключ. Полный api_key в ответе один раз."""
    try:
        return clients.create_key(client_id, body.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/clients/{client_id}/disable", tags=[TAG_ADMIN], summary="Отключить клиента")
def disable_client(client_id: str) -> dict:
    """Ключи перестают открывать сессии. Уже идущие потоки закрываются."""
    try:
        found = clients.set_enabled(client_id, False)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not found:
        raise HTTPException(404, "Клиент не найден")
    for session in store.list_sessions(active_only=True):
        if session.client_id == client_id:
            streams.stop_session(session.session_id)
    return {"status": "ok"}


@router.post("/clients/{client_id}/enable", tags=[TAG_ADMIN], summary="Включить клиента")
def enable_client(client_id: str) -> dict:
    """Снова принимать ключи клиента."""
    if not clients.set_enabled(client_id, True):
        raise HTTPException(404, "Клиент не найден")
    return {"status": "ok"}


@router.post("/keys/{key_id}/revoke", tags=[TAG_ADMIN], summary="Отозвать ключ")
def revoke_client_key(key_id: str) -> dict:
    """Отозвать ключ. Повторный вызов ничего не меняет."""
    if not clients.revoke_key(key_id):
        raise HTTPException(404, "Ключ не найден или уже отозван")
    return {"status": "ok"}


@router.post("/streams", status_code=201, tags=[TAG_CLIENT], summary="Открыть сессию")
def create_stream(
    stream: RegisterStream,
    caller: Annotated[dict | None, Depends(optional_client)],
) -> Session:
    """Файл или RTSP. Заголовок `X-Api-Key`. Модель выбирает сервер. В ответе адрес выходного потока."""
    try:
        if caller:
            return streams.register(stream, client_id=caller["client_id"])
        return streams.register(stream, client_id=clients.DEMO_ID, choose_model=True)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/sessions", tags=[TAG_CLIENT], summary="Список сессий")
def sessions(
    active: Annotated[bool, Query(description="true: только активные, false: вся история")] = True,
) -> list[Session]:
    """Список потоков. По умолчанию только активные."""
    return store.list_sessions(active_only=active)


@router.get("/sessions/{session_id}", tags=[TAG_CLIENT], summary="Сессия")
def session(session_id: str) -> Session:
    """Статус одной сессии и адрес выходного потока."""
    found = store.get_session(session_id)
    if found is None:
        raise HTTPException(404, "Сессия не найдена")
    return found


@router.get("/sessions/{session_id}/detections", tags=[TAG_CLIENT], summary="Последний кадр")
def detections(session_id: str) -> DetectionResult:
    """Объекты и полоса на последнем разобранном кадре."""
    result = frames.last_result(session_id)
    if result is None:
        raise HTTPException(404, "Детекций пока нет")
    return result


@router.get("/sessions/{session_id}/preview", tags=[TAG_ADMIN], summary="Превью кадра")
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


@router.get("/videos/{name}", tags=[TAG_ADMIN], summary="Исходное видео")
def video(name: str) -> FileResponse:
    """Исходное видео для архива. Отдаётся с Range, плеер может перематывать."""
    return _file_response(VIDEOS_DIR / Path(name).name, "Видео не найдено")


def _recording_file(session_id: str) -> Path | None:
    """Последний файл сессии. В имени время начала, поэтому последний по имени и есть последний по времени."""
    name = Path(session_id).name
    files = sorted(RECORDINGS_DIR.glob(f"*/*_{name}_out.mp4"))
    return files[-1] if files else None


@router.get("/recordings/{session_id}", tags=[TAG_ADMIN], summary="Запись")
def recording(session_id: str) -> FileResponse:
    """Запись выходного потока из MediaMTX, последний файл."""
    return _file_response(_recording_file(session_id), "Запись не найдена")


@router.get("/events", tags=[TAG_CLIENT], summary="События")
def events(
    session_id: Annotated[str, Query(description="Идентификатор сессии")],
    since: Annotated[
        float, Query(description="Только события новее этого времени, unix-секунды")
    ] = 0,
    _caller: Annotated[dict | None, Depends(optional_client)] = None,
) -> list[Event]:
    """Опрос предупреждений. В следующий запрос передайте время последнего события."""
    return store.list_events(session_id, since)


@router.post("/frames", tags=[TAG_INTERNAL], summary="Принять кадр")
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


@router.post("/sessions/{session_id}/done", tags=[TAG_INTERNAL], summary="Сессия завершена")
def session_done(session_id: str) -> dict:
    """Файл доигран: помечаем сессию завершённой и гасим выходной ffmpeg."""
    store.mark_done(session_id)
    outstream.stop(session_id)
    return {"status": "ok"}


@router.delete("/streams/{session_id}", tags=[TAG_CLIENT], summary="Закрыть сессию")
def stop_stream(session_id: str) -> dict:
    """Остановить разбор и освободить сессию."""
    if not streams.stop_session(session_id, delete=True):
        raise HTTPException(404, "Сессия не найдена")
    return {"status": "ok"}
