# Экран водителя: только HLS. События машина берёт через GET /events.

import streamlit as st
import streamlit.components.v1 as components

from services.backend import Backend
from utils.player import html


def render(backend: Backend, session_id: str) -> None:
    session = backend.session(session_id)
    if not session:
        st.error("Сессия не найдена")
        return
    url = session["output_hls"]
    components.html(html(url), height=440)
    st.caption("События для системы: GET /events?session_id=")
