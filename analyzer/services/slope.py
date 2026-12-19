# Общий устойчивый наклон


def theil_sen_slope(xs: list[float], ys: list[float]) -> float | None:
    """Медиана попарных наклонов. None, если точек меньше двух или все x совпадают."""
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
