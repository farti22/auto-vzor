# POST /frames: analyzer, render, SQLite, outstream.

import logging
import time

import requests

from contracts.metrics import Meter
from contracts.schemas import DetectionResult, Event
from core.config import ANALYZER_URL
from core.settings import cfg
from services import outstream, render, store

log = logging.getLogger("frames")
_meter = Meter("server", exporter=store.export_metrics)
last: dict[str, DetectionResult] = {}
previews: dict[str, bytes] = {}
_session = requests.Session()


def accept(result: DetectionResult, preview: bytes, twinlite: bytes = b"") -> list[Event]:
    accepted_at = time.time()
    _meter.add("detector->server", (accepted_at - result.timestamp) * 1000)
    last[result.session_id] = result
    started = time.perf_counter()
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
    _meter.add("analyzer_http", (time.perf_counter() - started) * 1000)

    started = time.perf_counter()
    store.add_events(events)
    if preview:
        recent = store.list_events(result.session_id, since=result.timestamp - 3)
        picture = render.compose(
            preview,
            result,
            recent,
            show_boxes=cfg.get("debug.boxes"),
            show_lane=cfg.get("debug.lane"),
            show_twinlite=cfg.get("debug.twinlite"),
            show_risk=cfg.get("debug.risk"),
            twinlite_img=twinlite or None,
        )
        previews[result.session_id] = picture
        outstream.push(result.session_id, picture)
    _meter.add("store+render+push", (time.perf_counter() - started) * 1000)
    return events


def last_result(session_id: str) -> DetectionResult | None:
    return last.get(session_id)


def preview(session_id: str) -> bytes | None:
    return previews.get(session_id)
