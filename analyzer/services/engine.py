# Анализ: TTC из роста рамки (services/ttc.py) + машина уровней риска.
# События шлём только на повышение уровня, и только для объектов в коридоре
# движения; повышение требует persist_k кадров подряд, понижение идёт с гистерезисом.

from collections import deque
from dataclasses import dataclass, field

from contracts.schemas import DetectionResult, Event
from services.ttc import in_path, scale_ttc

# (уровень, тип события, порог tau, с); уровень 0 = NORMAL без событий.
LEVELS: list[tuple[int, str, float]] = [
    (1, "attention", 4.0),
    (2, "approaching", 2.5),
    (3, "collision_risk", 1.2),
]
PERSIST_K = 3          # кадров подряд ниже порога для повышения уровня
HYSTERESIS = 1.2       # понижение: tau должен превысить порог*гистерезис
HISTORY_LEN = 12       # окно истории размеров рамки (кадров)
SESSION_IDLE_S = 600   # состояние сессии забываем после паузы

MESSAGE = {
    "attention": "Объект в зоне внимания",
    "approaching": "Объект приближается",
    "collision_risk": "Риск столкновения!",
}


@dataclass
class _Track:
    sizes: deque = field(default_factory=lambda: deque(maxlen=HISTORY_LEN))
    level: int = 0
    below: int = 0      # сколько кадров подряд tau ниже порога следующего уровня
    above: int = 0      # сколько кадров подряд tau выше порога текущего (гистерезис)


@dataclass
class _Session:
    tracks: dict = field(default_factory=dict)
    last_ts: float = 0.0


_sessions: dict[str, _Session] = {}


def analyze(result: DetectionResult) -> list[Event]:
    session = _sessions.setdefault(result.session_id, _Session())
    session.last_ts = result.timestamp
    _prune(result.timestamp)

    events: list[Event] = []
    for det in result.detections:
        box = (det.bbox.x1, det.bbox.y1, det.bbox.x2, det.bbox.y2)
        track = session.tracks.setdefault(det.track_id, _Track())
        track.sizes.append((result.timestamp, det.bbox.y2 - det.bbox.y1))

        if not in_path(box, result.frame_w, result.frame_h):
            track.level = 0
            track.below = 0
            continue

        tau = scale_ttc(list(track.sizes))
        event = _step(track, tau, result, det.track_id)
        if event:
            events.append(event)
    return events


def _step(track: _Track, tau: float | None, result: DetectionResult, track_id: int) -> Event | None:
    """Один шаг машины уровней; вернуть событие при повышении."""
    if track.level < len(LEVELS):
        _, _, threshold = LEVELS[track.level]
        if tau is not None and tau < threshold:
            track.below += 1
            track.above = 0
        else:
            track.below = 0

        if track.below >= PERSIST_K:
            track.level += 1
            track.below = 0
            track.above = 0
            _, event_type, _ = LEVELS[track.level - 1]
            message = MESSAGE[event_type]
            if tau is not None:
                message = f"{message} (TTC {tau:.1f} c)"
            return Event(
                session_id=result.session_id,
                frame_id=result.frame_id,
                timestamp=result.timestamp,
                type=event_type,
                track_id=track_id,
                message=message,
            )
        return None

    # Высший уровень: сбрасываем только по гистерезису.
    _, _, threshold = LEVELS[-1]
    if tau is None or tau > threshold * HYSTERESIS:
        track.above += 1
        if track.above >= PERSIST_K:
            track.level = 0
            track.above = 0
    else:
        track.above = 0
    return None


def _prune(now: float) -> None:
    stale = [
        sid for sid, s in _sessions.items() if now - s.last_ts > SESSION_IDLE_S
    ]
    for sid in stale:
        del _sessions[sid]
