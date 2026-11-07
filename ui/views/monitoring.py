# Мониторинг: графики по событиям активных сессий + грид их видео.
# Графики — компактная сетка 4 в ряд, живут во фрагменте с автообновлением;
# грид видео не трогаем, чтобы не перезапускать WebRTC-плееры при каждом тике.

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from services.backend import Backend
from utils import player

_CHART_HEIGHT = 220


def render(backend: Backend) -> None:
    sessions = backend.sessions()
    if not sessions:
        st.info("Активных потоков нет")
        return

    graphs(backend, sessions)

    st.subheader("Активные потоки")
    cols = st.columns(3)
    for index, session in enumerate(sessions):
        with cols[index % 3]:
            st.caption(f"{session['session_id'][:8]} · {session['source']} · {session['model']}")
            components.html(player.webrtc_html(session["output_webrtc"], height=240))
            st.code(session["output_hls"], language=None)


@st.fragment(run_every=5.0)
def graphs(backend: Backend, sessions: list[dict]) -> None:
    rows = []
    track_counts = []
    for session in sessions:
        session_id = session["session_id"]
        rows.extend(backend.events(session_id, since=0))
        response = backend.detections(session_id)
        tracks = len(response.json()["detections"]) if response.ok else 0
        track_counts.append({"сессия": session_id[:8], "треки": tracks})

    col_tracks, col_types, col_sessions, col_dynamic = st.columns(4)

    with col_tracks:
        st.caption("Треки на последнем кадре")
        st.bar_chart(pd.DataFrame(track_counts).set_index("сессия"), height=_CHART_HEIGHT)

    if not rows:
        with col_types:
            st.caption("Событий пока нет")
        return
    events = pd.DataFrame(rows)

    with col_types:
        st.caption("События по типам")
        st.bar_chart(events.groupby("type").size(), height=_CHART_HEIGHT)

    with col_sessions:
        st.caption("События по сессиям")
        st.bar_chart(
            events.assign(сессия=events["session_id"].str[:8]).groupby("сессия").size(),
            height=_CHART_HEIGHT,
        )

    with col_dynamic:
        st.caption("Динамика по минутам")
        events["минута"] = pd.to_datetime(events["timestamp"], unit="s").dt.floor("min")
        by_minute = events.groupby(["минута", "type"]).size().unstack(fill_value=0)
        st.bar_chart(by_minute, height=_CHART_HEIGHT)
