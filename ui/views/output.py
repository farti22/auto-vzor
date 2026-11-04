# Экран водителя: HLS и WebRTC рядом для сравнения задержки.
# События машина берёт через GET /events.

import streamlit as st
import streamlit.components.v1 as components

from services.backend import Backend
from utils import player
from utils.player import html


def render(backend: Backend, session_id: str) -> None:
    session = backend.session(session_id)
    if not session:
        st.error("Сессия не найдена")
        return
    st.caption(f"HLS (~2-4 с): {session['output_hls']}")
    components.html(html(session["output_hls"]), height=440)
    st.caption(f"WebRTC (~0.3-0.5 с): {session['output_webrtc']}")
    components.html(player.webrtc_html(session["output_webrtc"]), height=460)
    st.caption("События для системы: GET /events?session_id=")
