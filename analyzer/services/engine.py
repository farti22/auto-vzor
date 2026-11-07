# Анализ: TTC из роста рамки + машина уровней + ситуации (выезд, тормоз, съезд).
# Лестница шлёт событие только при повышении. Ситуация — один раз на трек.
# Вне коридора размер не копим: уровень падает на один за PERSIST_K кадров.

from collections import deque
from dataclasses import dataclass, field
from statistics import median

from contracts.corridor import in_path
from contracts.schemas import CLASS_LABEL, Detection, DetectionResult, Event
from services.ttc import MIN_SAMPLES, scale_ttc

# (уровень, тип события, порог tau, с); уровень 0 = норма без события.
LEVELS: list[tuple[int, str, float]] = [
    (1, "attention", 4.0),
    (2, "approaching", 2.5),
    (3, "collision_risk", 1.2),
]
PERSIST_K = 3
HYSTERESIS = 1.2
HISTORY_LEN = 12
SESSION_IDLE_S = 600
TRACK_MISS_MAX = 15

# Низ рамки ниже этой доли кадра — объект уже близко, не у горизонта.
CLOSE_Y = 0.62
SUDDEN_HOLD = 2
DRIFT_OUTSIDE_MIN = 3
DRIFT_GROW = 1.05
DRIFT_HOLD = 2
DRIFT_GIVE_UP = 4
# Доля ширины кадра. Меньше — объект едва пересёк границу (съезд),
# больше — он перестроился поперёк (вклинивание, не съезд).
LATERAL_CREEP = 0.15
HARD_BRAKE_MIN = 8
HARD_BRAKE_FLAT = 1.03
HARD_BRAKE_GROW = 1.12
HARD_BRAKE_TAU = 4.0

SUDDEN_MESSAGE = {
    "person": "Человек на дороге",
    "vehicle": "Машина вклинилась в полосу",
    "obstacle": "Препятствие в полосе",
}
HARD_BRAKE_MESSAGE = "Машина впереди резко тормозит"
DRIFT_MESSAGE = "Съезд к препятствию"


@dataclass
class _Track:
    sizes: deque = field(default_factory=lambda: deque(maxlen=HISTORY_LEN))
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

    events: list[Event] = []
    seen: set[int] = set()
    for det in result.detections:
        seen.add(det.track_id)
        track = session.tracks.setdefault(det.track_id, _Track())
        track.missed = 0
        box = (det.bbox.x1, det.bbox.y1, det.bbox.x2, det.bbox.y2)
        cx = (det.bbox.x1 + det.bbox.x2) / 2
        height = det.bbox.y2 - det.bbox.y1
        inside = in_path(box, result.frame_w, result.frame_h)
        if not inside:
            _leave(track, cx, height)
            continue
        track.outside_run = 0
        if height > 0:
            track.sizes.append((result.timestamp, height))
        if det.bbox.y2 >= CLOSE_Y * result.frame_h:
            track.close_run += 1
        else:
            track.close_run = 0
            track.saw_inside_far = True
        events.extend(_situations(track, det, result, cx, height))
        tau = scale_ttc(list(track.sizes))
        event = _step(track, tau, result, det)
        if event:
            events.append(event)
        brake = _hard_brake(track, det, result, tau)
        if brake:
            events.append(brake)

    for track_id, track in list(session.tracks.items()):
        if track_id in seen:
            continue
        track.missed += 1
        if track.missed > TRACK_MISS_MAX:
            del session.tracks[track_id]
    return events


def _leave(track: _Track, cx: float, height: float) -> None:
    """Кадр вне коридора: не пишем размер, уровень снижаем по одному."""
    track.outside_run += 1
    track.close_run = 0
    track.inside_since_arm = 0
    track.below = 0
    if height > 0 and (track.saw_outside or track.outside_run >= DRIFT_OUTSIDE_MIN):
        track.saw_outside = True
        track.drift_armed = True
        track.drift_cx = cx
        track.drift_h = height
    if track.outside_run < PERSIST_K:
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
    return events


