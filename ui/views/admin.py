# Отладка: слева запуск сессии, справа плеер и сводка.

from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from core.config import VIDEO_SUFFIXES, VIDEOS_DIR
from services.backend import Backend
from utils.corridor import corridor_banner
from utils.session import session_label
from utils.video import save_upload

_CLS = {"person": "Человек", "vehicle": "Машина", "obstacle": "Препятствие"}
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
        _sessions(backend, sessions)
    with right:
        session_id = st.session_state.get("session_pick")
        by_id = {item["session_id"]: item for item in sessions}
        if session_id not in by_id:
            st.info("Запустите поток слева: здесь появится картинка и события.")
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
            type=[s.lstrip(".") for s in VIDEO_SUFFIXES],
            key="test_upload",
        )
        video = save_upload(uploaded) or ""
        if video:
            st.video(str(VIDEOS_DIR / video))
    else:
        rtsp_url = st.text_input(
            "RTSP URL",
            placeholder="rtsp://mediamtx:8554/phone",
            key="test_rtsp",
        )

    if st.button("Запустить", type="primary"):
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


def _watch(backend: Backend, session: dict) -> None:
    session_id = session["session_id"]
    corridor_status(backend, session_id)
    st.iframe(session["output_webrtc"], height=420)
    live(backend, session_id)
    with st.expander("Ссылки для проверки"):
        st.text_input("WebRTC", value=session["output_webrtc"], disabled=True)
        st.text_input("HLS", value=session["output_hls"], disabled=True)
        st.text_input(
            "Экран водителя",
            value=f"?session={session_id}",
            disabled=True,
        )


@st.fragment(run_every=2.0)
def corridor_status(backend: Backend, session_id: str) -> None:
    response = backend.detections(session_id)
    corridor_banner(response.json() if response.ok else None)


@st.fragment(run_every=2.0)
def live(backend: Backend, session_id: str) -> None:
    if st.session_state.get("live_session") != session_id:
        st.session_state["live_session"] = session_id
        st.session_state[f"events_since_{session_id}"] = 0.0
        st.session_state[f"events_feed_{session_id}"] = []

    payload = None
    detections = backend.detections(session_id)
    if detections.ok:
        payload = detections.json()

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

    tracks = payload.get("detections") or [] if payload else []
    yolo = float(payload.get("yolo_ms") or 0) if payload else 0.0
    c1, c2, c3 = st.columns(3)
    c1.metric("Треки", len(tracks))
    c2.metric("YOLO, мс", f"{yolo:.0f}" if yolo else "—")
    c3.metric("События в ленте", len(feed))

    st.markdown("##### События")
    if feed:
        rows = [
            {
                "время": _fmt_ts(item.get("timestamp")),
                "тип": item.get("type", ""),
                "сообщение": item.get("message", ""),
                "track": item.get("track_id", ""),
            }
            for item in reversed(feed)
        ]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True, height=220)
    else:
        st.caption("Пока тихо")

    st.markdown("##### Объекты на кадре")
    if tracks:
        brief = [
            f"{_CLS.get(item.get('cls'), item.get('cls'))} "
            f"#{item.get('track_id')} · {float(item.get('conf') or 0):.0%}"
            for item in tracks
        ]
        st.write(" · ".join(brief))
    else:
        st.caption("Пусто")

    with st.expander("Сырой JSON детектора"):
        if payload is not None:
            st.json(payload)
        else:
            st.caption("Детекций пока нет")


def _fmt_ts(value) -> str:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).astimezone().strftime("%H:%M:%S")
    except (TypeError, ValueError, OSError):
        return ""
