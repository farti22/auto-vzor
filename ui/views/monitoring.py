# Мониторинг: графики по событиям активных сессий + грид их видео.
# Графики: компактная сетка 4 в ряд, живут во фрагменте с автообновлением;
# грид видео не трогаем, чтобы не перезапускать WebRTC-плееры при каждом тике.

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from services.backend import Backend
from utils import player
from utils.session import session_label

_CHART_HEIGHT = 220
_STAGE_CHART_HEIGHT = 300
# Сколько минут суммировать. Дольше суток сервер уже не хранит.
_WINDOWS = {"1 мин": 1, "5 мин": 5, "10 мин": 10, "30 мин": 30, "1 ч": 60, "сутки": 24 * 60}
# Суммируемые этапы одного прохода кадра: service · point, сверху вниз стека.
_PIPELINE_STAGES = [
    ("detector", "yolo+tracker"),
    ("detector", "twinlite"),
    ("detector", "send_to_server"),
    ("server", "detector->server"),
    ("server", "analyzer_http"),
    ("server", "store+render+push"),
    ("outstream", "accept->ffmpeg"),
]


def render(backend: Backend) -> None:
    sessions = backend.sessions()
    stage_charts(backend)
    if not sessions:
        st.info("Активных потоков нет")
        return

    graphs(backend, sessions)

    st.subheader("Активные потоки")
    cols = st.columns(3)
    for index, session in enumerate(sessions):
        with cols[index % 3]:
            st.caption(session_label(session))
            response = backend.detections(session["session_id"])
            if response.ok and not response.json().get("corridor_ready", True):
                st.warning("Ищем свою полосу")
            components.html(player.webrtc_html(session["output_webrtc"], height=240))
            st.code(session["output_hls"], language=None)


@st.fragment(run_every=5.0)
def stage_charts(backend: Backend) -> None:
    """Сводка за выбранное окно: корзины времени, из них среднее и перцентили."""
    title, picker = st.columns([4, 1])
    with title:
        st.subheader("Время этапов, мс")
    with picker:
        window = st.selectbox("Окно", list(_WINDOWS), index=2)
    payload = backend.metrics(minutes=_WINDOWS[window])
    edges = payload.get("edges") or []
    by_name = {f"{item['service']} · {item['point']}": item for item in payload.get("stages") or []}
    order = [
        f"{service} · {point}"
        for service, point in _PIPELINE_STAGES
        if f"{service} · {point}" in by_name
    ]
    if not order:
        st.caption("Метрик пока нет")
        return
    stats = pd.DataFrame(
        [
            {
                "этап": name,
                "n": by_name[name]["n"],
                "avg": round(by_name[name]["avg"], 1),
                "p50": round(by_name[name]["p50"], 1),
                "p95": round(by_name[name]["p95"], 1),
                "max": round(by_name[name]["max"], 1),
            }
            for name in order
        ]
    ).set_index("этап")
    st.bar_chart(stats[["avg", "p95"]], height=_STAGE_CHART_HEIGHT)
    st.dataframe(stats)
    if not edges:
        return
    labels = [f"≤{int(edge)}" for edge in edges] + [f">{int(edges[-1])}"]
    columns = {}
    for name in order:
        counts = by_name[name]["counts"]
        total = sum(counts) or 1
        columns[name] = [round(count / total * 100, 1) for count in counts]
    st.caption("Распределение, % замеров этапа")
    st.bar_chart(pd.DataFrame(columns, index=labels), height=_STAGE_CHART_HEIGHT)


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
