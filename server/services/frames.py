# POST /frames: analyzer сразу, render+push в фоне (только последний кадр).

import logging
import threading
import time
from dataclasses import dataclass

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


@dataclass(slots=True)
class _PaintJob:
    result: DetectionResult
    preview: bytes
    twinlite: bytes
    accepted_at: float
    net_ms: float
    analyzer_ms: float


_lock = threading.Lock()
_pending: dict[str, _PaintJob] = {}
_workers: dict[str, threading.Thread] = {}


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
    lag_ms = 0.0
    if result.captured_at > 0:
        lag_ms = (accepted_at - result.captured_at) * 1000
        _meter.add("source_lag", lag_ms)
    last[result.session_id] = result
    events: list[Event] = []
    analyzer_ms = 0.0
    if not result.skip_analyze:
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

    if events:
        store.add_events(events)
    if preview:
        if cfg.get("debug.perf"):
            _tick_perf(result.session_id, accepted_at)
        _enqueue_paint(
            _PaintJob(
                result=result,
                preview=preview,
                twinlite=twinlite,
                accepted_at=accepted_at,
                net_ms=net_ms,
                analyzer_ms=analyzer_ms,
            )
        )
    return events


def _enqueue_paint(job: _PaintJob) -> None:
    sid = job.result.session_id
    with _lock:
        _pending[sid] = job
        worker = _workers.get(sid)
        if worker is not None and worker.is_alive():
            return
        worker = threading.Thread(target=_paint_loop, args=(sid,), daemon=True)
        _workers[sid] = worker
        worker.start()


def _paint_loop(session_id: str) -> None:
    while True:
        with _lock:
            job = _pending.pop(session_id, None)
            if job is None:
                _workers.pop(session_id, None)
                return
        try:
            _paint(job)
        except Exception:
            log.exception("отрисовка %s", session_id[:8])


def _paint(job: _PaintJob) -> None:
    started = time.perf_counter()
    result = job.result
    recent = store.list_events(result.session_id, since=result.timestamp - 3)
    show_perf = cfg.get("debug.perf")
    perf = None
    # Лаг до экрана: от чтения источника до момента отрисовки.
    lag_ms = (
        (time.time() - result.captured_at) * 1000 if result.captured_at > 0 else 0.0
    )
    if show_perf:
        state = _perf.get(result.session_id) or _tick_perf(result.session_id, job.accepted_at)
        perf = {
            "fps": state["fps"],
            "lag_ms": lag_ms,
            "yolo_ms": result.yolo_ms,
            "net_ms": job.net_ms,
            "analyzer_ms": job.analyzer_ms,
            "draw_ms": state["draw_ms"],
            "tracks": len(result.detections),
        }
    draw_started = time.perf_counter()
    picture = render.compose(
        job.preview,
        result,
        recent,
        show_boxes=cfg.get("debug.boxes"),
        show_lane=cfg.get("debug.lane"),
        show_twinlite=cfg.get("debug.twinlite"),
        show_risk=cfg.get("debug.risk"),
        show_perf=show_perf,
        perf=perf,
        twinlite_img=job.twinlite or None,
    )
    if show_perf:
        _perf[result.session_id]["draw_ms"] = (time.perf_counter() - draw_started) * 1000
    previews[result.session_id] = picture
    outstream.push(result.session_id, picture, captured_at=result.captured_at)
    _meter.add("store+render+push", (time.perf_counter() - started) * 1000)


def last_result(session_id: str) -> DetectionResult | None:
    return last.get(session_id)


def preview(session_id: str) -> bytes | None:
    return previews.get(session_id)
