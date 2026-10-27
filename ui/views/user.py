# Режим водителя: видео, поток, предупреждения. Без выбора модели.

import streamlit as st

from core.config import EVENT_TEXT, VIDEO_SUFFIXES, VIDEOS_DIR
from services.backend import Backend
from utils.video import save_upload


def render(backend: Backend, session_id: str, models: list[str]) -> None:
    uploaded = st.file_uploader("Текущее видео", type=[s.lstrip(".") for s in VIDEO_SUFFIXES])
    video = save_upload(uploaded)
    if video:
        st.video(str(VIDEOS_DIR / video))

    stream_on = st.toggle("Поток")
    default_model = models[0] if models else ""

    if not models:
        st.warning("Система ещё не готова")
    elif stream_on and not st.session_state.get("stream_on"):
        error = backend.start_session(session_id, default_model, "stream")
        if error:
            st.error(error)
        else:
            st.session_state.stream_on = True
    elif not stream_on:
        st.session_state.stream_on = False
        if video and st.button("Смотреть"):
            error = backend.start_session(session_id, default_model, "file", video)
            if error:
                st.error(error)

    if not video and not stream_on:
        st.info("Загрузите видео или включите поток")

    st.subheader("Ответ системы")
    events = backend.events(session_id)
    if events:
        for event in events:
            st.warning(EVENT_TEXT.get(event["type"], event["message"]))
    else:
        st.caption("Предупреждений нет")
