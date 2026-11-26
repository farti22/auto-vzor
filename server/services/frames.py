# POST /frames: analyzer, render, Postgres, outstream.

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
# session_id -> входящий FPS (EMA) и длительность прошлой отрисовки.
_perf: dict[str, dict[str, float]] = {}
_session = requests.Session()


def _tick_perf(session_id: str, now: float) -> dict[str, float]:
    state = _perf.setdefault(session_id, {"last_ts": 0.0, "fps": 0.0, "draw_ms": 0.0})
    prev = state["last_ts"]
    if prev > 0:
        dt = now - prev
        if dt > 0:
            instant = 1.0 / dt
            state["fps"] = instant if state["fps"] <= 0 else state["fps"] * 0.7 + instant * 0.3
    state["last_ts"] = now
    return state


def accept(result: DetectionResult, preview: bytes, twinlite: bytes = b"") -> list[Event]:
    accepted_at = time.time()
    net_ms = (accepted_at - result.timestamp) * 1000
    _meter.add("detector->server", net_ms)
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
    analyzer_ms = (time.perf_counter() - started) * 1000
    _meter.add("analyzer_http", analyzer_ms)

    started = time.perf_counter()
    store.add_events(events)
    if preview:
        recent = store.list_events(result.session_id, since=result.timestamp - 3)
        show_perf = cfg.get("debug.perf")
        perf = None
        if show_perf:
            state = _tick_perf(result.session_id, accepted_at)
            perf = {
                "fps": state["fps"],
                "yolo_ms": result.yolo_ms,
                "net_ms": net_ms,
                "analyzer_ms": analyzer_ms,
                "draw_ms": state["draw_ms"],
                "tracks": len(result.detections),
            }
        draw_started = time.perf_counter()
        picture = render.compose(
            preview,
            result,
            recent,
            show_boxes=cfg.get("debug.boxes"),
            show_lane=cfg.get("debug.lane"),
            show_twinlite=cfg.get("debug.twinlite"),
            show_risk=cfg.get("debug.risk"),
            show_perf=show_perf,
            perf=perf,
            twinlite_img=twinlite or None,
        )
        if show_perf:
            _perf[result.session_id]["draw_ms"] = (time.perf_counter() - draw_started) * 1000
        previews[result.session_id] = picture
        outstream.push(result.session_id, picture)
    _meter.add("store+render+push", (time.perf_counter() - started) * 1000)
    return events


def last_result(session_id: str) -> DetectionResult | None:
    return last.get(session_id)


def preview(session_id: str) -> bytes | None:
    return previews.get(session_id)
