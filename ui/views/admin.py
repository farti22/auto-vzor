# Регистрация потока, HLS и JSON детектора/событий.

import streamlit as st
import streamlit.components.v1 as components

from core.config import VIDEO_SUFFIXES, VIDEOS_DIR
from services.backend import Backend
from utils import player
from utils.player import html
from utils.video import save_upload


def render(backend: Backend) -> None:
    st.subheader("Новый поток")
    source = st.radio("Источник", ("file", "stream"), horizontal=True)
    models = backend.models()
    if not models:
        st.warning("Модели ещё не подключены")
        return
    model = st.selectbox("Модель", models)
    video = ""
    rtsp_url = ""

    if source == "file":
        uploaded = st.file_uploader("Видео", type=[s.lstrip(".") for s in VIDEO_SUFFIXES])
        video = save_upload(uploaded) or ""
        if video:
            st.video(str(VIDEOS_DIR / video))
    else:
        rtsp_url = st.text_input("RTSP URL", placeholder="rtsp://mediamtx:8554/phone")

    if st.button("Зарегистрировать"):
        result = backend.register(source, video=video, rtsp_url=rtsp_url, model=model)
        if isinstance(result, str):
            st.error(result)
        else:
            st.success(f"session_id={result['session_id']}")
            st.caption(result.get("output_hls", ""))
            st.caption(f"Водитель: ?session={result['session_id']}")

    sessions = backend.sessions()
    if not sessions:
        st.info("Потоков пока нет")
        return

    labels = {
        item["session_id"]: f"{item['session_id'][:8]} · {item['source']} · {item['model']}"
        for item in sessions
    }
    session_id = st.selectbox("Сессии", list(labels), format_func=lambda key: labels[key])
    chosen = next(item for item in sessions if item["session_id"] == session_id)
    st.caption(f"HLS (~2-4 с): {chosen['output_hls']}")
    components.html(html(chosen["output_hls"]), height=440)
    st.caption(f"WebRTC (~0.3-0.5 с): {chosen['output_webrtc']}")
    components.html(player.webrtc_html(chosen["output_webrtc"]), height=460)
    live(backend, session_id)


@st.fragment(run_every=2.0)
def live(backend: Backend, session_id: str) -> None:
    if st.session_state.get("live_session") != session_id:
        st.session_state["live_session"] = session_id
        st.session_state.pop("detections_idle", None)
        st.session_state[f"events_since_{session_id}"] = 0.0

    if not st.session_state.get("detections_idle"):
        detections = backend.detections(session_id)
        if detections.ok:
            st.subheader("Детектор")
            st.json(detections.json())
        else:
            st.session_state["detections_idle"] = True

    since_key = f"events_since_{session_id}"
    since = float(st.session_state.get(since_key, 0))
    events = backend.events(session_id, since=since)
    if events:
        st.session_state[since_key] = events[-1]["timestamp"]
    st.subheader("События")
    st.json(events)
