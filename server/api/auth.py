# API-ключ внешнего клиента: заголовок X-Api-Key.

from typing import Annotated

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from services import clients

api_key_header = APIKeyHeader(
    name="X-Api-Key",
    auto_error=False,
    description="Ключ клиента (key_…). Для демо задаётся DEMO_API_KEY, остальные выпускаются в админке.",
)


def require_client(
    raw: Annotated[str | None, Security(api_key_header)] = None,
) -> dict:
    """Ключ обязателен. Нет заголовка или ключ не принят: 401."""
    if not raw:
        raise HTTPException(401, "Нужен API-ключ")
    found = clients.resolve(raw)
    if found is None:
        raise HTTPException(401, "Неверный или отозванный API-ключ")
    return found
