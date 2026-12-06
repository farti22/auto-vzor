# TTC без калибровки камеры.
# Размер рамки s примерно 1/Z, значит 1/s линейно по времени.
# tau = s/s_dot = -1/(b*s_now), где b - наклон прямой (Theil-Sen, устойчив к выбросам).
# Считаем только по тому, как меняется размер рамки.

from core.settings import cfg

# История должна покрыть хотя бы этот интервал, иначе наклон шумный.
_MIN_SPAN = 0.3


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
    min_samples: int | None = None,
    min_span: float | None = None,
    max_ttc: float | None = None,
    grow_min: float | None = None,
) -> float | None:
    """Время до столкновения по истории (t, size) рамки.

    Пороги по умолчанию из настроек. None, если точек мало, размер не растёт
    или tau больше max_ttc: объект далеко или стоит.
    """
    if min_samples is None:
        min_samples = cfg.get("analyzer.ttc.min_samples")
    if min_span is None:
        min_span = _MIN_SPAN
    if max_ttc is None:
        max_ttc = cfg.get("analyzer.ttc.max_ttc")
    if grow_min is None:
        grow_min = cfg.get("analyzer.ttc.grow_min")
    if len(samples) < min_samples:
        return None
    ts = [s[0] for s in samples]
    sizes = [s[1] for s in samples]
    if ts[-1] - ts[0] < min_span:
        return None
    oldest, newest = sizes[0], sizes[-1]
    if newest <= oldest * grow_min:
        return None
    b = theil_sen_slope(ts, [1.0 / s for s in sizes])
    if b is None or b >= -1e-6:
        return None
    tau = -1.0 / (b * newest)
    if tau <= 0 or tau > max_ttc:
        return None
    return tau
