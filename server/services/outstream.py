# JPEG в ffmpeg, дальше RTSP в MediaMTX ({session_id}_out). Нужен ровный FPS.

import logging
import subprocess
import threading
import time
from io import BytesIO

from PIL import Image

from contracts.metrics import Meter
from core.config import MEDIAMTX_RTSP
from services import store
from services.outputs import publish_url

log = logging.getLogger("outstream")
_meter = Meter("outstream", exporter=store.export_metrics)
# Выходной тик под видео с детектора (там же потолок VIDEO_FPS).
FPS = 30
_TICK = 1.0 / FPS
# Шире этого в x264 не отдаём: несколько потоков 2K забивают кодировщик, плеер замирает.
_MAX_WIDTH = 1280

# session_id -> (jpeg, ts push на server, captured_at из источника)
_latest: dict[str, tuple[bytes, float, float]] = {}
_stopped: set[str] = set()
_lock = threading.Lock()
_writers: dict[str, threading.Thread] = {}
_procs: dict[str, subprocess.Popen] = {}


def push(session_id: str, jpeg: bytes, captured_at: float = 0.0) -> None:
    if not MEDIAMTX_RTSP or not jpeg:
        return
    with _lock:
        if session_id in _stopped:
            return
        _latest[session_id] = (jpeg, time.time(), captured_at)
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


def standby(session_id: str) -> None:
    """Чёрный кадр-заглушка: выходной поток уже опубликован, файл стартует позже."""
    image = Image.new("RGB", (1280, 720), (0, 0, 0))
    buf = BytesIO()
    image.save(buf, format="JPEG", quality=70)
    push(session_id, buf.getvalue())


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


def _fit(jpeg: bytes) -> tuple[bytes, tuple[int, int]]:
    """Кадр не шире _MAX_WIDTH. Смена размера на лету рвёт x264."""
    with Image.open(BytesIO(jpeg)) as image:
        width, height = image.size
        if width <= _MAX_WIDTH:
            return jpeg, (width, height)
        target_w = _MAX_WIDTH
        target_h = max(2, int(height * target_w / width) // 2 * 2)
        fitted = image.convert("RGB").resize((target_w, target_h), Image.BILINEAR)
    buf = BytesIO()
    fitted.save(buf, format="JPEG", quality=75)
    return buf.getvalue(), (target_w, target_h)


def _write_loop(session_id: str) -> None:
    proc: subprocess.Popen | None = None
    last: bytes | None = None
    source: bytes | None = None
    last_ts = 0.0
    size: tuple[int, int] | None = None
    warm = 0
    try:
        while True:
            with _lock:
                if session_id in _stopped:
                    break
                frame = _latest.get(session_id)
            captured_at = 0.0
            current = size
            if frame is not None:
                captured_at = frame[2]
                if frame[0] is not source:
                    source = frame[0]
                    last, current = _fit(source)
            if last is None or current is None:
                time.sleep(_TICK)
                continue

            if proc is None or proc.poll() is not None or current != size:
                if proc is not None and proc.poll() is None:
                    try:
                        proc.stdin.close()
                    except OSError:
                        pass
                    proc.terminate()
                proc = _spawn(session_id)
                size = current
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

            if frame is not None and frame[1] != last_ts:
                now = time.time()
                last_ts = frame[1]
                _meter.add("accept->ffmpeg", (now - frame[1]) * 1000)
                if captured_at > 0:
                    _meter.add("source_lag", (now - captured_at) * 1000)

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
