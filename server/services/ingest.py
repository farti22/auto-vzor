# Вход сессии всегда путь MediaMTX. Файл публикует ffmpeg, внешний RTSP забирает MediaMTX.

import logging
import subprocess
import threading
import time

import requests

from core.config import MEDIAMTX_API, MEDIAMTX_RTSP
from services.files import video_file

log = logging.getLogger("ingest")
_procs: dict[str, subprocess.Popen] = {}
_lock = threading.Lock()
_READY_S = 5


def path(session_id: str) -> str:
    return f"{session_id}_in"


def pull_url(session_id: str) -> str:
    return f"{MEDIAMTX_RTSP.rstrip('/')}/{path(session_id)}"


def start(session_id: str, video: str) -> None:
    """Опубликовать ролик в MediaMTX. Повторный вызов живой публикации ничего не делает."""
    source = video_file(video)
    if source is None:
        raise RuntimeError("Видео не найдено")
    if not MEDIAMTX_RTSP:
        raise RuntimeError("Не задан адрес MediaMTX")
    with _lock:
        current = _procs.get(session_id)
        if current is not None and current.poll() is None:
            return
        proc = subprocess.Popen(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-re",
                "-i",
                str(source),
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-tune",
                "zerolatency",
                "-pix_fmt",
                "yuv420p",
                "-f",
                "rtsp",
                "-rtsp_transport",
                "tcp",
                pull_url(session_id),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _procs[session_id] = proc
    time.sleep(0.4)
    if proc.poll() is not None:
        stop(session_id)
        raise RuntimeError("Не удалось опубликовать видео")
    log.info("входной поток %s опубликован", session_id[:8])


def pull(session_id: str, rtsp_url: str) -> None:
    """Попросить MediaMTX забрать внешний RTSP. Детектор читает уже этот путь."""
    if not MEDIAMTX_API or not MEDIAMTX_RTSP:
        raise RuntimeError("Не задан адрес MediaMTX")
    name = path(session_id)
    _drop_path(name)
    response = requests.post(
        f"{MEDIAMTX_API.rstrip('/')}/v3/config/paths/add/{name}",
        json={"source": rtsp_url, "sourceOnDemand": False},
        timeout=5,
    )
    if not response.ok:
        raise RuntimeError("MediaMTX не принял источник")
    _wait_ready(session_id)
    log.info("входной поток %s забирается с источника", session_id[:8])


def stop(session_id: str) -> None:
    with _lock:
        proc = _procs.pop(session_id, None)
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
    _drop_path(path(session_id))


def _drop_path(name: str) -> None:
    if not MEDIAMTX_API:
        return
    requests.delete(
        f"{MEDIAMTX_API.rstrip('/')}/v3/config/paths/delete/{name}",
        timeout=5,
    )


def _wait_ready(session_id: str) -> None:
    deadline = time.time() + _READY_S
    while time.time() < deadline:
        response = requests.get(
            f"{MEDIAMTX_API.rstrip('/')}/v3/paths/get/{path(session_id)}",
            timeout=2,
        )
        if response.ok and response.json().get("ready"):
            return
        time.sleep(0.2)
    stop(session_id)
    raise RuntimeError("MediaMTX не получил поток")
