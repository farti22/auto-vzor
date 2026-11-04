# TTC (time-to-collision) без калибровки камеры.
# Идея: для сближающейся цели кажущийся размер s ~ 1/Z, значит 1/s линейно
# по времени; tau = s/s_dot = -1/(b*s_now), где b это наклон прямой (Theil–Sen,
# устойчив к выбросам). Зависит только от динамики размера рамки.

def theil_sen_slope(xs: list[float], ys: list[float]) -> float | None:
    """Медиана попарных наклонов; None, если точек < 2 или все x совпадают."""
    if len(xs) < 2:
        return None
    slopes = []
    for i in range(len(xs)):
        for j in range(i + 1, len(xs)):
            dt = xs[j] - xs[i]
            if dt > 1e-6:
                slopes.append((ys[j] - ys[i]) / dt)
    if not slopes:
        return None
    slopes.sort()
    return slopes[len(slopes) // 2]


def scale_ttc(
    samples: list[tuple[float, float]],
    *,
    min_samples: int = 5,
    min_span: float = 0.3,
    max_ttc: float = 8.0,
) -> float | None:
    """tau по истории (t, size) рамки. None: данных мало или объект не сближается.

    Возвращает значение в (0, max_ttc]; None, если tau > max_ttc (далеко/стоит)
    или история не растёт (size не увеличивается, значит точно не приближается).
    """
    if len(samples) < min_samples:
        return None
    ts = [s[0] for s in samples]
    sizes = [s[1] for s in samples]
    if ts[-1] - ts[0] < min_span:
        return None
    oldest, newest = sizes[0], sizes[-1]
    if newest <= oldest * 1.02:
        return None
    b = theil_sen_slope(ts, [1.0 / s for s in sizes])
    if b is None or b >= -1e-6:
        return None
    tau = -1.0 / (b * newest)
    if tau <= 0 or tau > max_ttc:
        return None
    return tau


def in_path(bbox: tuple[float, float, float, float], frame_w: float, frame_h: float) -> bool:
    """Нижняя центральная точка рамки в трапециевидном коридоре движения.

    Коридор сужается к горизонту: у верхней границы (0.5*h) полуширина 0.22*w,
    у низа кадра 0.35*w. Объекты в соседних полосах не должны триггерить.
    """
    x1, y1, x2, y2 = bbox
    cx = (x1 + x2) / 2
    y_bottom = y2
    if y_bottom < frame_h * 0.5:
        return False
    t = min(1.0, (y_bottom - frame_h * 0.5) / (frame_h * 0.5))
    half_w = (0.22 + (0.35 - 0.22) * t) * frame_w
    return abs(cx - frame_w / 2) <= half_w
