# Референсный клиент. Водитель: ?session= или SESSION_ID открывает свой экран без админки.
# Иначе мультипейдж: Тестирование (потоки), Настройки (детектор и анализатор),
# Мониторинг (графики + грид активных потоков).

import streamlit as st

from core.config import SESSION_ID
from services.backend import Backend
from views import admin, archive, monitoring, output
from views import settings as settings_view

st.set_page_config(page_title="АвтоВзор", layout="wide")

backend = Backend()
session_id = st.query_params.get("session") or SESSION_ID


def testing_page() -> None:
    admin.render(backend)


def settings_page() -> None:
    settings_view.render(backend)


def monitoring_page() -> None:
    monitoring.render(backend)


def archive_page() -> None:
    archive.render(backend)


if session_id:
    st.title("АвтоВзор")
    output.render(backend, session_id)
else:
    pages = [
        st.Page(testing_page, title="Тестирование", icon="🧪", default=True),
        st.Page(monitoring_page, title="Мониторинг", icon="📈"),
        st.Page(archive_page, title="Архив", icon="🗃️"),
        st.Page(settings_page, title="Настройки", icon="⚙️"),
    ]
    st.navigation(pages).run()
