# Файловый журнал сервиса. Хвост читает сам сервис, UI получает строки через server.

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

_NOISE = ("/frames", "/metrics", "/health")
_handlers: dict[str, logging.Handler] = {}
_LINE = re.compile(
    r"^(?P<time>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ "
    r"(?P<level>DEBUG|INFO|WARNING|ERROR|CRITICAL) "
    r"(?P<logger>\S+) "
    r"(?P<message>.*)$"
)
_RANK = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}
_TAIL = 200_000


class _Keep(logging.Filter):
    def __init__(self, access: bool) -> None:
        super().__init__()
        self.access = access

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "metrics":
            return False
        if record.name != "uvicorn.access":
            return True
        if not self.access:
            return False
        message = record.getMessage()
        return not any(part in message for part in _NOISE)


def attach(path: str, *, access: bool = False) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    resolved = str(target.resolve())
    handler = _handlers.get(resolved)
    if handler is None:
        handler = RotatingFileHandler(resolved, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        handler.addFilter(_Keep(access))
        _handlers[resolved] = handler
    for name in ("", "uvicorn.access"):
        if name and not access:
            continue
        logger = logging.getLogger(name)
        if any(getattr(item, "baseFilename", None) == resolved for item in logger.handlers):
            continue
        logger.addHandler(handler)


def read(path: Path, service: str, level: str = "", limit: int = 300) -> list[dict]:
    if not path.is_file():
        return []
    minimum = _RANK.get(level, 0)
    rows = []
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
                "service": service,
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
