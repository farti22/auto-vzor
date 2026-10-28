# Server говорит детектору разобрать уже зарегистрированную сессию.

import requests

from contracts.schemas import RegisterStream, StartSession
from core.config import DETECTOR_URL


def models() -> list[str]:
    return requests.get(f"{DETECTOR_URL}/models", timeout=5).json()


def start(session_id: str, stream: RegisterStream, model: str) -> None:
    payload = StartSession(
        session_id=session_id,
        source=stream.source,
        video=stream.video,
        rtsp_url=stream.rtsp_url,
        model=model,
    )
    response = requests.post(
        f"{DETECTOR_URL}/sessions",
        json=payload.model_dump(),
        timeout=30,
    )
    response.raise_for_status()
