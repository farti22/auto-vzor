# Наблюдаемость: задержка кадра, время этапов и хвост лог-файлов.

import altair as alt
import pandas as pd
import streamlit as st

from services.backend import Backend

_WINDOWS = {"1 мин": 1, "5 мин": 5, "10 мин": 10, "30 мин": 30, "1 ч": 60, "сутки": 24 * 60}
_LOG_LIMITS = [50, 100, 200, 300, 500]

# (service, point, подпись). Порядок как у кадра по пайплайну.
_LAG_STAGES = [
    ("detector", "source_lag", "[detector] После обработки"),
    ("server", "source_lag", "[server] Кадр принят"),
    ("outstream", "source_lag", "[server] Перед записью в ffmpeg"),
]
_WORK_STAGES = [
    ("detector", "yolo.preprocess", "[detector] YOLO: подготовка"),
    ("detector", "yolo.inference", "[detector] YOLO: инференс"),
    ("detector", "yolo.postprocess", "[detector] YOLO: разбор"),
    ("detector", "twinlite", "[detector] TwinLite (полоса)"),
    ("detector", "jpeg", "[detector] JPEG кадра"),
    ("detector", "send_to_server", "[Транспорт или Сеть] Отправка на server"),
    ("server", "detector->server", "[Транспорт или Сеть] Доставка на server"),
    ("server", "analyzer_http", "[analyzer] Запрос"),
    ("server", "store+render+push", "[server] Рендер и выдача кадра"),
    ("outstream", "accept->ffmpeg", "[server] Очередь до ffmpeg"),
    ("outstream", "encode", "[server] Кодирование выхода"),
]


def render(backend: Backend) -> None:
    tab_metrics, tab_logs = st.tabs(["Метрики", "Логи"])
    with tab_metrics:
        _metrics(backend)
    with tab_logs:
        _logs(backend)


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
    resources = payload.get("resources") or []
    series = payload.get("resource_series") or []
    if not lag_rows and not work_rows and not resources:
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
        st.altair_chart(_work_pie(work), width="stretch")
        st.dataframe(_highlight_top(work), width="stretch", hide_index=True)

    if resources:
        _resources(resources, series)


def _resources(rows: list[dict], series: list[dict]) -> None:
    """CPU, память и GPU по сервисам за выбранное окно."""
    st.markdown("**Нагрузка**")
    st.caption("CPU: 100% это одно ядро. Память: RSS процесса вместе с ffmpeg.")
    has_gpu = any("gpu" in row for row in rows)
    table = []
    for row in rows:
        item = {
            "сервис": row["service"],
            "CPU %": round(row.get("cpu", 0.0), 1),
            "CPU max": round(row.get("cpu_max", 0.0), 1),
            "RAM МБ": round(row.get("rss_mb", 0.0), 1),
            "RAM max": round(row.get("rss_mb_max", 0.0), 1),
        }
        if has_gpu:
            item["GPU %"] = round(row["gpu"], 1) if "gpu" in row else None
            item["GPU МБ"] = round(row["gpu_mem_mb"], 1) if "gpu_mem_mb" in row else None
        table.append(item)
    st.dataframe(pd.DataFrame(table), width="stretch", hide_index=True)
    if not series:
        return
    frame = pd.DataFrame(series)
    frame["время"] = pd.to_datetime(frame["ts"], unit="s")
    cpu, ram = st.columns(2)
    with cpu:
        st.altair_chart(_load_chart(frame, "cpu", "CPU %"), width="stretch")
    with ram:
        st.altair_chart(_load_chart(frame, "rss_mb", "RAM МБ"), width="stretch")
    if has_gpu and "gpu" in frame:
        st.altair_chart(_load_chart(frame.dropna(subset=["gpu"]), "gpu", "GPU %"), width="stretch")


def _load_chart(frame: pd.DataFrame, field: str, title: str) -> alt.Chart:
    data = frame.dropna(subset=[field])
    return (
        alt.Chart(data)
        .mark_line()
        .encode(
            x=alt.X("время:T", title=None),
            y=alt.Y(f"{field}:Q", title=title),
            color=alt.Color("service:N", title=None),
        )
        .properties(height=180)
    )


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


def _work_pie(work: pd.DataFrame) -> alt.Chart:
    """Круг: доля среднего времени этапа от суммы avg."""
    data = work.loc[work["avg"] > 0, ["этап", "avg", "доля %"]].copy()
    data["метка"] = data["доля %"].map(lambda value: f"{value:.0f}%")
    data["легенда"] = [
        f"{name}  {share:.0f}%" for name, share in zip(data["этап"], data["доля %"], strict=True)
    ]
    base = alt.Chart(data).encode(
        theta=alt.Theta("avg:Q", stack=True),
        color=alt.Color(
            "легенда:N",
            legend=alt.Legend(title=None, orient="bottom", columns=2, labelLimit=360),
            sort=list(data["легенда"]),
        ),
        tooltip=[
            alt.Tooltip("этап:N", title="Этап"),
            alt.Tooltip("avg:Q", title="avg, мс", format=".1f"),
            alt.Tooltip("доля %:Q", title="Доля, %", format=".1f"),
        ],
    )
    pie = base.mark_arc(outerRadius=130)
    labels = (
        alt.Chart(data.loc[data["доля %"] >= 5])
        .mark_text(radius=152, size=14)
        .encode(
            theta=alt.Theta("avg:Q", stack=True),
            text="метка:N",
        )
    )
    return (pie + labels).properties(height=400)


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


def _logs(backend: Backend) -> None:
    service, level, limit = st.columns(3)
    with service:
        st.selectbox("Сервис", ["все", "server", "detector"], key="log_service")
    with level:
        st.selectbox("Уровень", ["все", "INFO", "WARNING", "ERROR"], key="log_level")
    with limit:
        st.selectbox("Последние", _LOG_LIMITS, index=3, key="log_limit")
    st.checkbox("Обновлять", value=True, key="log_auto")
    if st.session_state.get("log_auto", True):
        _logs_live(backend)
    else:
        _logs_table(backend)


@st.fragment(run_every=2.0)
def _logs_live(backend: Backend) -> None:
    _logs_table(backend)


def _logs_table(backend: Backend) -> None:
    picked_service = st.session_state.get("log_service", "все")
    picked_level = st.session_state.get("log_level", "все")
    rows = backend.logs(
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
