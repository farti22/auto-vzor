# Архив: завершённые сессии. Видео + таймлайн с событиями.
# Записи делятся по машине: без фильтра в списке не найти нужную сессию.

import streamlit as st
import streamlit.components.v1 as components

from core.config import DATA_DIR, SERVER_PUBLIC_URL
from services.backend import Backend
from utils import archive_player
from utils.session import session_label

_RECORDINGS_DIR = DATA_DIR / "recordings"


def _entries(sessions: list[dict]) -> list[tuple[dict, str, str]]:
    """(сессия, URL видео, что это): только то, что реально можно проиграть."""
    entries = []
    for session in sessions:
        folder = _RECORDINGS_DIR / f"{session['session_id']}_out"
        if folder.is_dir() and any(folder.glob("*.mp4")):
            url = f"{SERVER_PUBLIC_URL}/recordings/{session['session_id']}"
            entries.append((session, url, "запись выхода"))
        elif session["video"]:
            url = f"{SERVER_PUBLIC_URL}/videos/{session['video']}"
            entries.append((session, url, "исходник"))
    return entries


def _by_car(entries: list[tuple[dict, str, str]]) -> list[tuple[dict, str, str]]:
    cars = sorted({session["car_id"] for session, _, _ in entries if session.get("car_id")})
    has_blank = any(not session.get("car_id") for session, _, _ in entries)
    options = ["Все", *cars]
    if has_blank and cars:
        options.append("Без машины")
    if len(options) == 1:
        return entries
    picked = st.selectbox("Машина", options)
    if picked == "Все":
        return entries
    if picked == "Без машины":
        return [item for item in entries if not item[0].get("car_id")]
    return [item for item in entries if item[0].get("car_id") == picked]


def render(backend: Backend) -> None:
    sessions = backend.sessions(active=False)
    entries = _by_car(_entries(sessions))
    if not entries:
        st.info("Архив пуст: завершённых сессий с видео нет")
        return

    labels = {
        session["session_id"]: (session, url, session_label(session, kind))
        for session, url, kind in entries
    }
    chosen_id = st.selectbox("Сессия", list(labels), format_func=lambda key: labels[key][2])
    session, video_url, _ = labels[chosen_id]
    events = backend.events(session["session_id"], since=0)
    st.caption(
        f"Событий: {len(events)}. Клик по метке на таймлайне или по строке: переход к моменту."
    )
    components.html(
        archive_player.html(video_url, events, session["created_at"]),
        height=580,
    )
