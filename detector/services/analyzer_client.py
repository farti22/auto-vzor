# Отправка найденных объектов в анализатор.

import requests

from contracts.schemas import DetectionResult
from core.config import ANALYZER_URL


def send(result: DetectionResult) -> None:
    requests.post(f"{ANALYZER_URL}/frames", json=result.model_dump(), timeout=5)
