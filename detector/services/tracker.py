# Трекер: один объект держит track_id между кадрами.
# Потерянные треки живут max_lost кадров: вернувшийся рядом с прежним местом
# бокс (IoU >= REID_IOU) получает старый id, а не новый. Иначе анализатор
# принимал бы его за новый объект и кричал о "внезапном появлении".

from dataclasses import dataclass

MATCH_IOU = 0.3
REID_IOU = 0.2
MAX_LOST = 15


@dataclass(eq=False)
class Track:
    track_id: int
    bbox: tuple[float, float, float, float]
    lost: int = 0  # кадров с момента последнего совпадения


class IoUTracker:
    def __init__(self) -> None:
        self._next_id = 1
        self._tracks: list[Track] = []

    def update(self, boxes: list[tuple[float, float, float, float]]) -> list[int]:
        assigned: list[Track] = []
        ids: list[int] = []
        for box in boxes:
            # Сначала живые треки, потом недавно потерянные (re-ID).
            match = self._best(box, assigned, min_iou=MATCH_IOU, lost_ok=False)
            if match is None:
                match = self._best(box, assigned, min_iou=REID_IOU, lost_ok=True)
            if match is None:
                match = Track(self._next_id, box)
                self._next_id += 1
            else:
                match.bbox = box
                match.lost = 0
            assigned.append(match)
            ids.append(match.track_id)

        # Не совпавшие треки стареют; слишком старые забываем.
        matched = set(assigned)
        alive: list[Track] = []
        for track in self._tracks:
            if track in matched:
                alive.append(track)
                continue
            track.lost += 1
            if track.lost <= MAX_LOST:
                alive.append(track)
        alive.extend(t for t in assigned if t not in self._tracks)
        self._tracks = alive
        return ids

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
