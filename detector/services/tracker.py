# Трекер: один объект держит track_id между кадрами.
# Сопоставление по IoU с ПРЕДСКАЗАННОЙ позицией (последний сдвиг сохраняется),
# поэтому при скрещивании id не прыгают, а пропавший объект догоняется
# экстраполяцией и возвращается со своим id (re-ID).
# Потерянные треки живут MAX_LOST кадров: вернувшийся рядом с прежним местом
# бокс (IoU >= REID_IOU к предсказанной позиции) получает старый id.

from collections import deque
from dataclasses import dataclass, field

MATCH_IOU = 0.3
REID_IOU = 0.2
MAX_LOST = 15
# Ход точки копим по окну: один кадр это шум рамки, стрелка от него крутится.
POSE_KEEP = 12
POSE_MIN = 4


@dataclass(eq=False)
class Track:
    track_id: int
    bbox: tuple[float, float, float, float]
    prev: tuple[float, float, float, float] | None = None
    lost: int = 0  # кадров с момента последнего совпадения
    pose: deque = field(default_factory=lambda: deque(maxlen=POSE_KEEP))
    side: str = ""

    def predicted(self) -> tuple[float, float, float, float]:
        """Куда объект скорее всего сдвинулся: bbox + (bbox - prev)."""
        if self.prev is None:
            return self.bbox
        return tuple(b + (b - p) for b, p in zip(self.bbox, self.prev))

    def advance(self) -> None:
        """Кадр без детекции: возраст +1, позиция экстраполируется тем же сдвигом."""
        self.prev, self.bbox = self.bbox, self.predicted()
        self.lost += 1


class IoUTracker:
    def __init__(self) -> None:
        self._next_id = 1
        self._tracks: list[Track] = []

    def update(self, boxes: list[tuple[float, float, float, float]]) -> list[int]:
        """id в том же порядке, что и рамки."""
        assigned: list[Track] = []
        linked: list[int] = []
        for box in boxes:
            # Сначала живые треки, потом недавно потерянные (re-ID).
            match = self._best(box, assigned, min_iou=MATCH_IOU, lost_ok=False)
            if match is None:
                match = self._best(box, assigned, min_iou=REID_IOU, lost_ok=True)
            if match is None:
                match = Track(self._next_id, box)
                self._next_id += 1
            else:
                if match.lost >= 4:
                    match.pose.clear()
                match.prev = match.bbox
                match.bbox = box
                match.lost = 0
            assigned.append(match)
            linked.append(match.track_id)

        # Не совпавшие треки стареют и двигаются по инерции; слишком старые забываем.
        matched = set(assigned)
        alive: list[Track] = []
        for track in self._tracks:
            if track in matched:
                alive.append(track)
                continue
            track.advance()
            if track.lost <= MAX_LOST:
                alive.append(track)
        alive.extend(t for t in assigned if t not in self._tracks)
        self._tracks = alive
        return linked

    def note_pose(
        self, track_id: int, gap: float, along: float, side: str
    ) -> tuple[float, float] | None:
        """Запомнить зазор до границы. Вернуть, насколько он и ход вдоль неё изменились."""
        for track in self._tracks:
            if track.track_id != track_id:
                continue
            if track.side != side:
                track.pose.clear()
                track.side = side
            track.pose.append((gap, along))
            if len(track.pose) < POSE_MIN:
                return None
            first = track.pose[0]
            return gap - first[0], along - first[1]
        return None

    def _best(
        self,
        box: tuple[float, float, float, float],
        assigned: list[Track],
        *,
        min_iou: float,
        lost_ok: bool,
    ) -> Track | None:
        best: Track | None = None
        best_iou = min_iou
        for track in self._tracks:
            if track in assigned:
                continue
            if (track.lost > 0) != lost_ok:
                continue
            score = _iou(box, track.predicted())
            if score > best_iou:
                best, best_iou = track, score
        return best


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter == 0:
        return 0
    area = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / area if area else 0
