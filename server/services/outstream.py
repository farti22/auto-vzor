# JPEG в ffmpeg, дальше RTSP в MediaMTX ({session_id}_out). Нужен ровный FPS.

import logging
import subprocess
import threading
import time

from core.config import MEDIAMTX_RTSP
from services.outputs import publish_url

log = logging.getLogger("outstream")
FPS = 10
_TICK = 1.0 / FPS

_latest: dict[str, bytes] = {}
_stopped: set[str] = set()
_lock = threading.Lock()
_writers: dict[str, threading.Thread] = {}
_procs: dict[str, subprocess.Popen] = {}


def push(session_id: str, jpeg: bytes) -> None:
    if not MEDIAMTX_RTSP or not jpeg:
        return
    with _lock:
        if session_id in _stopped:
            return
        _latest[session_id] = jpeg
    _ensure_writer(session_id)


def stop(session_id: str) -> None:
    with _lock:
        _stopped.add(session_id)
        _latest.pop(session_id, None)
        proc = _procs.pop(session_id, None)
    if proc is not None and proc.poll() is None:
        try:
            proc.stdin.close()
        except OSError:
            pass
        proc.terminate()
    log.info("выходной поток %s остановлен", session_id)


def _ensure_writer(session_id: str) -> None:
    with _lock:
        if session_id in _stopped:
            return
        thread = _writers.get(session_id)
        if thread is not None and thread.is_alive():
            return
        thread = threading.Thread(target=_write_loop, args=(session_id,), daemon=True)
        _writers[session_id] = thread
        thread.start()


def _spawn(session_id: str) -> subprocess.Popen:
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "image2pipe",
            "-framerate",
            str(FPS),
            "-i",
            "pipe:0",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-tune",
            "zerolatency",
            "-g",
            str(FPS),
            "-keyint_min",
            str(FPS),
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(FPS),
            "-f",
            "rtsp",
            "-rtsp_transport",
            "tcp",
            publish_url(session_id),
        ],
        stdin=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    _procs[session_id] = proc
    return proc


def _write_loop(session_id: str) -> None:
    proc: subprocess.Popen | None = None
    last: bytes | None = None
    warm = 0
    try:
        while True:
            with _lock:
                if session_id in _stopped:
                    break
                jpeg = _latest.get(session_id)
            if jpeg is not None:
                last = jpeg
            if last is None:
                time.sleep(_TICK)
                continue

            if proc is None or proc.poll() is not None:
                proc = _spawn(session_id)
                warm = 5

            try:
                proc.stdin.write(last)
                proc.stdin.flush()
            except BrokenPipeError:
                log.warning("поток %s оборвался", session_id)
                with _lock:
                    _procs.pop(session_id, None)
                proc = None
                continue

            if warm > 0:
                warm -= 1
                time.sleep(0.05)
            else:
                time.sleep(_TICK)
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.stdin.close()
            except OSError:
                pass
            proc.terminate()
        with _lock:
            _procs.pop(session_id, None)
            _writers.pop(session_id, None)
