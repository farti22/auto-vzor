# Демо: слева запуск сессии, справа плеер и события.

from pathlib import Path

import pandas as pd
import streamlit as st

from services.backend import Backend
from utils.clock import format_ts
from utils.session import session_label

_EVENT_FEED_MAX = 40


def render(backend: Backend) -> None:
    models = backend.models()
    if not models:
        st.warning("Модели ещё не подключены")
        return

    sessions = backend.sessions()
    left, right = st.columns([1, 2], gap="large")
    with left:
        _launch(backend, models)
        _debug(backend)
        _sessions(backend, sessions)
    with right:
        session_id = st.session_state.get("session_pick")
        by_id = {item["session_id"]: item for item in sessions}
        if session_id not in by_id:
            _blank()
            return
        _watch(backend, by_id[session_id])


def _launch(backend: Backend, models: list[str]) -> None:
    st.subheader("Запуск")
    source = st.radio("Источник", ("file", "stream"), horizontal=True, key="test_source")
    model = st.selectbox("Модель", models, key="test_model")
    car_id = st.text_input(
        "ID автомобиля",
        placeholder="demo-1",
        help="Метка для архива. Можно оставить пустым.",
        key="test_car_id",
    )
    video = ""
    rtsp_url = ""
    if source == "file":
        uploaded = st.file_uploader(
            "Видео",
            type=["mp4", "avi", "mkv", "webm", "mov"],
            key="test_upload",
        )
        if uploaded is not None:
            stamp = f"{uploaded.name}:{uploaded.size}"
            if st.session_state.get("uploaded_video") != stamp:
                error = backend.upload_video(uploaded)
                if error:
                    st.error(error)
                else:
                    st.session_state["uploaded_video"] = stamp
            if st.session_state.get("uploaded_video") == stamp:
                video = Path(uploaded.name).name
                st.video(uploaded)
    else:
        rtsp_url = st.text_input(
            "RTSP URL",
            placeholder="rtsp://mediamtx:8554/phone",
            key="test_rtsp",
        )

    if st.button("Запустить", type="primary"):
        if source == "file" and not video:
            st.error("Загрузите видео")
            return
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
            st.session_state["session_pick"] = result["session_id"]
            st.session_state.pop(f"events_feed_{result['session_id']}", None)
            st.session_state.pop(f"events_since_{result['session_id']}", None)
            st.rerun()


def _debug(backend: Backend) -> None:
    items = [item for item in backend.settings() if item["key"].startswith("debug.")]
    if not items:
        return
    st.subheader("Дебаг")
    payload = {}
    for item in items:
        widget = f"demo_{item['key']}"
        if widget not in st.session_state:
            st.session_state[widget] = bool(item["current"])
        st.checkbox(item["ru_name"], key=widget)
        payload[item["key"]] = st.session_state[widget]
    current = {item["key"]: bool(item["current"]) for item in items}
    if payload == current:
        return
    result = backend.save_settings(payload)
    if isinstance(result, str):
        st.error(result)


def _sessions(backend: Backend, sessions: list[dict]) -> None:
    st.subheader("Сессии")
    if st.session_state.pop("forget_session_pick", False):
        st.session_state.pop("session_pick", None)
    if not sessions:
        st.caption("Активных сессий нет")
        return

    labels = {item["session_id"]: session_label(item) for item in sessions}
    ids = list(labels)
    if st.session_state.get("session_pick") not in ids:
        st.session_state["session_pick"] = ids[0]
    session_id = st.selectbox(
        "Активная",
        ids,
        format_func=lambda key: labels[key],
        key="session_pick",
    )
    if st.button("Остановить", help="Удалить сессию и её события"):
        error = backend.stop(session_id)
        if error:
            st.error(error)
        else:
            st.session_state["forget_session_pick"] = True
            st.session_state.pop(f"events_feed_{session_id}", None)
            st.session_state.pop(f"events_since_{session_id}", None)
            st.rerun()


def _blank() -> None:
    st.iframe(
        "<!doctype html><html><body style='margin:0;background:#000'></body></html>",
        height=420,
    )
    _event_table(pd.DataFrame({"Время": [], "Сообщение": []}))


def _watch(backend: Backend, session: dict) -> None:
    session_id = session["session_id"]
    st.iframe(session["output_webrtc"], height=420)
    live(backend, session_id)
    with st.expander("Ссылки для проверки"):
        st.text_input("WebRTC", value=session["output_webrtc"], disabled=True)
        st.text_input(
            "Экран водителя",
            value=f"?session={session_id}",
            disabled=True,
        )


@st.fragment(run_every=2.0)
def live(backend: Backend, session_id: str) -> None:
    if st.session_state.get("live_session") != session_id:
        st.session_state["live_session"] = session_id
        st.session_state[f"events_since_{session_id}"] = 0.0
        st.session_state[f"events_feed_{session_id}"] = []

    since_key = f"events_since_{session_id}"
    feed_key = f"events_feed_{session_id}"
    since = float(st.session_state.get(since_key, 0))
    batch = backend.events(session_id, since=since)
    feed: list[dict] = list(st.session_state.get(feed_key) or [])
    if batch:
        st.session_state[since_key] = batch[-1]["timestamp"]
        feed.extend(batch)
        feed = feed[-_EVENT_FEED_MAX:]
        st.session_state[feed_key] = feed

    if not feed:
        st.markdown("##### События")
        st.caption("Пока тихо")
        return
    _event_table(
        pd.DataFrame(
            {
                "Время": [format_ts(item.get("timestamp"), "%H:%M:%S") for item in reversed(feed)],
                "Сообщение": [item.get("message", "") for item in reversed(feed)],
            }
        )
    )


def _event_table(frame: pd.DataFrame) -> None:
    st.markdown("##### События")
    st.dataframe(frame, width="stretch", hide_index=True, height=220)
