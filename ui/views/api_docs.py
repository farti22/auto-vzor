# Страница API: выдача ключей (админ) + ReDoc только клиентского контракта.

import streamlit as st

from core.config import SERVER_PUBLIC_URL
from services.backend import Backend
from views import clients


def render(backend: Backend) -> None:
    tab_clients, tab_docs = st.tabs(["Клиенты и ключи", "Документация клиента"])
    with tab_clients:
        clients.render(backend)
    with tab_docs:
        _client_docs()


def _client_docs() -> None:
    base = SERVER_PUBLIC_URL.rstrip("/")
    redoc = f"{base}/docs/client"
    openapi = f"{base}/openapi/client.json"
    full_docs = f"{base}/docs"

    st.markdown(
        f"""
Документация **для внешнего интегратора** (OpenAPI, только группа «Клиент»):

- [ReDoc · API клиента]({redoc})
- [openapi/client.json]({openapi}) — для Postman / генераторов SDK

Полная схема (включая админку) для разработки: [Swagger]({full_docs})
"""
    )

    st.markdown(
        """
**Сценарий**

1. Оператор на вкладке «Клиенты и ключи» выдаёт вам `ak_test_…` или `ak_live_…`
2. `POST /streams` + заголовок `X-Api-Key` → `session_id` и URL выхода
3. `GET /events?session_id=...&since=...` — polling событий
4. `DELETE /streams/{session_id}` — закрыть сессию

Создание клиентов и ключей в клиентскую доку **не входит**.
"""
    )

    st.caption("ReDoc контракта клиента")
    st.iframe(redoc, height=720)
