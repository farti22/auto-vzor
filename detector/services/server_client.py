# POST /frames на server. Только последний кадр: HTTP не тормозит YOLO-цикл.

import logging
import threading
import time

import requests

from contracts.metrics import Meter
from contracts.schemas import DetectionResult
from core.config import SERVER_URL

log = logging.getLogger("server_client")
_session = requests.Session()
_meter = Meter("detector", exporter=lambda service, points: _export(service, points))

_lock = threading.Lock()
_pending: dict[str, tuple[DetectionResult, bytes, bytes | None]] = {}
_workers: dict[str, threading.Thread] = {}


def done(session_id: str) -> None:
    try:
        _session.post(f"{SERVER_URL}/sessions/{session_id}/done", timeout=3)
    except requests.RequestException:
        log.warning("server не принял завершение %s", session_id)


def _export(service: str, points: list[dict]) -> None:
    try:
        requests.post(
            f"{SERVER_URL}/metrics",
            json={"service": service, "points": points},
            timeout=3,
        )
    except requests.RequestException:
        log.warning("server не принял метрики %s", service)


def export_metrics(service: str, points: list[dict]) -> None:
    _export(service, points)


def offer(result: DetectionResult, preview: bytes, twinlite: bytes | None = None) -> None:
    """Кладём кадр на отправку; если предыдущий ещё в полёте, он будет сброшен."""
    sid = result.session_id
    with _lock:
        _pending[sid] = (result, preview, twinlite)
        worker = _workers.get(sid)
        if worker is not None and worker.is_alive():
            return
        worker = threading.Thread(target=_send_loop, args=(sid,), daemon=True)
        _workers[sid] = worker
        worker.start()


def _send_loop(session_id: str) -> None:
    while True:
        with _lock:
            job = _pending.pop(session_id, None)
            if job is None:
                _workers.pop(session_id, None)
                return
        result, preview, twinlite = job
        started = time.perf_counter()
        _post(result, preview, twinlite)
        _meter.add("send_to_server", (time.perf_counter() - started) * 1000)


def _post(result: DetectionResult, preview: bytes, twinlite: bytes | None) -> None:
    files = [("preview", ("frame.jpg", preview, "image/jpeg"))]
    if twinlite:
        files.append(("twinlite", ("mask.png", twinlite, "image/png")))
    try:
        response = _session.post(
            f"{SERVER_URL}/frames",
            data={"result": result.model_dump_json()},
            files=files,
            timeout=5,
        )
        response.raise_for_status()
    except requests.RequestException:
        log.warning("server не принял кадр %s", result.session_id)
