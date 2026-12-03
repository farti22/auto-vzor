# Наблюдаемость: метрики продукта, производительность пайплайна, логи.
# Вкладки, чтобы не смешивать «что происходит на дороге» и «как тянет железо».

import pandas as pd
import streamlit as st

from services.backend import Backend
from utils.session import session_label

_CHART_HEIGHT = 220
_WINDOWS = {"1 мин": 1, "5 мин": 5, "10 мин": 10, "30 мин": 30, "1 ч": 60, "сутки": 24 * 60}

# (service, point, подпись) — порядок = путь кадра.
_LAG_STAGES = [
    ("detector", "source_lag", "После обработки на детекторе"),
    ("server", "source_lag", "Когда кадр принял server"),
    ("outstream", "source_lag", "Перед записью в ffmpeg"),
]
_WORK_STAGES = [
    ("detector", "yolo+tracker", "YOLO + трекер"),
    ("detector", "twinlite", "TwinLite (полоса)"),
    ("detector", "send_to_server", "Отправка на server"),
    ("server", "detector->server", "Доставка detector → server"),
    ("server", "analyzer_http", "Анализатор"),
    ("server", "store+render+push", "Рендер и выдача кадра"),
    ("outstream", "accept->ffmpeg", "Очередь → ffmpeg"),
]


def render(backend: Backend) -> None:
    tab_metrics, tab_perf, tab_logs = st.tabs(["Метрики", "Производительность", "Логи"])
    with tab_metrics:
        _product_metrics(backend)
    with tab_perf:
        _performance(backend)
    with tab_logs:
        _logs_stub()


def _product_metrics(backend: Backend) -> None:
    """События ADAS и живые потоки: что видит бизнес/диспетчер."""
    sessions = backend.sessions()
    if sessions:
        _event_graphs(backend, sessions)
    else:
        st.info("Активных потоков нет")

    st.subheader("Активные потоки")
    if not sessions:
        return
    cols = st.columns(3)
    for index, session in enumerate(sessions):
        with cols[index % 3]:
            st.caption(session_label(session))
            response = backend.detections(session["session_id"])
            if response.ok and not response.json().get("corridor_ready", True):
                st.warning("Ищем свою полосу")
            st.iframe(session["output_webrtc"], height=240)
            st.code(session["output_hls"], language=None)


@st.fragment(run_every=5.0)
def _event_graphs(backend: Backend, sessions: list[dict]) -> None:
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


def _lookup(stages: list[dict]) -> dict[tuple[str, str], dict]:
    return {(item["service"], item["point"]): item for item in stages}


@st.fragment(run_every=5.0)
def _performance(backend: Backend) -> None:
    """Лаг от источника и разбивка времени по этапам."""
    title, picker = st.columns([4, 1])
    with title:
        st.subheader("Производительность")
    with picker:
        window = st.selectbox("Окно", list(_WINDOWS), index=2, key="perf_window")

    payload = backend.metrics(minutes=_WINDOWS[window])
    by_key = _lookup(payload.get("stages") or [])
    lag_rows = _rows(_LAG_STAGES, by_key)
    work_rows = _rows(_WORK_STAGES, by_key)
    if not lag_rows and not work_rows:
        st.caption("Замеров пока нет: запустите поток и подождите ~10 с")
        return

    if lag_rows:
        st.markdown("##### Лаг от источника, мс")
        lag = _lag_table(lag_rows)
        st.dataframe(lag, width="stretch", hide_index=True)
        end = lag_rows[-1]
        st.caption(
            f"До выхода: avg {end['avg']:.0f} · p50 {end['p50']:.0f} · "
            f"p95 {end['p95']:.0f} · max {end['max']:.0f}"
        )

    if work_rows:
        st.markdown("##### Время этапов, мс")
        work = _work_table(work_rows)
        chart = work.set_index("этап")[["avg", "p95"]]
        st.bar_chart(chart, height=280)
        st.dataframe(_highlight_top(work), width="stretch", hide_index=True)


def _rows(
    spec: list[tuple[str, str, str]], by_key: dict[tuple[str, str], dict]
) -> list[dict]:
    rows = []
    for service, point, label in spec:
        item = by_key.get((service, point))
        if item is None:
            continue
        rows.append(
            {
                "label": label,
                "n": item["n"],
                "avg": item["avg"],
                "p50": item["p50"],
                "p95": item["p95"],
                "max": item["max"],
            }
        )
    return rows


def _lag_table(rows: list[dict]) -> pd.DataFrame:
    """Лаг в контрольных точках + прирост к предыдущей."""
    data = []
    prev = 0.0
    for row in rows:
        delta = row["avg"] - prev
        data.append(
            {
                "точка": row["label"],
                "avg": round(row["avg"], 1),
                "прирост": round(delta, 1),
                "p50": round(row["p50"], 1),
                "p95": round(row["p95"], 1),
                "max": round(row["max"], 1),
                "n": row["n"],
            }
        )
        prev = row["avg"]
    return pd.DataFrame(data)


def _work_table(rows: list[dict]) -> pd.DataFrame:
    """Этапы по убыванию avg, с долей от суммы avg."""
    total = sum(row["avg"] for row in rows) or 1.0
    ordered = sorted(rows, key=lambda row: row["avg"], reverse=True)
    return pd.DataFrame(
        [
            {
                "этап": row["label"],
                "avg": round(row["avg"], 1),
                "p50": round(row["p50"], 1),
                "p95": round(row["p95"], 1),
                "max": round(row["max"], 1),
                "доля %": round(100 * row["avg"] / total, 1),
                "n": row["n"],
            }
            for row in ordered
        ]
    )


def _highlight_top(frame: pd.DataFrame):
    """Первая строка (макс. avg) выделена фоном."""

    def _paint(row: pd.Series) -> list[str]:
        if row.name == 0:
            return ["background-color: rgba(200, 72, 72, 0.28)"] * len(row)
        return [""] * len(row)

    return frame.style.apply(_paint, axis=1)


def _logs_stub() -> None:
    st.subheader("Логи")
    st.caption("Журнал запросов и служебных сообщений сервисов.")
    st.info(
        "Заглушка: здесь появится лента access/app логов "
        "(метод, путь, статус, длительность) и ошибки пайплайна. "
        "Сейчас смотрите `docker compose logs -f`."
    )
    st.markdown(
        """
**Что планируется показать**

- входящие REST-запросы (без тела каждого кадра `/frames`)
- ошибки detector / analyzer / outstream
- фильтр по сервису и уровню
"""
    )
