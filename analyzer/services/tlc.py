# TLC без калибровки - время до линии при постоянной боковой скорости.
# Зазор и ширина полосы на одной высоте, перспектива в них общая и сокращается.
# tau = gap / (-gap_dot). gap это центр машины

from services.slope import theil_sen_slope

# История короче этого интервала даёт шумный наклон.
_MIN_SAMPLES = 3
_MIN_SPAN = 0.3
# Дальше двух секунд въезд из половинки не предупреждаем.
_TLC_MAX = 2.0


def lane_tlc(
    samples: list[tuple[float, float]],
    *,
    min_samples: int = _MIN_SAMPLES,
    min_span: float = _MIN_SPAN,
    max_tlc: float = _TLC_MAX,
) -> float | None:
    """Время до въезда в свою полосу по истории (t, gap).

    gap уже в долях ширины своей полосы. None, если зазор не сокращается или время больше max_tlc.
    """
    if len(samples) < min_samples:
        return None
    ts = [sample[0] for sample in samples]
    gaps = [sample[1] for sample in samples]
    if ts[-1] - ts[0] < min_span or gaps[-1] <= 0:
        return None
    slope = theil_sen_slope(ts, gaps)
    if slope is None or slope >= -1e-6:
        return None
    tau = gaps[-1] / -slope
    if tau <= 0 or tau > max_tlc:
        return None
    return tau
