# Архив: завершённые сессии. Видео + таймлайн с событиями

import streamlit as st
import streamlit.components.v1 as components

from core.config import DATA_DIR, SERVER_PUBLIC_URL
from services.backend import Backend
from utils import archive_player

_RECORDINGS_DIR = DATA_DIR / "recordings"


def _entries(sessions: list[dict]) -> list[tuple[dict, str, str]]:
    """(сессия, URL видео, что это) — только то, что реально можно проиграть."""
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


def render(backend: Backend) -> None:
    sessions = backend.sessions(active=False)
    entries = _entries(sessions)
    if not entries:
        st.info("Архив пуст: завершённых сессий с видео нет")
        return

    labels = {
        f"{s['session_id'][:8]} · {s['source']} · {s['model']} · {kind}": (s, url)
        for s, url, kind in entries
    }
    chosen = st.selectbox("Сессия", list(labels))
    session, video_url = labels[chosen]
    events = backend.events(session["session_id"], since=0)
    st.caption(f"Событий: {len(events)}. Клик по метке на таймлайне или по строке — переход к моменту.")
    components.html(
        archive_player.html(video_url, events, session["created_at"]),
        height=580,
    )
