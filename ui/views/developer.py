# Режим разработчика: выбор модели и сырой ответ сервисов.

import streamlit as st

from core.config import VIDEO_SUFFIXES, VIDEOS_DIR
from services.backend import Backend
from utils.video import save_upload


def render(backend: Backend, session_id: str, models: list[str]) -> None:
    model = st.selectbox("Модель", models)
    uploaded = st.file_uploader("Видео", type=[s.lstrip(".") for s in VIDEO_SUFFIXES])
    video = save_upload(uploaded)
    if video:
        st.video(str(VIDEOS_DIR / video))

    if not models:
        st.warning("Модели ещё не подключены")
    elif not video:
        st.info("Загрузите видео — оно сохранится и начнётся разбор")
    elif st.button("Разобрать"):
        error = backend.start_session(session_id, model, "file", video)
        if error:
            st.error(error)

    result = backend.result(session_id)
    if result.ok:
        st.subheader("Детектор")
        st.json(result.json())

    st.subheader("Анализатор")
    st.json(backend.events(session_id))
