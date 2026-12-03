# Экран потребителя потока: только WebRTC-плеер; HLS остаётся ссылкой на случай
# плееров без WebRTC. События машина берёт через GET /events.

import streamlit as st

from services.backend import Backend
from utils.corridor import corridor_banner


@st.fragment(run_every=2.0)
def _status(backend: Backend, session_id: str) -> None:
    response = backend.detections(session_id)
    corridor_banner(response.json() if response.ok else None)


def render(backend: Backend, session_id: str) -> None:
    session = backend.session(session_id)
    if not session:
        st.error("Сессия не найдена")
        return
    _status(backend, session_id)
    st.markdown(session["output_webrtc"])
    st.iframe(session["output_webrtc"], height=460)
    st.markdown(session["output_hls"])
    st.caption("События для системы: GET /events?session_id=")
