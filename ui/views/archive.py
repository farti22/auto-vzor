# Потоки: живой выход и архив. Демо только запускает тест.

import pandas as pd
import streamlit as st

from core.config import DATA_DIR, SERVER_PUBLIC_URL
from services.backend import Backend
from utils import archive_player
from utils.clock import format_ts

_RECORDINGS_DIR = DATA_DIR / "recordings"
_SOURCE = {"file": "Файл", "stream": "RTSP"}
_ALL = "Все"


def _when(ts: float) -> str:
    return format_ts(ts, "%d.%m.%Y %H:%M")


def _car(session: dict) -> str:
    return session.get("car_id") or "Без машины"


def _source(session: dict) -> str:
    return _SOURCE.get(session.get("source", ""), session.get("source", ""))


def render(backend: Backend) -> None:
    live, stored = st.tabs(["Активные", "Архив"])
    with live:
        _live(backend)
    with stored:
        _archive(backend)


def _names(clients: list[dict]) -> dict[str, str]:
    return {item["client_id"]: item["name"] for item in clients}


def _who(session: dict, names: dict[str, str]) -> str:
    return names.get(session.get("client_id") or "") or "Без имени"


def _filters(
    prefix: str,
    clients: list[dict],
    sessions: list[dict],
    names: dict[str, str],
) -> tuple[str, str]:
    labels = sorted({item["name"] for item in clients if item.get("name")})
    client_box, car_box = st.columns(2)
    with client_box:
        client = st.selectbox("Клиент", [_ALL, *labels], key=f"{prefix}-client")
    cars = sorted(
        {_car(session) for session in sessions if client == _ALL or _who(session, names) == client}
    )
    car_key = f"{prefix}-car"
    if st.session_state.get(car_key) not in (_ALL, *cars):
        st.session_state[car_key] = _ALL
    with car_box:
        car = st.selectbox("Машина", [_ALL, *cars], key=car_key)
    return client, car


def _kept(session: dict, client: str, car: str, names: dict[str, str]) -> bool:
    if client != _ALL and _who(session, names) != client:
        return False
    return car == _ALL or _car(session) == car


def _live(backend: Backend) -> None:
    sessions = backend.admin_sessions()
    clients = backend.clients()
    names = _names(clients)
    client, car = _filters("live", clients, sessions, names)
    shown = [session for session in sessions if _kept(session, client, car, names)]
    if not sessions:
        st.info("Активных потоков нет")
        return
    if not shown:
        st.info("Ничего не найдено")
        return

    listing, player = st.columns([1, 2], gap="large")
    with listing:
        chosen = _choose(
            {
                "Машина": [_car(session) for session in shown],
                "Когда": [_when(session.get("created_at", 0)) for session in shown],
                "Источник": [_source(session) for session in shown],
            },
            "live-" + "-".join(session["session_id"] for session in shown),
        )
    with player:
        _watch(shown[chosen])


def _watch(session: dict) -> None:
    st.subheader(_car(session))
    st.caption(f"{_when(session.get('created_at', 0))}, {_source(session)}")
    st.iframe(session["output_webrtc"], height=480)
    with st.expander("Ссылка HLS"):
        st.code(session.get("output_hls") or "", language=None)


def _entries(sessions: list[dict]) -> list[tuple[dict, str, str]]:
    """Сессии, у которых есть что включить: запись выхода или исходный файл."""
    entries = []
    for session in sessions:
        name = session["session_id"]
        if _RECORDINGS_DIR.is_dir() and any(_RECORDINGS_DIR.glob(f"*/*_{name}_out.mp4")):
            url = f"{SERVER_PUBLIC_URL}/recordings/{session['session_id']}"
            entries.append((session, url, "Запись"))
        elif session["video"]:
            url = f"{SERVER_PUBLIC_URL}/videos/{session['video']}"
            entries.append((session, url, "Исходник"))
    return entries


def _archive(backend: Backend) -> None:
    entries = _entries(backend.admin_sessions(active=False))
    clients = backend.clients()
    names = _names(clients)
    client, car = _filters("archive", clients, [session for session, _, _ in entries], names)
    shown = [item for item in entries if _kept(item[0], client, car, names)]
    if not entries:
        st.info("Записей пока нет. Они появляются после сессии, если сохранилось видео.")
        return
    if not shown:
        st.info("Ничего не найдено")
        return

    listing, player = st.columns([1, 2], gap="large")
    with listing:
        chosen = _choose(
            {
                "Машина": [_car(session) for session, _, _ in shown],
                "Когда": [_when(session.get("created_at", 0)) for session, _, _ in shown],
                "Видео": [kind for _, _, kind in shown],
            },
            "archive-" + "-".join(session["session_id"] for session, _, _ in shown),
        )
    with player:
        _show(backend, shown[chosen])


def _choose(columns: dict, key: str) -> int:
    picked = st.dataframe(
        pd.DataFrame(columns),
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row-required",
        key=key,
    )
    selected = picked.selection.rows
    return selected[0] if selected else 0


def _show(backend: Backend, item: tuple[dict, str, str]) -> None:
    session, video_url, kind = item
    events = backend.admin_events(session["session_id"], since=0)
    st.subheader(_car(session))
    st.caption(f"{_when(session.get('created_at', 0))}, {kind}, событий {len(events)}")
    st.iframe(archive_player.html(video_url, events, session["created_at"]), height=720)
