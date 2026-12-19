# TTC только у ближайшей машины, чей низ рамки уже вошёл в свою полосу, и только пока рамка растёт.
# Машина в половинке слева или справа: TLC, предупреждение после persist_k кадров подряд.
# Человек и препятствие в своей полосе: одно предупреждение без TTC, после persist_k кадров подряд.
# Уровень растёт сразу до порога и падает по одному. Вне полосы размер не копим.

from collections import deque
from dataclasses import dataclass, field

from contracts.corridor import in_lane, side_gap
from contracts.schemas import CLASS_LABEL, Detection, DetectionResult, Event
from core.settings import cfg
from services.tlc import lane_tlc
from services.ttc import scale_ttc

# Эти константы из админки не крутим.
_HISTORY_LEN = 12
_HYSTERESIS = 1.2
_SESSION_IDLE_S = 600
_TRACK_MISS_MAX = 15

PRESENCE = {
    "person": "Человек на дороге",
    "obstacle": "Препятствие в полосе",
}


def _levels() -> list[tuple[int, str, float]]:
    """(уровень, тип события, порог tau, с); уровень 0 = норма без события."""
    return [
        (1, "attention", cfg.get("analyzer.levels.attention.tau")),
        (2, "approaching", cfg.get("analyzer.levels.approaching.tau")),
        (3, "collision_risk", cfg.get("analyzer.levels.collision_risk.tau")),
    ]


@dataclass
class _Track:
    sizes: deque = field(default_factory=deque)
    gaps: deque = field(default_factory=deque)
    cut_run: int = 0
    cut_sent: bool = False
    level: int = 0
    below: int = 0
    above: int = 0
    outside_run: int = 0
    missed: int = 0
    present_run: int = 0
    present_sent: bool = False


@dataclass
class _Session:
    tracks: dict[int, _Track] = field(default_factory=dict)
    last_ts: float = 0.0


_sessions: dict[str, _Session] = {}


def analyze(result: DetectionResult) -> list[Event]:
    session = _sessions.setdefault(result.session_id, _Session())
    session.last_ts = result.timestamp
    _prune(result.timestamp)
    if not result.corridor_ready:
        return []

    events: list[Event] = []
    seen: set[int] = set()
    lead = _lead(result)
    for det in result.detections:
        seen.add(det.track_id)
        track = session.tracks.setdefault(det.track_id, _Track())
        track.missed = 0
        box = (det.bbox.x1, det.bbox.y1, det.bbox.x2, det.bbox.y2)
        inside = in_lane(box, result.frame_w, result.frame_h, result.lane)
        if inside and det.cls in PRESENCE:
            _present(track, result, det, events)
            continue
        track.present_run = 0
        if inside and det.track_id == lead:
            _in_path(track, result, det, events)
            continue
        gap = (
            side_gap(box, result.frame_w, result.frame_h, result.lane)
            if det.cls == "vehicle"
            else None
        )
        if gap is not None:
            _cutting_in(track, result, det, gap, events)
            continue
        _off_path(track)

    for track_id, track in list(session.tracks.items()):
        if track_id in seen:
            continue
        track.missed += 1
        track.present_run = 0
        track.cut_run = 0
        if track.missed > _TRACK_MISS_MAX:
            del session.tracks[track_id]
    return events


def _lead(result: DetectionResult) -> int | None:
    """Ближайшая машина в полосе: у неё самая высокая рамка."""
    best: int | None = None
    height = -1.0
    for det in result.detections:
        if det.cls != "vehicle":
            continue
        box = (det.bbox.x1, det.bbox.y1, det.bbox.x2, det.bbox.y2)
        if not in_lane(box, result.frame_w, result.frame_h, result.lane):
            continue
        size = det.bbox.y2 - det.bbox.y1
        if size > height:
            best, height = det.track_id, size
    return best


def _present(track: _Track, result: DetectionResult, det: Detection, events: list[Event]) -> None:
    """Один пропуск обнуляет серию. Порог берётся из стойкости, кадров."""
    if track.present_sent:
        return
    track.present_run += 1
    if track.present_run < cfg.get("analyzer.persist_k"):
        return
    track.present_sent = True
    events.append(_make(result, det.track_id, "sudden_appearance", PRESENCE[det.cls]))


