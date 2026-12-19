# Демо-клиент. С ?session= или SESSION_ID открывается только экран водителя.

import streamlit as st

from core.config import SESSION_ID
from services.backend import Backend
from views import admin, api_docs, archive, monitoring, output
from views import settings as settings_view

st.set_page_config(page_title="АвтоВзор", layout="wide")

backend = Backend()
session_id = st.query_params.get("session") or SESSION_ID


def demo_page() -> None:
    admin.render(backend)


def settings_page() -> None:
    settings_view.render(backend)


def observability_page() -> None:
    monitoring.render(backend)


def archive_page() -> None:
    archive.render(backend)


def api_page() -> None:
    api_docs.render(backend)


if session_id:
    st.title("АвтоВзор")
    output.render(backend, session_id)
else:
    pages = [
        st.Page(demo_page, title="Демо", icon="🧪", default=True),
        st.Page(archive_page, title="Потоки", icon="📺"),
        st.Page(observability_page, title="Наблюдаемость", icon="📈"),
        st.Page(api_page, title="Интеграции", icon="📜"),
        st.Page(settings_page, title="Настройки", icon="⚙️"),
    ]
    st.navigation(pages).run()
