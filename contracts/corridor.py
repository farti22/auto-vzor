# Трапеция полосы. Одна геометрия у анализатора и у DEBUG-рисунка на server.

HORIZON = 0.5
HALF_TOP = 0.22
HALF_BOTTOM = 0.35


def corridor_polygon(frame_w: float, frame_h: float) -> list[tuple[float, float]]:
    """Углы трапеции: верх-лево, верх-право, низ-право, низ-лево."""
    y_top = frame_h * HORIZON
    center = frame_w / 2
    top = HALF_TOP * frame_w
    bottom = HALF_BOTTOM * frame_w
    return [
        (center - top, y_top),
        (center + top, y_top),
        (center + bottom, frame_h),
        (center - bottom, frame_h),
    ]


def in_path(bbox: tuple[float, float, float, float], frame_w: float, frame_h: float) -> bool:
    """Нижняя центральная точка рамки внутри трапеции.

    Коридор сужается к горизонту: на середине кадра полуширина HALF_TOP,
    у нижнего края HALF_BOTTOM. Объект выше горизонта считается не «на земле».
    """
    if frame_w <= 0 or frame_h <= 0:
        return False
    x1, _, x2, y2 = bbox
    if y2 < frame_h * HORIZON:
        return False
    span = frame_h * HORIZON
    t = min(1.0, (y2 - frame_h * HORIZON) / span)
    half_w = (HALF_TOP + (HALF_BOTTOM - HALF_TOP) * t) * frame_w
    return abs((x1 + x2) / 2 - frame_w / 2) <= half_w
