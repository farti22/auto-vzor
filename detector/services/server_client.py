# POST /frames на server (воркер сам держит ~10 fps).

import logging

import requests

from contracts.schemas import DetectionResult
from core.config import SERVER_URL

log = logging.getLogger("server_client")
_session = requests.Session()


def done(session_id: str) -> None:
    try:
        _session.post(f"{SERVER_URL}/sessions/{session_id}/done", timeout=3)
    except requests.RequestException:
        log.warning("server не принял завершение %s", session_id)


def export_metrics(service: str, points: list[dict]) -> None:
    try:
        requests.post(
            f"{SERVER_URL}/metrics",
            json={"service": service, "points": points},
            timeout=3,
        )
    except requests.RequestException:
        log.warning("server не принял метрики %s", service)


def send(result: DetectionResult, preview: bytes, twinlite: bytes | None = None) -> None:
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
