# TTC по росту рамки, уровни и отдельные ситуации (выезд, тормоз, съезд).
# Событие по лестнице только когда уровень растёт. Ситуация один раз на трек.
# Вне полосы размер не копим, пока вектор точки не смотрит в полосу.

from collections import deque
from dataclasses import dataclass, field
from statistics import median

from contracts.corridor import in_front, in_lane, in_outer_half
from contracts.schemas import CLASS_LABEL, Detection, DetectionResult, Event
from core.settings import cfg
from services.ttc import scale_ttc

# Эти константы из админки не крутим.
_HISTORY_LEN = 12
_HYSTERESIS = 1.2
_SESSION_IDLE_S = 600
_TRACK_MISS_MAX = 15
_SUDDEN_HOLD = 2
_DRIFT_OUTSIDE_MIN = 3
_DRIFT_HOLD = 2
_DRIFT_GIVE_UP = 4
_HARD_BRAKE_MIN = 8
_HARD_BRAKE_FLAT = 1.03

SUDDEN_MESSAGE = {
    "person": "Человек на дороге",
    "vehicle": "Машина вклинилась в полосу",
    "obstacle": "Препятствие в полосе",
}
HARD_BRAKE_MESSAGE = "Машина впереди резко тормозит"
DRIFT_MESSAGE = "Съезд к препятствию"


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
    level: int = 0
    below: int = 0
    above: int = 0
    outside_run: int = 0
    missed: int = 0
    close_run: int = 0
    saw_outside: bool = False
    saw_inside_far: bool = False
    sudden_sent: bool = False
    hard_brake_sent: bool = False
    drift_sent: bool = False
    drift_armed: bool = False
    drift_cx: float = 0.0
    drift_h: float = 0.0
    inside_since_arm: int = 0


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
    for det in result.detections:
        seen.add(det.track_id)
        track = session.tracks.setdefault(det.track_id, _Track())
        track.missed = 0
        box = (det.bbox.x1, det.bbox.y1, det.bbox.x2, det.bbox.y2)
        cx = (det.bbox.x1 + det.bbox.x2) / 2
        height = det.bbox.y2 - det.bbox.y1
        inside = in_lane(box, result.frame_w, result.frame_h, result.lane)
        # Вектор в область включает TTC ещё снаружи
        counts = det.risk.hits if det.risk is not None else inside
        if not inside and not in_front(box, result.frame_w, result.frame_h, result.lane):
            _leave(track, cx, height, keep_sizes=counts)
        if not counts:
            continue
        if height > 0:
            track.sizes.append((result.timestamp, height))
            while len(track.sizes) > _HISTORY_LEN:
                track.sizes.popleft()
        tau = scale_ttc(list(track.sizes))
        event = _step(track, tau, result, det)
        if event:
            events.append(event)
        if not inside:
            continue
        track.outside_run = 0
        if det.bbox.y2 >= cfg.get("analyzer.close_y") * result.frame_h:
            track.close_run += 1
        else:
            track.close_run = 0
            track.saw_inside_far = True
        events.extend(_situations(track, det, result, cx, height))
        brake = _hard_brake(track, det, result, tau)
        if brake:
            events.append(brake)

    for track_id, track in list(session.tracks.items()):
        if track_id in seen:
            continue
        track.missed += 1
        if track.missed > _TRACK_MISS_MAX:
            del session.tracks[track_id]
    return events


def _leave(track: _Track, cx: float, height: float, keep_sizes: bool = False) -> None:
    """Кадр вне коридора. keep_sizes: вектор уже входит в полосу, историю TTC не стираем."""
    persist_k = cfg.get("analyzer.persist_k")
    track.outside_run += 1
    track.close_run = 0
    track.inside_since_arm = 0
    if not keep_sizes:
        track.below = 0
    if height > 0 and (track.saw_outside or track.outside_run >= _DRIFT_OUTSIDE_MIN):
        track.saw_outside = True
        track.drift_armed = True
        track.drift_cx = cx
        track.drift_h = height
    if keep_sizes or track.outside_run < persist_k:
        return
    if track.level > 0:
        track.level -= 1
    track.outside_run = 0
    track.above = 0
    track.sizes.clear()


