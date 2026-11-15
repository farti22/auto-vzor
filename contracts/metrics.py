# Время этапов: гистограмма по корзинам, раз в interval секунд уходит на server.
# Перцентиль считается из корзин, сырые миллисекунды никуда не пишем.

import logging
import threading
import time
from collections.abc import Callable

log = logging.getLogger("metrics")

# Верхние границы корзин, мс. Всё, что дольше последней, падает в отдельный хвост.
BUCKETS = (5, 10, 25, 50, 100, 250, 500, 1000, 2500)


def bucket_index(ms: float) -> int:
    for index, edge in enumerate(BUCKETS):
        if ms <= edge:
            return index
    return len(BUCKETS)


def quantile(counts: list[int], q: float) -> float:
    """Верхняя граница корзины, в которой набирается доля q. Хвост: последняя граница."""
    total = sum(counts)
    if total == 0:
        return 0.0
    need = total * q
    seen = 0
    last = float(BUCKETS[-1])
    for index, count in enumerate(counts):
        seen += count
        edge = float(BUCKETS[index]) if index < len(BUCKETS) else last
        if seen >= need:
            return edge
    return last


class _Bin:
    def __init__(self) -> None:
        self.n = 0
        self.sum = 0.0
        self.max = 0.0
        self.counts = [0] * (len(BUCKETS) + 1)

    def add(self, ms: float) -> None:
        self.n += 1
        self.sum += ms
        if ms > self.max:
            self.max = ms
        self.counts[bucket_index(ms)] += 1

    def export(self) -> dict:
        return {"n": self.n, "sum": self.sum, "max": self.max, "counts": self.counts}


class Meter:
    """Корзины длительностей. Фоновый сброс отдаёт их exporter-у и начинает окно заново."""

    def __init__(
        self,
        name: str,
        interval: float = 10.0,
        exporter: Callable[[str, list[dict]], None] | None = None,
    ) -> None:
        self.name = name
        self.interval = interval
        self._exporter = exporter
        self._bins: dict[str, _Bin] = {}
        self._lock = threading.Lock()
        threading.Thread(target=self._loop, name=f"meter-{name}", daemon=True).start()

    def add(self, point: str, ms: float) -> None:
        with self._lock:
            self._bins.setdefault(point, _Bin()).add(ms)

    def _loop(self) -> None:
        while True:
            time.sleep(self.interval)
            self._flush()

    def _flush(self) -> None:
        with self._lock:
            bins = self._bins
            if not bins:
                return
            self._bins = {}
        points = []
        for point, window in sorted(bins.items()):
            item = {"point": point, **window.export()}
            points.append(item)
            log.info(
                "%s | %s: n=%s avg=%.0f p95=%.0f max=%.0f мс",
                self.name,
                point,
                item["n"],
                item["sum"] / item["n"],
                quantile(item["counts"], 0.95),
                item["max"],
            )
        if self._exporter is None:
            return
        try:
            self._exporter(self.name, points)
        except Exception:
            log.exception("%s: метрики не отправлены", self.name)
