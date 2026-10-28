# Простой трекер: один и тот же объект держит track_id между кадрами.

from dataclasses import dataclass


@dataclass
class Track:
    track_id: int
    bbox: tuple[float, float, float, float]


class IoUTracker:
    def __init__(self) -> None:
        self._next_id = 1
        self._tracks: list[Track] = []

    def update(self, boxes: list[tuple[float, float, float, float]]) -> list[int]:
        assigned: list[Track] = []
        ids: list[int] = []
        for box in boxes:
            match = self._best(box, assigned)
            if match is None:
                match = Track(self._next_id, box)
                self._next_id += 1
            else:
                match.bbox = box
            assigned.append(match)
            ids.append(match.track_id)
        self._tracks = assigned
        return ids

    def _best(self, box: tuple[float, float, float, float], assigned: list[Track]) -> Track | None:
        best: Track | None = None
        best_iou = 0.3
        for track in self._tracks:
            if track in assigned:
                continue
            score = _iou(box, track.bbox)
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
