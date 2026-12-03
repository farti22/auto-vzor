# API-ключ внешнего клиента: заголовок X-Api-Key.

from typing import Annotated

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from services import clients

api_key_header = APIKeyHeader(
    name="X-Api-Key",
    auto_error=False,
    description="Ключ клиента (ak_test_… / ak_live_…). Выпускается в админке.",
)


def optional_client(
    raw: Annotated[str | None, Security(api_key_header)] = None,
) -> dict | None:
    """Если заголовка нет: UI/демо. Если есть, но ключ битый: 401."""
    if not raw:
        return None
    found = clients.resolve(raw)
    if found is None:
        raise HTTPException(401, "Неверный или отозванный API-ключ")
    return found
