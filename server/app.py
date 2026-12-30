# Точка входа публичного API.

import copy
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.openapi.docs import get_redoc_html
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse, JSONResponse

logging.basicConfig(level=logging.INFO)

from api.routes import TAG_ADMIN, TAG_CLIENT, TAG_COMMON, TAG_INTERNAL, router
from contracts.load import start as start_load
from contracts.logfile import attach
from core.config import DATA_DIR
from services.store import export_metrics, init
from services.streams import reconcile_sessions

init()
reconcile_sessions()

_TAGS = [
    {
        "name": TAG_COMMON,
        "description": "Общие ручки API. Аутентификация не нужна.",
    },
    {
        "name": TAG_CLIENT,
        "description": "Запросы с заголовком `X-Api-Key`.",
    },
    {
        "name": TAG_ADMIN,
        "description": "Админка: клиенты, ключи, настройки, архив. Не для внешнего API.",
    },
    {
        "name": TAG_INTERNAL,
        "description": "Служебные ручки между сервисами: detector вызывает server.",
    },
]


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    attach(str(DATA_DIR / "logs" / "server.log"), access=True)
    start_load("server", export_metrics)
    yield


app = FastAPI(
    lifespan=_lifespan,
    title="АвтоВзор API",
    description=(
        "API системы помощи водителю.\n\n"
        f"Документация для клиента, группа **{TAG_CLIENT}**: "
        "`/docs/client`.\n\n"
        "Как ходить в API:\n"
        "1. `GET /health`, аутентификация не нужна;\n"
        "2. Остальные запросы клиента с заголовком `X-Api-Key`;\n"
        "3. `POST /streams` с `rtsp_url` и необязательным `car_id`. Сервер забирает поток через MediaMTX. В ответе `session_id` и URL выхода;\n"
        "4. `GET /sessions?car_id=`, `GET /sessions/{session_id}/detections`, "
        "`GET /events?session_id=&car_id=&since=` и `GET /cars`;\n"
        "5. `DELETE /streams/{session_id}`, закрыть свою сессию."
    ),
    version="1.0.0",
    openapi_tags=_TAGS,
)
app.include_router(router)


def _full_openapi() -> dict:
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
        tags=_TAGS,
    )
    schema.setdefault("components", {}).setdefault("securitySchemes", {})["ApiKeyAuth"] = {
        "type": "apiKey",
        "in": "header",
        "name": "X-Api-Key",
        "description": "Ключ клиента: key_…",
    }
    for path_item in schema.get("paths", {}).values():
        for operation in path_item.values():
            if isinstance(operation, dict) and TAG_CLIENT in (operation.get("tags") or []):
                operation["security"] = [{"ApiKeyAuth": []}]
    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = _full_openapi


# Подписи схем и полей в клиентской доке. Имена в JSON остаются английскими.
_SCHEMA_RU = {
    "OpenStream": "Новый поток",
    "RegisterStream": "Тестовый запуск",
    "CarTime": "Время машины",
    "Session": "Сессия",
    "Event": "Событие",
    "DetectionResult": "Разбор кадра (инференс)",
    "Health": "Проверка здоровья",
    "Detection": "Объект",
    "BBox": "Рамка",
    "Lane": "Полоса",
}
_FIELD_RU = {
    "source": "Источник",
    "video": "Файл",
    "rtsp_url": "RTSP",
    "car_id": "Машина",
    "seconds": "Секунды обработки",
    "status": "Статус",
    "session_id": "Сессия",
    "client_id": "Клиент",
    "model": "Модель",
    "created_at": "Создана",
    "finished_at": "Завершена",
    "output_rtsp": "RTSP выхода",
    "output_webrtc": "WebRTC выхода",
    "frame_id": "Номер кадра",
    "timestamp": "Время",
    "type": "Тип",
    "track_id": "Трек",
    "message": "Текст",
    "frame_w": "Ширина кадра",
    "frame_h": "Высота кадра",
    "detections": "Объекты",
    "corridor_ready": "Полоса найдена",
    "lane": "Полоса",
    "yolo_ms": "YOLO, мс",
    "captured_at": "Время кадра",
    "skip_analyze": "Без анализа",
    "cls": "Класс",
    "conf": "Уверенность",
    "bbox": "Рамка",
    "x1": "Слева",
    "y1": "Сверху",
    "x2": "Справа",
    "y2": "Снизу",
    "top": "Дальний край",
    "bottom": "Ближний край",
    "left": "Левый край",
    "right": "Правый край",
}


def _used_schemas(schemas: dict, paths: dict) -> dict:
    """Схемы, на которые ссылается клиентский контракт, с русскими подписями."""
    copied = copy.deepcopy(schemas)
    seen: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
                name = ref.rsplit("/", 1)[-1]
                if name not in seen and name in copied:
                    seen.add(name)
                    walk(copied[name])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(paths)
    used = {name: copied[name] for name in seen}
    for name, schema in used.items():
        schema["title"] = _SCHEMA_RU.get(name, schema.get("title", name))
        for field, prop in (schema.get("properties") or {}).items():
            if isinstance(prop, dict) and field in _FIELD_RU:
                prop["title"] = _FIELD_RU[field]
    return used


_CLIENT_DOC_TAGS = {TAG_COMMON, TAG_CLIENT}


def _client_openapi() -> dict:
    """Схема для клиента: проверка здоровья и ручки с ключом. Для ReDoc и Postman."""
    full = _full_openapi()
    paths: dict = {}
    for path, item in full.get("paths", {}).items():
        kept = {}
        for method, operation in item.items():
            if isinstance(operation, dict) and _CLIENT_DOC_TAGS.intersection(
                operation.get("tags") or []
            ):
                kept[method] = operation
        if kept:
            paths[path] = kept
    return {
        "openapi": full.get("openapi", "3.1.0"),
        "info": {
            "title": "АвтоВзор: API клиента",
            "version": full["info"]["version"],
            "description": (
                "Проверка здоровья, открытие RTSP-потока, свои сессии, разбор кадра, события "
                "и время работы машин, закрытие сессии. "
                "Для `GET /health` аутентификация не нужна, остальные запросы с заголовком `X-Api-Key`."
            ),
        },
        "paths": paths,
        "components": {
            "schemas": _used_schemas(full.get("components", {}).get("schemas", {}), paths),
            "securitySchemes": full.get("components", {}).get("securitySchemes", {}),
        },
        "tags": [tag for tag in _TAGS if tag["name"] in _CLIENT_DOC_TAGS],
    }


@app.get("/openapi/client.json", include_in_schema=False)
def openapi_client() -> JSONResponse:
    return JSONResponse(_client_openapi())


@app.get("/docs/client", include_in_schema=False)
def redoc_client() -> HTMLResponse:
    return get_redoc_html(
        openapi_url="/openapi/client.json",
        title="АвтоВзор: API клиента",
    )
