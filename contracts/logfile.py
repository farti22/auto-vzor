# Общий файловый журнал: server и detector пишут в один каталог, UI его читает.

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_NOISE = ("/frames", "/metrics", "/health")
_handlers: dict[str, logging.Handler] = {}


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
