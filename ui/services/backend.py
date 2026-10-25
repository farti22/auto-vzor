# Запросы UI к детектору и анализатору.

import requests

from core.config import ANALYZER_URL, DETECTOR_URL


class Backend:
    def models(self) -> list[str]:
        return requests.get(f"{DETECTOR_URL}/models", timeout=5).json()

    def start_session(self, session_id: str, model: str, source: str, video: str = "") -> str | None:
        response = requests.post(
            f"{DETECTOR_URL}/sessions",
            json={"session_id": session_id, "source": source, "video": video, "model": model},
            timeout=30,
        )
        if response.ok:
            return None
        try:
            return str(response.json().get("detail", response.text))
        except ValueError:
            return response.text

    def events(self, session_id: str) -> list[dict]:
        return requests.get(
            f"{ANALYZER_URL}/events",
            params={"session_id": session_id},
            timeout=5,
        ).json()

    def result(self, session_id: str):
        return requests.get(f"{DETECTOR_URL}/sessions/{session_id}", timeout=5)
