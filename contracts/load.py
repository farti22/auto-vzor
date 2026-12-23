# Нагрузка процесса: CPU, RSS и GPU, если карта видна контейнеру.

import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable

log = logging.getLogger("load")

POINTS = ("cpu", "rss_mb", "gpu", "gpu_mem_mb")
_CLK = os.sysconf("SC_CLK_TCK")
_INTERVAL = 5.0


def start(service: str, exporter: Callable[[str, list[dict]], None]) -> None:
    """Фоновый съём раз в несколько секунд. exporter тот же, что у Meter."""
    thread = threading.Thread(
        target=_loop,
        args=(service, exporter),
        name=f"load-{service}",
        daemon=True,
    )
    thread.start()


def sample() -> dict[str, float]:
    """Текущие CPU-тики и память. CPU считается по разнице двух съёмов."""
    ticks, rss_kb = _tree()
    point = {"ticks": float(ticks), "rss_mb": rss_kb / 1024}
    gpu = _gpu()
    if gpu is not None:
        point["gpu"], point["gpu_mem_mb"] = gpu
    return point


def cpu_percent(prev_ticks: float, ticks: float, elapsed: float) -> float:
    if elapsed <= 0 or ticks < prev_ticks:
        return 0.0
    return 100.0 * (ticks - prev_ticks) / (_CLK * elapsed)


def _loop(service: str, exporter: Callable[[str, list[dict]], None]) -> None:
    prev = sample()
    prev_at = time.monotonic()
    while True:
        time.sleep(_INTERVAL)
        now = sample()
        elapsed = time.monotonic() - prev_at
        point = {
            "cpu": cpu_percent(prev["ticks"], now["ticks"], elapsed),
            "rss_mb": now["rss_mb"],
        }
        if "gpu" in now:
            point["gpu"] = now["gpu"]
            point["gpu_mem_mb"] = now["gpu_mem_mb"]
        prev, prev_at = now, time.monotonic()
        try:
            exporter(service, [_gauge(name, value) for name, value in point.items()])
        except Exception:
            log.exception("%s: нагрузка не отправлена", service)


def _gauge(point: str, value: float) -> dict:
    return {"point": point, "n": 1, "sum": value, "max": value, "counts": []}


def _tree() -> tuple[int, int]:
    """Тики CPU и RSS этого процесса вместе с потомками, например ffmpeg."""
    me = os.getpid()
    parent: dict[int, int] = {}
    stat: dict[int, tuple[int, int]] = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        parsed = _stat(pid)
        if parsed is None:
            continue
        ppid, ticks, rss_kb = parsed
        parent[pid] = ppid
        stat[pid] = (ticks, rss_kb)
    kids = {me}
    grew = True
    while grew:
        grew = False
        for pid, ppid in parent.items():
            if ppid in kids and pid not in kids:
                kids.add(pid)
                grew = True
    ticks = 0
    rss_kb = 0
    for pid in kids:
        item = stat.get(pid)
        if item is None:
            continue
        ticks += item[0]
        rss_kb += item[1]
    return ticks, rss_kb


def _stat(pid: int) -> tuple[int, int, int] | None:
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as stat_file:
            raw = stat_file.read()
        with open(f"/proc/{pid}/status", encoding="utf-8") as status_file:
            status = status_file.read()
    except OSError:
        return None
    close = raw.rfind(")")
    fields = raw[close + 2 :].split()
    if len(fields) < 13:
        return None
    ppid = int(fields[1])
    ticks = int(fields[11]) + int(fields[12])
    rss_kb = 0
    for line in status.splitlines():
        if line.startswith("VmRSS:"):
            rss_kb = int(line.split()[1])
            break
    return ppid, ticks, rss_kb


def _gpu() -> tuple[float, float] | None:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=utilization.gpu,memory.used",
                "--format=csv,noheader,nounits",
            ],
            timeout=1,
            stderr=subprocess.DEVNULL,
        )
    except OSError, subprocess.SubprocessError:
        return None
    line = out.decode().strip().splitlines()
    if not line:
        return None
    util, mem = line[0].split(",")
    return float(util), float(mem)
