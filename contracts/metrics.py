# Точки замера задержки (для метрик и НФТ). Накопление в памяти,
# периодический сброс в лог: avg / p95 / max по каждой точке.

import logging
import threading
import time

log = logging.getLogger("metrics")


class Meter:
    """Счётчик длительностей. Раз в interval секунд логирует сводку и чистится."""

    def __init__(self, name: str, interval: float = 10.0) -> None:
        self.name = name
        self.interval = interval
        self._samples: dict[str, list[float]] = {}
        self._last_flush = time.monotonic()
        self._lock = threading.Lock()

    def add(self, point: str, ms: float) -> None:
        with self._lock:
            self._samples.setdefault(point, []).append(ms)
            now = time.monotonic()
            if now - self._last_flush < self.interval:
                return
            self._last_flush = now
            lines = []
            for point, samples in sorted(self._samples.items()):
                samples.sort()
                n = len(samples)
                avg = sum(samples) / n
                p95 = samples[min(n - 1, int(n * 0.95))]
                lines.append(f"{point}: n={n} avg={avg:.0f} p95={p95:.0f} max={samples[-1]:.0f} мс")
            self._samples.clear()
        for line in lines:
            log.info("%s | %s", self.name, line)