def _in_path(track: _Track, result: DetectionResult, det: Detection, events: list[Event]) -> None:
    track.outside_run = 0
    track.gaps.clear()
    track.cut_run = 0
    track.cut_sent = False
    height = det.bbox.y2 - det.bbox.y1
    if height > 0:
        track.sizes.append((result.timestamp, height))
        while len(track.sizes) > _HISTORY_LEN:
            track.sizes.popleft()
    event = _step(track, scale_ttc(list(track.sizes)), result, det)
    if event:
        events.append(event)


def _cutting_in(
    track: _Track, result: DetectionResult, det: Detection, gap: float, events: list[Event]
) -> None:
    """Половинка слева или справа. Один раз, когда въезд держится persist_k кадров подряд."""
    track.gaps.append((result.timestamp, gap))
    while len(track.gaps) > _HISTORY_LEN:
        track.gaps.popleft()
    tau = lane_tlc(list(track.gaps))
    if tau is None:
        track.cut_run = 0
        _cool(track)
        return
    if track.cut_sent:
        _cool(track)
        return
    track.cut_run += 1
    if track.cut_run < cfg.get("analyzer.persist_k"):
        _cool(track)
        return
    track.cut_sent = True
    label = CLASS_LABEL.get(det.cls, det.cls)
    events.append(
        _make(result, det.track_id, "encroaching", f"Въезд в полосу: {label} (TLC {tau:.1f} c)")
    )
    _cool(track)


def _off_path(track: _Track) -> None:
    """Кадр не цель. Размер TTC держим коротко, потом забываем и роняем уровень."""
    track.gaps.clear()
    track.cut_run = 0
    track.cut_sent = False
    _cool(track)


def _cool(track: _Track) -> None:
    persist_k = cfg.get("analyzer.persist_k")
    track.outside_run += 1
    track.below = 0
    if track.outside_run < persist_k:
        return
    if track.level > 0:
        track.level -= 1
    track.outside_run = 0
    track.above = 0
    track.sizes.clear()


def _step(
    track: _Track, tau: float | None, result: DetectionResult, det: Detection
) -> Event | None:
    """Шаг лестницы. Понижение на один уровень, повышение сразу до фактического порога."""
    levels = _levels()
    persist_k = cfg.get("analyzer.persist_k")
    measurable = len(track.sizes) >= cfg.get("analyzer.ttc.min_samples")
    if track.level > 0 and measurable:
        threshold = levels[track.level - 1][2]
        if tau is None or tau > threshold * _HYSTERESIS:
            track.below = 0
            track.above += 1
            if track.above >= persist_k:
                track.level -= 1
                track.above = 0
            return None
        track.above = 0

    if track.level >= len(levels) or not measurable or tau is None:
        track.below = 0
        return None

    target = track.level
    for level, _, threshold in levels:
        if tau < threshold:
            target = level
    if target <= track.level:
        track.below = 0
        return None
    track.below += 1
    if track.below < persist_k:
        return None
    track.level = target
    track.below = 0
    track.above = 0
    event_type = levels[target - 1][1]
    return _make(result, det.track_id, event_type, _level_message(event_type, det.cls, tau))


def _level_message(event_type: str, cls: str, tau: float | None) -> str:
    label = CLASS_LABEL.get(cls, cls)
    if event_type == "attention":
        text = f"{label} в зоне внимания"
    elif event_type == "approaching":
        text = f"{label} приближается"
    else:
        text = f"Риск столкновения: {label}"
    if tau is not None:
        text = f"{text} (TTC {tau:.1f} c)"
    return text


def _make(result: DetectionResult, track_id: int, event_type: str, message: str) -> Event:
    return Event(
        session_id=result.session_id,
        frame_id=result.frame_id,
        timestamp=result.timestamp,
        type=event_type,
        track_id=track_id,
        message=message,
    )


def _prune(now: float) -> None:
    stale = [sid for sid, session in _sessions.items() if now - session.last_ts > _SESSION_IDLE_S]
    for sid in stale:
        del _sessions[sid]
