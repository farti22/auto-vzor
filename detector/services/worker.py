# Берём кадр, YOLO, отдаём на server.
# Для потоков: отдельный поток-читатель держит только последний кадр (чтобы не копить и не было лага).

import logging
import os
import threading
import time

import cv2

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

from contracts.corridor import Lane
from contracts.metrics import Meter
from contracts.schemas import StartSession
from core.settings import cfg
from services import catalog, corridor_calib, pipeline, server_client, state, tracker

log = logging.getLogger("worker")
_meter = Meter("detector", exporter=server_client.export_metrics)
_threads: dict[str, threading.Thread] = {}
_stop: dict[str, threading.Event] = {}


# Полоса на каждом кадре, но не в очереди кадра: TwinLite не должен
# останавливать отправку кадра, пока считает.
LANE_EVERY = 1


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


def _png(frame) -> bytes:
    ok, buffer = cv2.imencode(".png", frame)
    return buffer.tobytes() if ok else b""


class _LatestFrame:
    """Один слот под последний кадр: set выбрасывает невостребованное."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._frame = None

    def set(self, frame) -> None:
        with self._lock:
            self._frame = frame

    def take(self):
        """Забрать кадр и освободить слот. Повторный вызов без нового set() пустой."""
        with self._lock:
            frame = self._frame
            self._frame = None
            return frame


class _LaneSide:
    """TwinLite рядом с кадром: берёт последний предложенный и отдаёт уже посчитанную полосу."""

    def __init__(self, stop: threading.Event) -> None:
        self._stop = stop
        self._lock = threading.Lock()
        self._pending: tuple[int, object] | None = None
        self._lane: Lane | None = None
        self._png: bytes | None = None
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def offer(self, frame_id: int, frame) -> None:
        with self._lock:
            self._pending = (frame_id, frame)

    def view(self) -> tuple[Lane | None, bytes | None]:
        with self._lock:
            return self._lane, self._png

    def join(self) -> None:
        self._thread.join(timeout=5)

    def _take(self, due: int) -> tuple[int, object] | None:
        with self._lock:
            pending = self._pending
            if pending is None or pending[0] < due:
                return None
            self._pending = None
            return pending

    def _loop(self) -> None:
        net = corridor_calib.LaneNet()
        lane: Lane | None = None
        held: Lane | None = None
        held_n = 0
        due = 1
        try:
            while not self._stop.is_set():
                pending = self._take(due)
                if pending is None:
                    time.sleep(0.02)
                    continue
                frame_id, frame = pending
                seen = frame_id
                try:
                    started = time.perf_counter()
                    found, mask = net.region(frame, want_mask=cfg.get("debug.twinlite"))
                    _meter.add("twinlite", (time.perf_counter() - started) * 1000)
                    if found:
                        lane, held, held_n = corridor_calib.follow(lane, held, found, held_n)
                    png = _png(mask) if mask is not None else None
                    with self._lock:
                        self._lane = lane
                        if png:
                            self._png = png
                        if self._pending is not None:
                            seen = self._pending[0]
                except Exception:
                    log.exception("ошибка кадра полосы")
                # Пауза после прохода, иначе медленная сеть сразу берёт следующий кадр и снова занимает CPU.
                due = seen + LANE_EVERY
        finally:
            net.close()


def _run(session: StartSession) -> None:
    latest = _LatestFrame()
    stop = _stop[session.session_id]
    reader = threading.Thread(target=_read_loop, args=(session, latest, stop), daemon=True)
    reader.start()
    lanes = _LaneSide(stop)
    lanes.start()

    tracks = tracker.IoUTracker()
    frame_id = 0
    log.info(
        "сессия %s: полоса каждые %s кадров, мимо очереди кадра", session.session_id[:8], LANE_EVERY
    )
    try:
        while not stop.is_set():
            frame = latest.take()
            if frame is None:
                time.sleep(0.03)
                continue
            frame_id += 1
            try:
                lanes.offer(frame_id, frame)
                lane, lane_png = lanes.view()
                started = time.perf_counter()
                result = pipeline.detect(session, frame, frame_id, tracks, lane)
                _meter.add("yolo+tracker", (time.perf_counter() - started) * 1000)
                state.results[session.session_id] = result
                started = time.perf_counter()
                debug_mask = lane_png if lane_png and cfg.get("debug.twinlite") else None
                server_client.send(result, _jpeg(frame), debug_mask)
                _meter.add("send_to_server", (time.perf_counter() - started) * 1000)
            except Exception:
                log.exception("кадр сессии %s", session.session_id[:8])
            time.sleep(0.03)
    finally:
        lanes.join()
        reader.join(timeout=5)


def _read_loop(session: StartSession, latest: _LatestFrame, stop: threading.Event) -> None:
    """Читаем источник и держим последний кадр. Файл доигрываем
    (done + стоп). Поток переподключаем при обрыве."""
    stream = session.source == "stream"
    while not stop.is_set():
        capture = _open(session)
        if not capture.isOpened():
            log.error("Не открылся источник сессии %s", session.session_id)
            time.sleep(4)
            continue
        pace = 0.0
        if not stream:
            fps = capture.get(cv2.CAP_PROP_FPS) or 25
            if fps <= 0 or fps > 60:
                fps = 25
            pace = 1.0 / fps
        log.info("источник сессии %s (pace %.0f ms)", session.session_id[:8], pace * 1000)
        while not stop.is_set():
            ok, frame = capture.read()
            if not ok:
                break
            latest.set(frame)
            if pace:
                time.sleep(pace)
        capture.release()
        if stop.is_set():
            return
        if not stream:
            log.info("файл завершен, сессия %s", session.session_id[:8])
            server_client.done(session.session_id)
            stop.set()
            return
        log.warning("потерян поток сессии %s, переподключение", session.session_id[:8])
        time.sleep(1)
