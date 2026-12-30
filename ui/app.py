# Демо-клиент. С ?session= открывается только экран водителя.

import streamlit as st

from core.config import DEV
from services.backend import Backend
from views import admin, api_docs, archive, monitoring, output
from views import settings as settings_view

st.set_page_config(page_title="АвтоВзор", layout="wide")

backend = Backend()
session_id = st.query_params.get("session")


def demo() -> None:
    admin.render(backend)


def settings() -> None:
    settings_view.render(backend)


def observability() -> None:
    monitoring.render(backend)


def streams() -> None:
    archive.render(backend)


def api() -> None:
    api_docs.render(backend)


if session_id:
    st.title("АвтоВзор")
    output.render(backend, session_id)
else:
    pages = []
    if DEV:
        pages.append(st.Page(demo, title="Демо", icon="🧪", default=True))
    pages.extend(
        [
            st.Page(streams, title="Потоки", icon="📺", default=not DEV),
            st.Page(observability, title="Наблюдаемость", icon="📈"),
            st.Page(api, title="Интеграции", icon="📜"),
            st.Page(settings, title="Настройки", icon="⚙️"),
        ]
    )
    st.navigation(pages).run()
