# Обёртка над REST server (то же API, что у бортовой системы).

import requests

from core.config import SERVER_URL


class Backend:
    def models(self) -> list[str]:
        return requests.get(f"{SERVER_URL}/models", timeout=5).json()

    def register(self, source: str, video: str = "", rtsp_url: str = "", model: str = "") -> dict | str:
        response = requests.post(
            f"{SERVER_URL}/streams",
            json={"source": source, "video": video, "rtsp_url": rtsp_url, "model": model},
            timeout=30,
        )
        if response.ok:
            return response.json()
        try:
            return str(response.json().get("detail", response.text))
        except ValueError:
            return response.text

    def sessions(self) -> list[dict]:
        return requests.get(f"{SERVER_URL}/sessions", timeout=5).json()

    def session(self, session_id: str) -> dict | None:
        response = requests.get(f"{SERVER_URL}/sessions/{session_id}", timeout=5)
        return response.json() if response.ok else None

    def events(self, session_id: str, since: float = 0) -> list[dict]:
        return requests.get(
            f"{SERVER_URL}/events",
            params={"session_id": session_id, "since": since},
            timeout=5,
        ).json()

    def detections(self, session_id: str):
        return requests.get(f"{SERVER_URL}/sessions/{session_id}/detections", timeout=5)
