# Хвост server.log и detector.log. Строки без стандартного префикса пропускаем.

import re
from pathlib import Path

_LINE = re.compile(
    r"^(?P<time>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ "
    r"(?P<level>DEBUG|INFO|WARNING|ERROR|CRITICAL) "
    r"(?P<logger>\S+) "
    r"(?P<message>.*)$"
)
_RANK = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}
_TAIL = 200_000


def read(directory: Path, service: str = "", level: str = "", limit: int = 300) -> list[dict]:
    names = [service] if service else ["server", "detector"]
    minimum = _RANK.get(level, 0)
    rows = []
    for name in names:
        path = directory / f"{name}.log"
        if not path.is_file():
            continue
        for line in _tail(path).splitlines():
            match = _LINE.match(line)
            if match is None:
                continue
            if minimum and _RANK[match["level"]] < minimum:
                continue
            rows.append(
                {
                    "time": match["time"][11:],
                    "sort": match["time"],
                    "service": name,
                    "level": match["level"],
                    "logger": match["logger"],
                    "message": match["message"],
                }
            )
    rows.sort(key=lambda row: row["sort"], reverse=True)
    return rows[:limit]


def _tail(path: Path) -> str:
    with path.open("rb") as handle:
        handle.seek(0, 2)
        handle.seek(max(0, handle.tell() - _TAIL))
        return handle.read().decode("utf-8", errors="replace")
