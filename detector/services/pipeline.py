# Один кадр: YOLO, трекер, DetectionResult.

import time

from contracts.corridor import Lane, lane_pose, pose_risk
from contracts.schemas import BBox, Detection, DetectionResult, StartSession
from services import tracker as tracker_mod
from services import yolo


def detect(
    session: StartSession,
    frame,
    frame_id: int,
    tracker: tracker_mod.IoUTracker,
    lane: Lane | None,
    captured_at: float = 0.0,
) -> DetectionResult:
    started = time.perf_counter()
    raw = yolo.predict(session.model, frame)
    linked = tracker.update([item[2] for item in raw])
    height, width = frame.shape[:2]
    detections = [
        Detection(
            track_id=track_id,
            cls=cls,
            conf=conf,
            bbox=BBox(x1=bbox[0], y1=bbox[1], x2=bbox[2], y2=bbox[3]),
            risk=_motion(lane, tracker, track_id, width, height, bbox),
        )
        for track_id, (cls, conf, bbox) in zip(linked, raw)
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


def _foot(
    box: tuple[float, float, float, float], width: float, height: float
) -> tuple[float, float]:
    return (box[0] + box[2]) / 2 / width, box[3] / height


def _motion(lane, tracker, track_id: int, width: float, height: float, box):
    if width <= 0 or height <= 0:
        return None
    x, y = _foot(box, width, height)
    pose = lane_pose(lane, x, y)
    if pose is None:
        return None
    delta = tracker.note_pose(track_id, pose[0], pose[1], pose[2], y)
    if delta is None:
        return None
    return pose_risk(lane, x, y, delta[0], delta[1], delta[2])
