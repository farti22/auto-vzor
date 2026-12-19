# Один кадр: YOLO, трекер, DetectionResult.

import time

from contracts.corridor import Lane
from contracts.schemas import BBox, Detection, DetectionResult, StartSession
from core.settings import cfg
from services import tracker as tracker_mod
from services import yolo


def detect(
    session: StartSession,
    frame,
    frame_id: int,
    tracker: tracker_mod.BotSort,
    lane: Lane | None,
    captured_at: float = 0.0,
) -> DetectionResult:
    started = time.perf_counter()
    show = cfg.get("detector.yolo_conf")
    raw = yolo.predict(session.model, frame, conf=min(show, tracker.low))
    height, width = frame.shape[:2]
    detections = [
        Detection(
            track_id=track_id,
            cls=cls,
            conf=conf,
            bbox=BBox(x1=bbox[0], y1=bbox[1], x2=bbox[2], y2=bbox[3]),
        )
        for track_id, cls, conf, bbox in tracker.update(frame, raw)
        if conf >= show
    ]
    now = time.time()
    return DetectionResult(
        session_id=session.session_id,
        frame_id=frame_id,
        timestamp=now,
        model=session.model,
        frame_w=width,
        frame_h=height,
        detections=detections,
        corridor_ready=lane is not None,
        lane=lane,
        yolo_ms=(time.perf_counter() - started) * 1000,
        captured_at=captured_at or now,
    )
