# Точка входа публичного API.

import logging

from fastapi import FastAPI
from fastapi.openapi.docs import get_redoc_html
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse, JSONResponse

logging.basicConfig(level=logging.INFO)

from api.routes import TAG_ADMIN, TAG_CLIENT, TAG_INTERNAL, router
from services.store import init
from services.streams import reconcile_sessions

init()
reconcile_sessions()

_TAGS = [
    {
        "name": TAG_CLIENT,
        "description": "Для внешнего интегратора. Заголовок `X-Api-Key` (ключ выдаёт оператор).",
    },
    {
        "name": TAG_ADMIN,
        "description": "Админка: клиенты, ключи, настройки, архив. Не для внешнего API.",
    },
    {
        "name": TAG_INTERNAL,
        "description": "Служебные ручки между сервисами (detector → server).",
    },
]

app = FastAPI(
    title="АвтоВзор API",
    description=(
        "API системы помощи водителю.\n\n"
        f"Документация для интегратора: только группа **{TAG_CLIENT}** "
        "(`/docs/client`, `/openapi/client.json`).\n\n"
        "Сценарий клиента:\n"
        "1. `POST /streams` + `X-Api-Key` → `session_id` и URL выхода;\n"
        "2. `GET /events?session_id=&since=` → polling событий;\n"
        "3. `DELETE /streams/{session_id}` → закрыть сессию."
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
        "description": "Ключ клиента: ak_test_… или ak_live_…",
    }
    # Ключ в доке для клиентских ручек, кроме health/models (проверка без ключа).
    public_without_key = {"/health", "/models"}
    for path, path_item in schema.get("paths", {}).items():
        if path in public_without_key:
            continue
        for operation in path_item.values():
            if isinstance(operation, dict) and TAG_CLIENT in (operation.get("tags") or []):
                operation["security"] = [{"ApiKeyAuth": []}]
    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = _full_openapi


def _client_openapi() -> dict:
    """Схема только с тегом Клиент: для ReDoc/Postman интегратора."""
    full = _full_openapi()
    paths: dict = {}
    for path, item in full.get("paths", {}).items():
        kept = {}
        for method, operation in item.items():
            if isinstance(operation, dict) and TAG_CLIENT in (operation.get("tags") or []):
                kept[method] = operation
        if kept:
            paths[path] = kept
    return {
        "openapi": full.get("openapi", "3.1.0"),
        "info": {
            "title": "АвтоВзор · API клиента",
            "version": full["info"]["version"],
            "description": (
                "Контракт внешнего интегратора. Ключ `X-Api-Key` выдаёт оператор "
                "(не создавайте клиентов через API)."
            ),
        },
        "paths": paths,
        "components": {
            "schemas": full.get("components", {}).get("schemas", {}),
            "securitySchemes": full.get("components", {}).get("securitySchemes", {}),
        },
        "tags": [tag for tag in _TAGS if tag["name"] == TAG_CLIENT],
    }


@app.get("/openapi/client.json", include_in_schema=False)
def openapi_client() -> JSONResponse:
    return JSONResponse(_client_openapi())


@app.get("/docs/client", include_in_schema=False)
def redoc_client() -> HTMLResponse:
    return get_redoc_html(
        openapi_url="/openapi/client.json",
        title="АвтоВзор · API клиента",
    )