def _situations(
    track: _Track,
    det: Detection,
    result: DetectionResult,
    cx: float,
    height: float,
) -> list[Event]:
    events: list[Event] = []
    drift = _drift(track, det, result, cx, height)
    if drift:
        track.sudden_sent = True
        events.append(drift)
    sudden = _sudden(track, det, result, cx)
    if sudden:
        events.append(sudden)
    side = _from_the_side(track, det, result, height)
    if side:
        events.append(side)
    return events


def _sudden(track: _Track, det: Detection, result: DetectionResult, cx: float) -> Event | None:
    """Вход в близкий коридор

    Машина или препятствие считаются вклиниванием только при заметном
    боковом сдвиге.
    """
    if track.sudden_sent or track.close_run < _SUDDEN_HOLD:
        return None
    if track.drift_armed and det.cls != "person":
        return None
    if det.cls == "person":
        if track.saw_inside_far and not track.saw_outside:
            return None
    elif not track.saw_outside or result.frame_w <= 0:
        return None
    elif abs(cx - track.drift_cx) / result.frame_w < cfg.get("analyzer.lateral_creep"):
        return None
    track.sudden_sent = True
    return _make(result, det.track_id, "sudden_appearance", SUDDEN_MESSAGE[det.cls])


def _from_the_side(
    track: _Track,
    det: Detection,
    result: DetectionResult,
    height: float,
) -> Event | None:
    if track.sudden_sent or det.cls != "vehicle" or track.close_run < _SUDDEN_HOLD:
        return None
    box = (det.bbox.x1, det.bbox.y1, det.bbox.x2, det.bbox.y2)
    if not in_outer_half(box, result.frame_w, result.frame_h, result.lane):
        return None
    if len(track.sizes) < _SUDDEN_HOLD:
        return None
    earlier = track.sizes[-_SUDDEN_HOLD][1]
    if earlier <= 0 or height < earlier * cfg.get("analyzer.hard_brake_grow"):
        return None
    track.sudden_sent = True
    return _make(result, det.track_id, "sudden_appearance", SUDDEN_MESSAGE["vehicle"])


def _drift(
    track: _Track,
    det: Detection,
    result: DetectionResult,
    cx: float,
    height: float,
) -> Event | None:
    """Объект сбоку вошёл к центру и вырос: камера рыскает к нему, не он обгоняется."""
    if (
        not track.drift_armed
        or track.drift_sent
        or det.cls == "person"
        or det.bbox.y2 < cfg.get("analyzer.close_y") * result.frame_h
    ):
        return None
    lateral = abs(cx - track.drift_cx) / result.frame_w
    if lateral >= cfg.get("analyzer.lateral_creep"):
        track.drift_armed = False
        return None
    track.inside_since_arm += 1
    closer = abs(cx - result.frame_w / 2) < abs(track.drift_cx - result.frame_w / 2)
    grown = track.drift_h > 0 and height >= track.drift_h * cfg.get("analyzer.drift_grow")
    if track.inside_since_arm >= _DRIFT_HOLD and closer and grown:
        track.drift_sent = True
        track.drift_armed = False
        return _make(result, det.track_id, "drift", DRIFT_MESSAGE)
    if track.inside_since_arm >= _DRIFT_HOLD and not closer:
        track.drift_armed = False
    elif track.inside_since_arm >= _DRIFT_GIVE_UP:
        track.drift_armed = False
    return None


def _hard_brake(
    track: _Track,
    det: Detection,
    result: DetectionResult,
    tau: float | None,
) -> Event | None:
    """Машина в середине полосы: сначала размер стоял, потом резко вырос.

    У края тот же рост означает заход сбоку, не торможение впереди.
    """
    if track.hard_brake_sent or det.cls != "vehicle":
        return None
    box = (det.bbox.x1, det.bbox.y1, det.bbox.x2, det.bbox.y2)
    if in_outer_half(box, result.frame_w, result.frame_h, result.lane):
        return None
    if tau is None or tau >= cfg.get("analyzer.hard_brake_tau"):
        return None
    if len(track.sizes) < _HARD_BRAKE_MIN:
        return None
    heights = [size for _, size in track.sizes]
    mid = len(heights) // 2
    first, second = heights[:mid], heights[mid:]
    if first[0] <= 0 or first[-1] > first[0] * _HARD_BRAKE_FLAT:
        return None
    if median(second) <= median(first) * cfg.get("analyzer.hard_brake_grow"):
        return None
    track.hard_brake_sent = True
    return _make(result, det.track_id, "hard_brake", f"{HARD_BRAKE_MESSAGE} (TTC {tau:.1f} c)")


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
