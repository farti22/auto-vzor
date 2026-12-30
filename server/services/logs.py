# Хвост логов server и detector. Detector отдаёт свой журнал по HTTP.

import requests

from contracts import logfile
from core.config import LOGS_DIR
from services import detector_client

_SERVICES = ("server", "detector")


def read(service: str = "", level: str = "", limit: int = 300) -> list[dict]:
    names = [service] if service else list(_SERVICES)
    rows = []
    if "server" in names:
        rows.extend(logfile.read(LOGS_DIR / "server.log", "server", level, limit))
    if "detector" in names:
        try:
            rows.extend(detector_client.logs(level, limit))
        except requests.RequestException:
            pass
    rows.sort(key=lambda row: row["sort"], reverse=True)
    return rows[:limit]
