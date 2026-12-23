# Server говорит детектору разобрать уже зарегистрированную сессию.

import requests

from contracts.schemas import RegisterStream, StartSession
from core.config import DETECTOR_URL
from services import ingest


def models() -> list[str]:
    return requests.get(f"{DETECTOR_URL}/models", timeout=5).json()


def logs(level: str = "", limit: int = 300) -> list[dict]:
    response = requests.get(
        f"{DETECTOR_URL}/logs",
        params={"level": level, "limit": limit},
        timeout=5,
    )
    response.raise_for_status()
    return response.json()


def running() -> list[str]:
    """Какие сессии детектор реально разбирает прямо сейчас."""
    response = requests.get(f"{DETECTOR_URL}/sessions", timeout=5)
    response.raise_for_status()
    return response.json()


def stop(session_id: str) -> None:
    requests.delete(f"{DETECTOR_URL}/sessions/{session_id}", timeout=5)


def start(session_id: str, stream: RegisterStream, model: str) -> None:
    payload = StartSession(
        session_id=session_id,
        source=stream.source,
        video=stream.video,
        rtsp_url=ingest.pull_url(session_id),
        car_id=stream.car_id,
        model=model,
    )
    response = requests.post(
        f"{DETECTOR_URL}/sessions",
        json=payload.model_dump(),
        timeout=30,
    )
    response.raise_for_status()
