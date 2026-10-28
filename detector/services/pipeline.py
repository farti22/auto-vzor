# Один кадр: YOLO, трекер, DetectionResult.

import time

from contracts.schemas import BBox, Detection, DetectionResult, StartSession
from services import tracker as tracker_mod
from services import yolo


def detect(
    session: StartSession,
    frame,
    frame_id: int,
    tracker: tracker_mod.IoUTracker,
) -> DetectionResult:
    raw = yolo.predict(session.model, frame)
    track_ids = tracker.update([item[2] for item in raw])
    detections = [
        Detection(
            track_id=track_id,
            cls=cls,
            conf=conf,
            bbox=BBox(x1=bbox[0], y1=bbox[1], x2=bbox[2], y2=bbox[3]),
        )
        for track_id, (cls, conf, bbox) in zip(track_ids, raw)
    ]
    height, width = frame.shape[:2]
    return DetectionResult(
        session_id=session.session_id,
        frame_id=frame_id,
        timestamp=time.time(),
        model=session.model,
        frame_w=width,
        frame_h=height,
        detections=detections,
    )
