# Экран водителя: WebRTC-плеер. HLS остаётся ссылкой.
# События забираются через GET /events.

import streamlit as st

from services.backend import Backend


def render(backend: Backend, session_id: str) -> None:
    session = backend.admin_session(session_id)
    if not session:
        st.error("Сессия не найдена")
        return
    st.markdown(session["output_webrtc"])
    st.iframe(session["output_webrtc"], height=460)
    st.markdown(session["output_hls"])
    st.caption("События для системы: GET /events?session_id=&car_id=")
