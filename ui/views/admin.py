# Регистрация потока, WebRTC/HLS-ссылки и JSON детектора/событий.

import streamlit as st
import streamlit.components.v1 as components

from core.config import VIDEO_SUFFIXES, VIDEOS_DIR
from services.backend import Backend
from utils import player
from utils.corridor import corridor_banner
from utils.session import session_label
from utils.video import save_upload


def render(backend: Backend) -> None:
    st.subheader("Новый поток")
    source = st.radio("Источник", ("file", "stream"), horizontal=True)
    models = backend.models()
    if not models:
        st.warning("Модели ещё не подключены")
        return
    model = st.selectbox("Модель", models)
    car_id = st.text_input(
        "ID автомобиля",
        placeholder="demo-1",
        help="Метка машины: по ней в архиве фильтруются записи. Пусто: сессия без машины.",
    )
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
        result = backend.register(
            source,
            video=video,
            rtsp_url=rtsp_url,
            model=model,
            car_id=car_id,
        )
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

    if st.session_state.pop("forget_session_pick", False):
        st.session_state.pop("session_pick", None)
    labels = {item["session_id"]: session_label(item) for item in sessions}
    session_id = st.selectbox(
        "Сессии",
        list(labels),
        format_func=lambda key: labels[key],
        key="session_pick",
    )
    if st.button("Остановить", help="Удалить сессию и её события"):
        error = backend.stop(session_id)
        if error:
            st.error(error)
        else:
            st.session_state["forget_session_pick"] = True
            st.rerun()
    chosen = next(item for item in sessions if item["session_id"] == session_id)
    corridor_status(backend, session_id)
    st.code(chosen["output_hls"], language=None)
    st.code(chosen["output_webrtc"], language=None)
    components.html(player.webrtc_html(chosen["output_webrtc"]), height=460)
    live(backend, session_id)


@st.fragment(run_every=2.0)
def corridor_status(backend: Backend, session_id: str) -> None:
    response = backend.detections(session_id)
    corridor_banner(response.json() if response.ok else None)


@st.fragment(run_every=2.0)
def live(backend: Backend, session_id: str) -> None:
    if st.session_state.get("live_session") != session_id:
        st.session_state["live_session"] = session_id
        st.session_state[f"events_since_{session_id}"] = 0.0

    detections = backend.detections(session_id)
    if detections.ok:
        st.subheader("Детектор")
        st.json(detections.json())
    else:
        st.caption("Детекций пока нет")

    since_key = f"events_since_{session_id}"
    since = float(st.session_state.get(since_key, 0))
    events = backend.events(session_id, since=since)
    if events:
        st.session_state[since_key] = events[-1]["timestamp"]
    st.subheader("События")
    st.json(events)
