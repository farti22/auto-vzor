# Наблюдаемость: задержка кадра, время этапов и хвост лог-файлов.

import pandas as pd
import streamlit as st

from core.config import DATA_DIR
from services.backend import Backend
from utils.logs import read as read_logs

_WINDOWS = {"1 мин": 1, "5 мин": 5, "10 мин": 10, "30 мин": 30, "1 ч": 60, "сутки": 24 * 60}
_LOG_LIMITS = [50, 100, 200, 300, 500]

# (service, point, подпись). Порядок как у кадра по пайплайну.
_LAG_STAGES = [
    ("detector", "source_lag", "После обработки на детекторе"),
    ("server", "source_lag", "Когда кадр принял server"),
    ("outstream", "source_lag", "Перед записью в ffmpeg"),
]
_WORK_STAGES = [
    ("detector", "yolo.preprocess", "YOLO: подготовка"),
    ("detector", "yolo.inference", "YOLO: инференс"),
    ("detector", "yolo.postprocess", "YOLO: разбор"),
    ("detector", "twinlite", "TwinLite (полоса)"),
    ("detector", "send_to_server", "Отправка на server"),
    ("server", "detector->server", "Доставка с detector на server"),
    ("server", "analyzer_http", "Анализатор"),
    ("server", "store+render+push", "Рендер и выдача кадра"),
    ("outstream", "accept->ffmpeg", "Очередь до ffmpeg"),
]


def render(backend: Backend) -> None:
    tab_metrics, tab_logs = st.tabs(["Метрики", "Логи"])
    with tab_metrics:
        _metrics(backend)
    with tab_logs:
        _logs()


def _lookup(stages: list[dict]) -> dict[tuple[str, str], dict]:
    return {(item["service"], item["point"]): item for item in stages}


@st.fragment(run_every=5.0)
def _metrics(backend: Backend) -> None:
    """Лаг от источника и время этапов за выбранное окно."""
    head, picker = st.columns([4, 1])
    with head:
        st.caption("Сколько миллисекунд кадр проводит в пайплайне и на каком этапе.")
    with picker:
        window = st.selectbox("Окно", list(_WINDOWS), index=2, key="perf_window")

    payload = backend.metrics(minutes=_WINDOWS[window])
    by_key = _lookup(payload.get("stages") or [])
    lag_rows = _rows(_LAG_STAGES, by_key)
    work_rows = _rows(_WORK_STAGES, by_key)
    if not lag_rows and not work_rows:
        st.info("Замеров пока нет. Запустите поток и подождите около 10 секунд.")
        return

    if lag_rows:
        end = lag_rows[-1]
        avg, p50, p95, peak = st.columns(4)
        avg.metric("До выхода, мс", f"{end['avg']:.0f}")
        p50.metric("p50", f"{end['p50']:.0f}")
        p95.metric("p95", f"{end['p95']:.0f}")
        peak.metric("max", f"{end['max']:.0f}")
        st.markdown("**Лаг от источника, мс**")
        st.dataframe(_lag_table(lag_rows), width="stretch", hide_index=True)

    if work_rows:
        st.markdown("**Время этапов, мс**")
        work = _work_table(work_rows)
        st.bar_chart(work.set_index("этап")[["avg", "p95"]], height=280)
        st.dataframe(_highlight_top(work), width="stretch", hide_index=True)


def _rows(spec: list[tuple[str, str, str]], by_key: dict[tuple[str, str], dict]) -> list[dict]:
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


def _shown(value: float) -> str:
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _highlight_top(frame: pd.DataFrame):
    """Первая строка (макс. avg) выделена фоном."""

    def _paint(row: pd.Series) -> list[str]:
        if row.name == 0:
            return ["background-color: rgba(200, 72, 72, 0.28)"] * len(row)
        return [""] * len(row)

    return frame.style.apply(_paint, axis=1).format(
        _shown,
        subset=["avg", "p50", "p95", "max", "доля %"],
    )


def _logs() -> None:
    service, level, limit = st.columns(3)
    with service:
        st.selectbox("Сервис", ["все", "server", "detector"], key="log_service")
    with level:
        st.selectbox("Уровень", ["все", "INFO", "WARNING", "ERROR"], key="log_level")
    with limit:
        st.selectbox("Последние", _LOG_LIMITS, index=3, key="log_limit")
    st.checkbox("Обновлять", value=True, key="log_auto")
    if st.session_state.get("log_auto", True):
        _logs_live()
    else:
        _logs_table()


@st.fragment(run_every=2.0)
def _logs_live() -> None:
    _logs_table()


def _logs_table() -> None:
    picked_service = st.session_state.get("log_service", "все")
    picked_level = st.session_state.get("log_level", "все")
    rows = read_logs(
        DATA_DIR / "logs",
        "" if picked_service == "все" else picked_service,
        "" if picked_level == "все" else picked_level,
        st.session_state.get("log_limit", 300),
    )
    if not rows:
        st.caption("Записей пока нет")
        return
    st.dataframe(
        pd.DataFrame(
            {
                "Время": [row["time"] for row in rows],
                "Сервис": [row["service"] for row in rows],
                "Уровень": [row["level"] for row in rows],
                "Откуда": [row["logger"] for row in rows],
                "Сообщение": [row["message"] for row in rows],
            }
        ),
        hide_index=True,
        width="stretch",
        height=520,
    )
