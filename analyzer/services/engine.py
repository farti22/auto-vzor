# Алерт: track_id впервые в сессии и рамка не мелкая. Приближение добавим позже.

from contracts.schemas import Detection, DetectionResult, Event

# session_id -> track_id, по которым уже слали sudden_appearance
_seen: dict[str, set[int]] = {}

MIN_BOX_AREA = 8000


def analyze(result: DetectionResult) -> list[Event]:
    seen = _seen.setdefault(result.session_id, set())
    events: list[Event] = []
    for detection in result.detections:
        event = _new_track_alert(result, detection, seen)
        if event:
            events.append(event)
    return events


def _new_track_alert(
    result: DetectionResult,
    detection: Detection,
    seen: set[int],
) -> Event | None:
    track_id = detection.track_id
    if track_id in seen:
        return None
    area = (detection.bbox.x2 - detection.bbox.x1) * (detection.bbox.y2 - detection.bbox.y1)
    if area < MIN_BOX_AREA:
        return None
    seen.add(track_id)
    return Event(
        session_id=result.session_id,
        frame_id=result.frame_id,
        timestamp=result.timestamp,
        type="sudden_appearance",
        track_id=track_id,
        message="Резко появился объект",
    )
