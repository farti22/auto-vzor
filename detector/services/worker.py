# Берём кадр, YOLO, отдаём на server.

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


def start(session: StartSession) -> None:
    if session.session_id in _threads and _threads[session.session_id].is_alive():
        return
    thread = threading.Thread(target=_run, args=(session,), daemon=True)
    _threads[session.session_id] = thread
    thread.start()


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


def _run(session: StartSession) -> None:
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
    stream = session.source == "stream"
    log.info("разбор сессии %s (~%.0f fps)", session.session_id, 1 / frame_interval)

    while True:
        started = time.time()
        ok, frame = capture.read()
        if not ok:
            if not stream:
                log.info("файл закончился, сессия %s", session.session_id)
                server_client.done(session.session_id)
                break
            # RTSP оборвался: переподключаемся, пока источник не вернётся.
            capture.release()
            log.warning("потерян поток сессии %s, переподключение", session.session_id)
            time.sleep(1)
            capture = _open(session)
            if not capture.isOpened():
                log.warning("источник сессии %s недоступен, ждём", session.session_id)
                time.sleep(4)
            continue

        frame_id += 1
        result = pipeline.detect(session, frame, frame_id, tracks)
        state.results[session.session_id] = result
        server_client.send(result, _jpeg(frame))
        time.sleep(max(0, frame_interval - (time.time() - started)))
