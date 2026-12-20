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
from contracts.schemas import DetectionResult, StartSession
from core.settings import cfg
from services import catalog, corridor_calib, pipeline, server_client, state, tracker

log = logging.getLogger("worker")
_meter = Meter("detector", exporter=server_client.export_metrics)
_threads: dict[str, threading.Thread] = {}
_stop: dict[str, threading.Event] = {}


# Полоса мимо очереди кадра; TwinLite ~90мс, чаще одного раза на 3 кадра смысла мало.
LANE_EVERY = 3
# Видео на server каждый кадр; YOLO+analyzer только каждый N-й (остальные skip_analyze).
DETECT_EVERY = 3
# Потолок видеокадров/с: не гоняем быстрее обычного ролика/камеры.
VIDEO_FPS = 30
_VIDEO_INTERVAL = 1.0 / VIDEO_FPS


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


# Превью для экрана. Разбор идёт по полному кадру, в выход полный 2K не нужен:
# несколько таких потоков не успевают отрисоваться и кодироваться, картинка встаёт.
_PREVIEW_WIDTH = 1280


def _jpeg(frame) -> bytes:
    height, width = frame.shape[:2]
    if width > _PREVIEW_WIDTH:
        target_h = int(height * _PREVIEW_WIDTH / width) // 2 * 2
        frame = cv2.resize(frame, (_PREVIEW_WIDTH, max(2, target_h)), interpolation=cv2.INTER_AREA)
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
        self._captured_at = 0.0

    def set(self, frame, captured_at: float | None = None) -> None:
        with self._lock:
            self._frame = frame
            self._captured_at = time.time() if captured_at is None else captured_at

    def take(self) -> tuple[object, float] | None:
        """Забрать кадр и время чтения из источника. Без нового set() пусто."""
        with self._lock:
            frame = self._frame
            if frame is None:
                return None
            self._frame = None
            return frame, self._captured_at


class _LaneSide:
    """TwinLite рядом с кадром: берёт последний предложенный и отдаёт уже посчитанную полосу."""

    def __init__(self, stop: threading.Event) -> None:
        self._stop = stop
        self._lock = threading.Lock()
        self._pending: tuple[int, object] | None = None
        self._lane: Lane | None = None
        self._png: bytes | None = None
        self._cars: list[tuple[float, float, float, float]] = []
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def vehicles(self, cars: list[tuple[float, float, float, float]]) -> None:
        """Последние рамки машин. Близкая машина спереди для полосы считается дорогой."""
        with self._lock:
            self._cars = cars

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
        held_since = 0.0
        due = 1
        try:
            while not self._stop.is_set():
                pending = self._take(due)
                if pending is None:
                    time.sleep(0.02)
                    continue
                frame_id, frame = pending
                seen = frame_id
                with self._lock:
                    cars = list(self._cars)
                try:
                    started = time.perf_counter()
                    found, mask = net.region(frame, want_mask=cfg.get("debug.twinlite"), cars=cars)
                    if found is not None:
                        lane, held, held_since = corridor_calib.follow(
                            lane, held, found, held_since
                        )
                    _meter.add("twinlite", (time.perf_counter() - started) * 1000)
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

    tracks = tracker.BotSort()
    frame_id = 0
    held_result: DetectionResult | None = None
    next_frame_at = 0.0
    log.info(
        "сессия %s: видео ≤%s FPS, YOLO каждые %s кадр.",
        session.session_id[:8],
        VIDEO_FPS,
        DETECT_EVERY,
    )
    try:
        while not stop.is_set():
            got = latest.take()
            if got is None:
                time.sleep(0.005)
                continue
            frame, captured_at = got
            now = time.perf_counter()
            if now < next_frame_at:
                time.sleep(next_frame_at - now)
            next_frame_at = time.perf_counter() + _VIDEO_INTERVAL
            frame_id += 1
            try:
                lanes.offer(frame_id, frame)
                lane, lane_png = lanes.view()
                run_detect = held_result is None or (frame_id - 1) % DETECT_EVERY == 0
                if run_detect:
                    result, speed = pipeline.detect(
                        session, frame, frame_id, tracks, lane, captured_at=captured_at
                    )
                    for key, ms in speed.items():
                        _meter.add(f"yolo.{key}", ms)
                    held_result = result
                else:
                    result = held_result.model_copy(
                        update={
                            "frame_id": frame_id,
                            "timestamp": time.time(),
                            "captured_at": captured_at,
                            "lane": lane,
                            "corridor_ready": lane is not None,
                            "skip_analyze": True,
                        }
                    )
                lanes.vehicles(
                    [
                        (det.bbox.x1, det.bbox.y1, det.bbox.x2, det.bbox.y2)
                        for det in result.detections
                        if det.cls == "vehicle"
                    ]
                )
                if captured_at > 0:
                    _meter.add("source_lag", (time.time() - captured_at) * 1000)
                state.results[session.session_id] = result
                debug_mask = lane_png if lane_png and cfg.get("debug.twinlite") else None
                server_client.offer(result, _jpeg(frame), debug_mask)
            except Exception:
                log.exception("кадр сессии %s", session.session_id[:8])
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
        # Файл крутим в темпе источника (не быстрее VIDEO_FPS). Поток без sleep:
        # лишний буфер сбрасывается слотом latest + лимитом в _run.
        pace = 0.0
        if not stream:
            fps = capture.get(cv2.CAP_PROP_FPS) or VIDEO_FPS
            if fps <= 0:
                fps = VIDEO_FPS
            pace = 1.0 / min(fps, VIDEO_FPS)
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
