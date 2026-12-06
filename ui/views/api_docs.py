# Клиенты и ссылки на документацию API.

import streamlit as st

from core.config import SERVER_PUBLIC_URL
from services.backend import Backend
from views import clients


def render(backend: Backend) -> None:
    base = SERVER_PUBLIC_URL.rstrip("/")
    st.markdown(
        f"[ReDoc]({base}/docs/client) и [Swagger]({base}/docs/client/swagger)"
    )
    clients.render(backend)
