# Публичное API. Streamlit в ui/ только для демо.
# Теги OpenAPI: клиент, админка, служебные ручки.

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from api.auth import require_client
from contracts.schemas import (
    ApiKeyInfo,
    CarTime,
    Client,
    CreateApiKey,
    CreateClient,
    CreatedApiKey,
    DetectionResult,
    Event,
    OpenStream,
    RegisterStream,
    Session,
)
from contracts.settings import DEBUG
from core.config import DEV, VIDEOS_DIR
from services import (
    clients,
    detector_client,
    files,
    frames,
    ingest,
    logs,
    outstream,
    store,
    streams,
)

TAG_COMMON = "Общая"
TAG_CLIENT = "Клиент"
TAG_ADMIN = "Админка"
TAG_INTERNAL = "Внутреннее"


class Health(BaseModel):
    """Ответ проверки здоровья."""

    status: str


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


def _session_or_404(session_id: str, client_id: str | None = None) -> Session:
    found = store.get_session(session_id)
    if found is None or (client_id is not None and found.client_id != client_id):
        raise HTTPException(404, "Сессия не найдена")
    return found


@router.get("/health", tags=[TAG_COMMON], summary="Проверка здоровья")
def health() -> Health:
    """Проверить, что сервис запущен. Аутентификация не нужна."""
    return Health(status="ok")


@router.get("/overview", tags=[TAG_ADMIN], summary="Сводка")
def overview() -> dict:
    """Обработанное время по клиентам."""
    return {"clients": clients.usage()}


@router.get("/models", tags=[TAG_ADMIN], summary="Список моделей")
def models() -> list[str]:
    """Модели для отладочного запуска. Клиентский API модель не выбирает."""
    if not DEV:
        raise HTTPException(404, "Не найдено")
    return detector_client.models()


@router.get("/settings", tags=[TAG_ADMIN], summary="Настройки")
def settings() -> list[dict]:
    """Реестр параметров с метаданными и текущими значениями. Для формы в UI."""
    return store.settings_items()


@router.put("/settings", tags=[TAG_ADMIN], summary="Сохранить настройки")
def update_settings(payload: dict[str, Any]) -> list[dict]:
    """Сохранить настройки: только известные ключи, типы и диапазоны проверяются."""
    if not DEV and set(payload) & set(DEBUG):
        raise HTTPException(400, "Отладочная отрисовка доступна только в dev")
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


@router.get("/logs", tags=[TAG_ADMIN], summary="Логи")
def list_logs(
    service: Annotated[str, Query(description="server, detector или пусто: оба")] = "",
    level: Annotated[str, Query(description="Минимальный уровень или пусто: все")] = "",
    limit: Annotated[int, Query(ge=1, le=500, description="Сколько последних строк")] = 300,
) -> list[dict]:
    """Хвост логов server и detector. Для страницы наблюдаемости."""
    if service not in ("", "server", "detector"):
        raise HTTPException(400, "неизвестный сервис")
    return logs.read(service, level, limit)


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


@router.delete("/clients/{client_id}", tags=[TAG_ADMIN], summary="Удалить клиента")
def delete_client(client_id: str) -> dict:
    """Удалить клиента и его ключи. Идущие потоки закрываются."""
    if clients.get_client(client_id) is None:
        raise HTTPException(404, "Клиент не найден")
    if client_id == clients.DEMO_ID:
        raise HTTPException(400, "Демонстрацию нельзя удалить")
    for session in store.list_sessions(active_only=True):
        if session.client_id == client_id:
            streams.stop_session(session.session_id)
    clients.delete_client(client_id)
    return {"status": "ok"}


@router.delete("/keys/{key_id}", tags=[TAG_ADMIN], summary="Удалить ключ")
def delete_client_key(key_id: str) -> dict:
    """Удалить ключ. После этого он больше не принимается."""
    try:
        found = clients.delete_key(key_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not found:
        raise HTTPException(404, "Ключ не найден")
    return {"status": "ok"}


@router.post("/streams", status_code=201, tags=[TAG_CLIENT], summary="Открыть сессию")
def create_stream(
    stream: OpenStream,
    caller: Annotated[dict, Depends(require_client)],
) -> Session:
    """RTSP через MediaMTX. Заголовок `X-Api-Key`. Модель выбирает сервер. В ответе адрес выходного потока."""
    try:
        return streams.register(
            RegisterStream(source="stream", rtsp_url=stream.rtsp_url, car_id=stream.car_id),
            client_id=caller["client_id"],
        )
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/cars", tags=[TAG_CLIENT], summary="Машины")
def cars(
    caller: Annotated[dict, Depends(require_client)],
    car_id: Annotated[str | None, Query(description="Только эта машина")] = None,
) -> list[CarTime]:
    """Машины этого клиента и сколько секунд каждая была в обработке."""
    return [
        CarTime(car_id=row["car_id"], seconds=row["seconds"])
        for row in clients.car_usage(caller["client_id"], car_id)
    ]


@router.get("/sessions", tags=[TAG_CLIENT], summary="Список сессий")
def sessions(
    caller: Annotated[dict, Depends(require_client)],
    active: Annotated[bool, Query(description="true: только активные, false: вся история")] = True,
    car_id: Annotated[str | None, Query(description="Только сессии этой машины")] = None,
) -> list[Session]:
    """Сессии этого клиента. По умолчанию только активные."""
    return store.list_sessions(
        active_only=active,
        client_id=caller["client_id"],
        car_id=car_id,
    )


@router.get("/sessions/{session_id}", tags=[TAG_CLIENT], summary="Сессия")
def session(
    session_id: str,
    caller: Annotated[dict, Depends(require_client)],
) -> Session:
    """Статус своей сессии и адрес выходного потока."""
    return _session_or_404(session_id, caller["client_id"])


@router.get(
    "/sessions/{session_id}/detections", tags=[TAG_CLIENT], summary="Разбор кадра (инференс)"
)
def detections(
    session_id: str,
    caller: Annotated[dict, Depends(require_client)],
) -> DetectionResult:
    """Объекты и полоса на последнем разобранном кадре своей сессии."""
    _session_or_404(session_id, caller["client_id"])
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


def _upload_chunks(upload: UploadFile):
    while chunk := upload.file.read(1024 * 1024):
        yield chunk


@router.post("/videos", tags=[TAG_ADMIN], summary="Загрузить исходное видео")
async def upload_video(file: UploadFile) -> dict:
    """Принять ролик для демо: сначала временный файл, потом data/videos."""
    if not DEV:
        raise HTTPException(404, "Не найдено")
    try:
        name = await run_in_threadpool(files.save_video, file.filename or "", _upload_chunks(file))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"name": name}


