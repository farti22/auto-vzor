# POST /frames: analyzer, render, SQLite, outstream.

import logging

import requests

from contracts.schemas import DetectionResult, Event
from core.config import ANALYZER_URL
from services import outstream, render, store

log = logging.getLogger("frames")
last: dict[str, DetectionResult] = {}
previews: dict[str, bytes] = {}
_session = requests.Session()


def accept(result: DetectionResult, preview: bytes) -> list[Event]:
    last[result.session_id] = result
    try:
        response = _session.post(
            f"{ANALYZER_URL}/frames",
            json=result.model_dump(),
            timeout=5,
        )
        response.raise_for_status()
        events = [Event.model_validate(item) for item in response.json()]
    except requests.RequestException:
        log.exception("Анализатор не ответил")
        events = []

    store.add_events(events)
    if preview:
        recent = store.list_events(result.session_id, since=result.timestamp - 3)
        picture = render.compose(preview, result, recent)
        previews[result.session_id] = picture
        outstream.push(result.session_id, picture)
    return events


def last_result(session_id: str) -> DetectionResult | None:
    return last.get(session_id)


def preview(session_id: str) -> bytes | None:
    return previews.get(session_id)
