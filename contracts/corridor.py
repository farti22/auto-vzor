# Своя полоса: левый и правый край на сетке по высоте.
# В полосе низ рамки, если отрезок низа пересекает края. Центр для этого не нужен.
# Слева и справа для TLC только половина ширины своей полосы.
# Перед дальним краем короткий буфер: лента обрывается раньше, чем машина впереди.

from pydantic import BaseModel


class Lane(BaseModel):
    """Края своей полосы на равномерной сетке по высоте. Координаты: доли кадра, 0..1.

    top: дальний край, bottom ближе к капоту. left[i] и right[i] лежат на одной высоте.
    """

    top: float
    bottom: float
    left: list[float]
    right: list[float]


# Доля ширины своей полосы слева и справа. Это зона TLC, не целый соседний ряд.
SIDE = 0.5
# Доля высоты кадра перед дальним краем. Машина выше ленты ещё считается в полосе.
AHEAD = 0.08


def in_lane(
    bbox: tuple[float, float, float, float],
    frame_w: float,
    frame_h: float,
    lane: Lane | None,
) -> bool:
    """Низ рамки входит в полосу, если отрезок низа пересекает края на этой высоте."""
    foot = _foot(bbox, frame_w, frame_h, lane)
    if foot is None:
        return False
    x1, x2, left, right = foot
    return x1 <= right and x2 >= left


def side_gap(
    bbox: tuple[float, float, float, float],
    frame_w: float,
    frame_h: float,
    lane: Lane | None,
) -> float | None:
    """Зазор центра машины до своей полосы, в долях её ширины.

    В расчёт попадает только низ рамки в половинке слева или справа. Сам зазор берётся
    от центра: при обгоне рамка растёт и ближний край ползёт к полосе, хотя машина едет прямо.
    None, если рамка уже в своей полосе, дальше половинки или в буфере спереди.
    """
    foot = _foot(bbox, frame_w, frame_h, lane)
    if foot is None or lane is None or bbox[3] / frame_h < lane.top:
        return None
    x1, x2, left, right = foot
    if x1 <= right and x2 >= left:
        return None
    width = right - left
    if width <= 0:
        return None
    half = width * SIDE
    center = (x1 + x2) / 2
    if right < x1 <= right + half:
        return (center - right) / width
    if left - half <= x2 < left:
        return (left - center) / width
    return None


def _foot(
    bbox: tuple[float, float, float, float],
    frame_w: float,
    frame_h: float,
    lane: Lane | None,
) -> tuple[float, float, float, float] | None:
    if lane is None or frame_w <= 0 or frame_h <= 0 or len(lane.left) < 2:
        return None
    if len(lane.left) != len(lane.right):
        return None
    span = lane.bottom - lane.top
    y = bbox[3] / frame_h
    if span <= 0 or y > lane.bottom or y < lane.top - AHEAD:
        return None
    return bbox[0] / frame_w, bbox[2] / frame_w, *edges_at(lane, y)


def edges_at(lane: Lane, y: float) -> tuple[float, float]:
    """Края на высоте y. Выше дальнего края продолжаем наклон первого отрезка."""
    span = lane.bottom - lane.top
    count = len(lane.left) - 1
    if span <= 0 or count <= 0:
        return lane.left[0], lane.right[0]
    t = (y - lane.top) / span * count
    if t < 0:
        index, frac = 0, t
    else:
        index = min(int(t), count - 1)
        frac = t - index
    left = lane.left[index] + (lane.left[index + 1] - lane.left[index]) * frac
    right = lane.right[index] + (lane.right[index + 1] - lane.right[index]) * frac
    return left, right
