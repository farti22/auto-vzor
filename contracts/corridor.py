# Своя полоса: левый и правый край на сетке по высоте.
# Риск точки: её ход относительно полосы: вдоль края или в область.

import math

from pydantic import BaseModel


class Lane(BaseModel):
    """Края своей полосы на равномерной сетке по высоте. Координаты: доли кадра, 0..1.

    top: дальний край, bottom ближе к капоту. left[i] и right[i] лежат на одной высоте.
    """

    top: float
    bottom: float
    left: list[float]
    right: list[float]


class PointRisk(BaseModel):
    """Ход низа рамки относительно полосы.

    dx, dy: сдвиг за окно кадров относительно своей границы, доли кадра, y вниз.
    Вдоль границы обгон, к границе сближение.
    degrees: 0 вдоль границы, 90 в неё.
    risk: доля хода к границе, 0..1.
    hits: точка уже в полосе, либо зазор до границы сократился и она уже близко.
    """

    dx: float
    dy: float
    degrees: float
    risk: float
    hits: bool


def in_lane(
    bbox: tuple[float, float, float, float],
    frame_w: float,
    frame_h: float,
    lane: Lane | None,
) -> bool:
    """Низ рамки по центру между левым и правым краем полосы."""
    if lane is None or frame_w <= 0 or frame_h <= 0 or len(lane.left) < 2:
        return False
    x = (bbox[0] + bbox[2]) / 2 / frame_w
    y = bbox[3] / frame_h
    span = lane.bottom - lane.top
    if span <= 0 or y < lane.top or y > lane.bottom:
        return False
    left, right = _edges(lane, y)
    return left <= x <= right


def in_outer_half(
    bbox: tuple[float, float, float, float],
    frame_w: float,
    frame_h: float,
    lane: Lane | None,
) -> bool:
    """Центр низа в полосе, но ближе к краю, чем к середине
    """
    if not in_lane(bbox, frame_w, frame_h, lane) or lane is None:
        return False
    x = (bbox[0] + bbox[2]) / 2 / frame_w
    y = bbox[3] / frame_h
    left, right = _edges(lane, y)
    return abs(x - (left + right) / 2) > (right - left) / 4


# Чуть ниже дальнего края машина ещё впереди. Борт начинается дальше, у капота.
_AHEAD = 0.05


def in_front(
    bbox: tuple[float, float, float, float],
    frame_w: float,
    frame_h: float,
    lane: Lane | None,
) -> bool:
    """Низ рамки у дальнего края
    """
    if lane is None or frame_w <= 0 or frame_h <= 0 or len(lane.left) < 2:
        return False
    return bbox[3] / frame_h < lane.top + _AHEAD


# Ближе этого зазора сближение с границей уже считается попаданием. Доли кадра.
_RAY = 0.5
# Меньше этого зазора за окно считаем шумом рамки, не сближением.
_CLOSE = 0.012


def boundary_point(lane: Lane | None, x: float, y: float) -> tuple[float, float] | None:
    """Точка на границе полосы, к которой относится (x, y). Доли кадра."""
    frame = _frame(lane, x, y)
    if frame is None or lane is None:
        return None
    gap, _, side, _, outward = frame
    px = x - gap * outward[0]
    py = y - gap * outward[1]
    if side == "front":
        return min(max(px, lane.left[0]), lane.right[0]), lane.top
    py = min(max(py, lane.top), lane.bottom)
    return _edge_x(lane, py, side), py


def lane_pose(lane: Lane | None, x: float, y: float) -> tuple[float, float, str] | None:
    """Зазор до своей границы, положение вдоль неё и какая это граница.

    Зазор > 0 снаружи. Вдоль боковой границы растёт к капоту.
    """
    frame = _frame(lane, x, y)
    if frame is None:
        return None
    return frame[0], frame[1], frame[2]


