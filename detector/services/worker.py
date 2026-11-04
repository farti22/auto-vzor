# Берём кадр, YOLO, отдаём на server.
# Для потоков: отдельный поток-читатель держит только последний кадр (чтобы не копить и не было лага).

import logging
import os
import threading
import time

import cv2

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

from contracts.schemas import StartSession
from services import catalog, pipeline, server_client, state, tracker

log = logging.getLogger("worker")
_threads: dict[str, threading.Thread] = {}
_stop: dict[str, threading.Event] = {}


def start(session: StartSession) -> None:
    if session.session_id in _threads and _threads[session.session_id].is_alive():
        return
    _stop[session.session_id] = threading.Event()
    thread = threading.Thread(target=_run, args=(session,), daemon=True)
    _threads[session.session_id] = thread
    thread.start()


def stop(session_id: str) -> None:
    flag = _stop.get(session_id)
    if flag is not None:
        flag.set()


def running() -> list[str]:
    return [sid for sid, thread in _threads.items() if thread.is_alive()]


def _open(session: StartSession) -> cv2.VideoCapture:
    if session.source == "stream" and session.rtsp_url:
        capture = cv2.VideoCapture(session.rtsp_url, cv2.CAP_FFMPEG)
    else:
        capture = cv2.VideoCapture(str(catalog.video_path(session.video)))
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return capture


def _jpeg(frame) -> bytes:
    ok, buffer = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
    return buffer.tobytes() if ok else b""


class _LatestFrame:
    """Один слот под последний кадр: set выбрасывает невостребованное."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._frame = None

    def set(self, frame) -> None:
        with self._lock:
            self._frame = frame

    def get(self):
        with self._lock:
            return self._frame


def _run(session: StartSession) -> None:
    if session.source == "stream":
        _run_stream(session)
    else:
        _run_file(session)


def _run_file(session: StartSession) -> None:
    capture = _open(session)
    if not capture.isOpened():
        log.error("Не открылся источник сессии %s", session.session_id)
        return

    tracks = tracker.IoUTracker()
    frame_id = 0
    fps = capture.get(cv2.CAP_PROP_FPS) or 25
    if fps <= 0 or fps > 60:
        fps = 25
    frame_interval = 1.0 / min(fps, 10)
    log.info("разбор файла сессии %s (~%.0f fps)", session.session_id, 1 / frame_interval)

    try:
        while not _stop[session.session_id].is_set():
            started = time.time()
            ok, frame = capture.read()
            if not ok:
                log.info("файл закончился, сессия %s", session.session_id)
                server_client.done(session.session_id)
                break
            frame_id += 1
            result = pipeline.detect(session, frame, frame_id, tracks)
            state.results[session.session_id] = result
            server_client.send(result, _jpeg(frame))
            time.sleep(max(0, frame_interval - (time.time() - started)))
    finally:
        capture.release()


def _run_stream(session: StartSession) -> None:
    latest = _LatestFrame()
    stop = _stop[session.session_id]
    reader = threading.Thread(
        target=_read_stream, args=(session, latest, stop), daemon=True
    )
    reader.start()

    tracks = tracker.IoUTracker()
    frame_id = 0
    log.info("разбор потока сессии %s (свежие кадры, дроп накопленного)", session.session_id)
    try:
        while not stop.is_set():
            frame = latest.get()
            if frame is None:
                time.sleep(0.05)
                continue
            frame_id += 1
            result = pipeline.detect(session, frame, frame_id, tracks)
            state.results[session.session_id] = result
            server_client.send(result, _jpeg(frame))
            time.sleep(0.03)
    finally:
        reader.join(timeout=5)


def _read_stream(session: StartSession, latest: _LatestFrame, stop: threading.Event) -> None:
    """Непрерывно забираем кадры из RTSP, держим последний; обрыв → переподключение."""
    while not stop.is_set():
        capture = _open(session)
        if not capture.isOpened():
            log.error("Не открылся источник сессии %s", session.session_id)
            time.sleep(4)
            continue
        log.info("подключился к потоку сессии %s", session.session_id)
        while not stop.is_set():
            ok, frame = capture.read()
            if not ok:
                break
            latest.set(frame)
        capture.release()
        if not stop.is_set():
            log.warning("потерян поток сессии %s, переподключение", session.session_id)
            time.sleep(1)