def _sudden(track: _Track, det: Detection, result: DetectionResult, cx: float) -> Event | None:
    """Вход в близкий коридор. Машина впереди с первого кадра — не это.

    Машина или препятствие считаются вклиниванием только при заметном
    боковом сдвиге. Возврат на то же место после короткого выхода — нет.
    """
    if track.sudden_sent or track.close_run < SUDDEN_HOLD:
        return None
    if track.drift_armed and det.cls != "person":
        return None
    if det.cls == "person":
        if track.saw_inside_far and not track.saw_outside:
            return None
    elif not track.saw_outside or result.frame_w <= 0:
        return None
    elif abs(cx - track.drift_cx) / result.frame_w < LATERAL_CREEP:
        return None
    track.sudden_sent = True
    return _make(result, det.track_id, "sudden_appearance", SUDDEN_MESSAGE[det.cls])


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
        or det.bbox.y2 < CLOSE_Y * result.frame_h
    ):
        return None
    lateral = abs(cx - track.drift_cx) / result.frame_w
    if lateral >= LATERAL_CREEP:
        track.drift_armed = False
        return None
    track.inside_since_arm += 1
    closer = abs(cx - result.frame_w / 2) < abs(track.drift_cx - result.frame_w / 2)
    grown = track.drift_h > 0 and height >= track.drift_h * DRIFT_GROW
    if track.inside_since_arm >= DRIFT_HOLD and closer and grown:
        track.drift_sent = True
        track.drift_armed = False
        return _make(result, det.track_id, "drift", DRIFT_MESSAGE)
    if track.inside_since_arm >= DRIFT_HOLD and not closer:
        track.drift_armed = False
    elif track.inside_since_arm >= DRIFT_GIVE_UP:
        track.drift_armed = False
    return None


def _hard_brake(
    track: _Track,
    det: Detection,
    result: DetectionResult,
    tau: float | None,
) -> Event | None:
    """Машина уже в полосе: сначала размер стоял, потом резко вырос."""
    if track.hard_brake_sent or det.cls != "vehicle":
        return None
    if tau is None or tau >= HARD_BRAKE_TAU or len(track.sizes) < HARD_BRAKE_MIN:
        return None
    heights = [size for _, size in track.sizes]
    mid = len(heights) // 2
    first, second = heights[:mid], heights[mid:]
    if first[0] <= 0 or first[-1] > first[0] * HARD_BRAKE_FLAT:
        return None
    if median(second) <= median(first) * HARD_BRAKE_GROW:
        return None
    track.hard_brake_sent = True
    return _make(result, det.track_id, "hard_brake", f"{HARD_BRAKE_MESSAGE} (TTC {tau:.1f} c)")


def _step(track: _Track, tau: float | None, result: DetectionResult, det: Detection) -> Event | None:
    """Шаг лестницы. Понижение на один уровень, повышение сразу до фактического порога."""
    measurable = len(track.sizes) >= MIN_SAMPLES
    if track.level > 0 and measurable:
        threshold = LEVELS[track.level - 1][2]
        if tau is None or tau > threshold * HYSTERESIS:
            track.below = 0
            track.above += 1
            if track.above >= PERSIST_K:
                track.level -= 1
                track.above = 0
            return None
        track.above = 0

    if track.level >= len(LEVELS) or not measurable or tau is None:
        track.below = 0
        return None

    target = track.level
    for level, _, threshold in LEVELS:
        if tau < threshold:
            target = level
    if target <= track.level:
        track.below = 0
        return None
    track.below += 1
    if track.below < PERSIST_K:
        return None
    track.level = target
    track.below = 0
    track.above = 0
    event_type = LEVELS[target - 1][1]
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
    stale = [sid for sid, session in _sessions.items() if now - session.last_ts > SESSION_IDLE_S]
    for sid in stale:
        del _sessions[sid]