def pose_risk(
    lane: Lane | None,
    x: float,
    y: float,
    d_gap: float,
    d_along: float,
    d_y: float | None = None,
) -> PointRisk | None:
    """Стрелка: ход относительно границы. Риск, если зазор до неё сократился.

    У дальней границы берём ход самого низа рамки.
    """
    frame = _frame(lane, x, y)
    if frame is None:
        return None
    gap, _, side, tangent, outward = frame
    dx, dy, along_step = _step(side, tangent, outward, d_gap, d_along)
    inside = in_lane((x, y, x, y), 1.0, 1.0, lane)
    if side == "front" and d_y is not None:
        dy = d_y
        approach = max(0.0, d_y)
    else:
        approach = _approach(gap, d_gap)
    speed = math.hypot(dx, dy)
    if speed < 1e-4:
        return PointRisk(dx=0.0, dy=0.0, degrees=0.0, risk=0.0, hits=inside)
    if approach < _CLOSE:
        approach = 0.0
    return PointRisk(
        dx=dx,
        dy=dy,
        degrees=math.degrees(math.atan2(approach, abs(along_step))),
        risk=min(1.0, approach / speed),
        hits=inside or (approach > 0.0 and abs(gap) <= _RAY),
    )


def _approach(gap: float, d_gap: float) -> float:
    """Насколько зазор до границы сократился. Пересечение границы тоже сближение."""
    before = gap - d_gap
    if before * gap < 0.0:
        return abs(d_gap)
    return max(0.0, abs(before) - abs(gap))


def _step(
    side: str,
    tangent: tuple[float, float],
    outward: tuple[float, float],
    d_gap: float,
    d_along: float,
) -> tuple[float, float, float]:
    if side == "front":
        along_step = d_along
    else:
        along_step = d_along / tangent[1]
    return (
        along_step * tangent[0] + d_gap * outward[0],
        along_step * tangent[1] + d_gap * outward[1],
        along_step,
    )


def _frame(
    lane: Lane | None, x: float, y: float
) -> tuple[float, float, str, tuple[float, float], tuple[float, float]] | None:
    """gap, along, сторона, касательная вдоль границы, нормаль наружу."""
    if lane is None or len(lane.left) < 2 or lane.bottom <= lane.top:
        return None
    side = _side(lane, x, y)
    if side == "front":
        return lane.top - y, x, side, (1.0, 0.0), (0.0, -1.0)
    y_on = min(max(y, lane.top), lane.bottom)
    tangent = _tangent(lane, y_on, side)
    outward = _outward(tangent, side)
    edge = _edge_x(lane, y_on, side)
    gap = (x - edge) * outward[0] + (y - y_on) * outward[1]
    return gap, y, side, tangent, outward


def _side(lane: Lane, x: float, y: float) -> str:
    # У дальнего края объект ещё впереди, даже если он шире полосы.
    # Боковая линия начинается ниже, когда объект уже рядом с капотом.
    if y < lane.top + _AHEAD:
        return "front"
    y_on = min(max(y, lane.top), lane.bottom)
    left, right = _edges(lane, y_on)
    return "left" if x <= (left + right) / 2 else "right"


def _tangent(lane: Lane, y: float, side: str) -> tuple[float, float]:
    span = lane.bottom - lane.top
    y0 = max(lane.top, y - span * 0.2)
    y1 = min(lane.bottom, y + span * 0.2)
    if y1 - y0 < 1e-4:
        y0, y1 = lane.top, lane.bottom
    tx = _edge_x(lane, y1, side) - _edge_x(lane, y0, side)
    ty = y1 - y0
    norm = math.hypot(tx, ty) or 1.0
    return tx / norm, ty / norm


def _outward(tangent: tuple[float, float], side: str) -> tuple[float, float]:
    # Вправо от хода к капоту. У левой границы наружу смотрит в противоположную сторону.
    right = (tangent[1], -tangent[0])
    return right if side == "right" else (-right[0], -right[1])


def _edge_x(lane: Lane, y: float, side: str) -> float:
    left, right = _edges(lane, y)
    return left if side == "left" else right


def _edges(lane: Lane, y: float) -> tuple[float, float]:
    span = lane.bottom - lane.top
    t = (y - lane.top) / span * (len(lane.left) - 1)
    index = min(max(int(t), 0), len(lane.left) - 2)
    frac = min(max(t - index, 0.0), 1.0)
    left = lane.left[index] + (lane.left[index + 1] - lane.left[index]) * frac
    right = lane.right[index] + (lane.right[index + 1] - lane.right[index]) * frac
    return left, right
