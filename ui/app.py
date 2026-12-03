# Референсный клиент. Водитель: ?session= или SESSION_ID открывает свой экран без админки.
# Иначе: главная, отладка, наблюдаемость, записи, API, настройки.

import streamlit as st

from core.config import SESSION_ID
from services.backend import Backend
from views import admin, api_docs, archive, home, monitoring, output
from views import settings as settings_view

st.set_page_config(page_title="АвтоВзор", layout="wide")

backend = Backend()
session_id = st.query_params.get("session") or SESSION_ID


def home_page() -> None:
    home.render(backend)


def testing_page() -> None:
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
        st.Page(home_page, title="Главная", icon="🏠", default=True),
        st.Page(testing_page, title="Отладка", icon="🧪"),
        st.Page(observability_page, title="Наблюдаемость", icon="📈"),
        st.Page(archive_page, title="Записи", icon="🗃️"),
        st.Page(api_page, title="API", icon="📜"),
        st.Page(settings_page, title="Настройки", icon="⚙️"),
    ]
    st.navigation(pages).run()