@router.get("/videos/{name}", tags=[TAG_ADMIN], summary="Исходное видео")
def video(name: str) -> FileResponse:
    """Исходное видео для архива. Отдаётся с Range, плеер может перематывать."""
    return _file_response(VIDEOS_DIR / Path(name).name, "Видео не найдено")


@router.get("/recordings/{session_id}", tags=[TAG_ADMIN], summary="Запись")
def recording(session_id: str) -> FileResponse:
    """Запись выходного потока из MediaMTX, последний файл."""
    return _file_response(files.recording_file(session_id), "Запись не найдена")


@router.get("/events", tags=[TAG_CLIENT], summary="События")
def events(
    caller: Annotated[dict, Depends(require_client)],
    session_id: Annotated[str | None, Query(description="Идентификатор сессии")] = None,
    car_id: Annotated[str | None, Query(description="Идентификатор машины")] = None,
    since: Annotated[
        float, Query(description="Только события новее этого времени, unix-секунды")
    ] = 0,
) -> list[Event]:
    """Опрос своих предупреждений. Можно сузить до сессии или машины. В следующий запрос передайте время последнего события."""
    if session_id:
        _session_or_404(session_id, caller["client_id"])
    return store.list_events(
        session_id=session_id,
        since=since,
        car_id=car_id,
        client_id=caller["client_id"],
    )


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
    """Файл доигран: помечаем сессию завершённой и гасим входной и выходной ffmpeg."""
    store.mark_done(session_id)
    ingest.stop(session_id)
    outstream.stop(session_id)
    return {"status": "ok"}


@router.delete("/streams/{session_id}", tags=[TAG_CLIENT], summary="Закрыть сессию")
def stop_stream(
    session_id: str,
    caller: Annotated[dict, Depends(require_client)],
) -> dict:
    """Остановить разбор своей сессии и освободить её."""
    _session_or_404(session_id, caller["client_id"])
    if not streams.stop_session(session_id, delete=True):
        raise HTTPException(404, "Сессия не найдена")
    return {"status": "ok"}


@router.post("/admin/streams", status_code=201, tags=[TAG_ADMIN], summary="Тестовый запуск")
def admin_create_stream(stream: RegisterStream) -> Session:
    """Файл или RTSP для демо. Модель можно выбрать. Сессия принадлежит демонстрации."""
    if not DEV:
        raise HTTPException(404, "Не найдено")
    try:
        return streams.register(stream, client_id=clients.DEMO_ID, choose_model=True)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/admin/cars", tags=[TAG_ADMIN], summary="Машины для админки")
def admin_cars(
    client_id: Annotated[str | None, Query(description="Только машины этого клиента")] = None,
) -> list[dict]:
    """Машины и время обработки. Одинаковый car_id у разных клиентов считается отдельно."""
    return clients.car_usage(client_id)


@router.get("/admin/sessions", tags=[TAG_ADMIN], summary="Сессии для админки")
def admin_sessions(
    active: Annotated[bool, Query(description="true: только активные, false: вся история")] = True,
) -> list[Session]:
    """Все сессии. Только для внутренней админки."""
    return store.list_sessions(active_only=active)


@router.get("/admin/archive", tags=[TAG_ADMIN], summary="Архив для админки")
def admin_archive() -> list[dict]:
    """Сессии, у которых есть запись выхода или исходный файл."""
    items = []
    for session in store.list_sessions(active_only=False):
        if files.recording_file(session.session_id):
            items.append({"session": session, "kind": "recording"})
        elif session.video:
            items.append({"session": session, "kind": "source"})
    return items


@router.get("/admin/sessions/{session_id}", tags=[TAG_ADMIN], summary="Сессия для админки")
def admin_session(session_id: str) -> Session:
    """Одна сессия любого клиента. Только для внутренней админки."""
    return _session_or_404(session_id)


@router.get("/admin/events", tags=[TAG_ADMIN], summary="События для админки")
def admin_events(
    session_id: Annotated[str, Query(description="Идентификатор сессии")],
    since: Annotated[
        float, Query(description="Только события новее этого времени, unix-секунды")
    ] = 0,
) -> list[Event]:
    """События любой сессии. Только для внутренней админки."""
    _session_or_404(session_id)
    return store.list_events(session_id, since)
