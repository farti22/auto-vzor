# Вызовы к server.

import requests

from core.config import DEMO_API_KEY, SERVER_URL


class Backend:
    def _client_headers(self) -> dict[str, str]:
        return {"X-Api-Key": DEMO_API_KEY}

    def models(self) -> list[str]:
        try:
            return requests.get(f"{SERVER_URL}/models", timeout=5).json()
        except requests.RequestException:
            return []

    def upload_video(self, uploaded) -> str | None:
        try:
            response = requests.post(
                f"{SERVER_URL}/videos",
                files={"file": (uploaded.name, uploaded.getvalue(), uploaded.type)},
                timeout=120,
            )
        except requests.RequestException:
            return "Server не ответил"
        if response.ok:
            return None
        try:
            return str(response.json().get("detail", response.text))
        except ValueError:
            return response.text

    def register(
        self,
        source: str,
        video: str = "",
        rtsp_url: str = "",
        model: str = "",
        car_id: str = "",
    ) -> dict | str:
        response = requests.post(
            f"{SERVER_URL}/admin/streams",
            json={
                "source": source,
                "video": video,
                "rtsp_url": rtsp_url,
                "model": model,
                "car_id": car_id.strip(),
            },
            timeout=30,
        )
        if response.ok:
            return response.json()
        try:
            return str(response.json().get("detail", response.text))
        except ValueError:
            return response.text

    def stop(self, session_id: str) -> str | None:
        try:
            response = requests.delete(
                f"{SERVER_URL}/streams/{session_id}",
                headers=self._client_headers(),
                timeout=10,
            )
        except requests.RequestException:
            return "Server не ответил"
        if response.ok:
            return None
        try:
            return str(response.json().get("detail", response.text))
        except ValueError:
            return response.text

    def sessions(self, active: bool = True) -> list[dict]:
        return requests.get(
            f"{SERVER_URL}/sessions",
            params={"active": active},
            headers=self._client_headers(),
            timeout=5,
        ).json()

    def events(self, session_id: str, since: float = 0) -> list[dict]:
        return requests.get(
            f"{SERVER_URL}/events",
            params={"session_id": session_id, "since": since},
            headers=self._client_headers(),
            timeout=5,
        ).json()

    def admin_sessions(self, active: bool = True) -> list[dict]:
        return requests.get(
            f"{SERVER_URL}/admin/sessions",
            params={"active": active},
            timeout=5,
        ).json()

    def admin_archive(self) -> list[dict]:
        return requests.get(f"{SERVER_URL}/admin/archive", timeout=5).json()

    def admin_session(self, session_id: str) -> dict | None:
        response = requests.get(f"{SERVER_URL}/admin/sessions/{session_id}", timeout=5)
        return response.json() if response.ok else None

    def admin_events(self, session_id: str, since: float = 0) -> list[dict]:
        return requests.get(
            f"{SERVER_URL}/admin/events",
            params={"session_id": session_id, "since": since},
            timeout=5,
        ).json()

    def admin_cars(self, client_id: str) -> list[dict]:
        try:
            return requests.get(
                f"{SERVER_URL}/admin/cars",
                params={"client_id": client_id},
                timeout=5,
            ).json()
        except requests.RequestException:
            return []

    def overview(self) -> dict | None:
        try:
            response = requests.get(f"{SERVER_URL}/overview", timeout=5)
        except requests.RequestException:
            return None
        return response.json() if response.ok else None

    def metrics(self, minutes: int = 10) -> dict:
        try:
            return requests.get(
                f"{SERVER_URL}/metrics",
                params={"minutes": minutes},
                timeout=5,
            ).json()
        except requests.RequestException:
            return {"edges": [], "stages": [], "resources": [], "resource_series": []}

    def logs(self, service: str = "", level: str = "", limit: int = 300) -> list[dict]:
        try:
            return requests.get(
                f"{SERVER_URL}/logs",
                params={"service": service, "level": level, "limit": limit},
                timeout=5,
            ).json()
        except requests.RequestException:
            return []

    def settings(self) -> list[dict]:
        return requests.get(f"{SERVER_URL}/settings", timeout=5).json()

    def save_settings(self, payload: dict) -> list[dict] | str:
        response = requests.put(f"{SERVER_URL}/settings", json=payload, timeout=5)
        if response.ok:
            return response.json()
        try:
            return str(response.json().get("detail", response.text))
        except ValueError:
            return response.text

    def reset_settings(self, keys: list[str] | None = None) -> list[dict] | str:
        response = requests.post(f"{SERVER_URL}/settings/reset", json={"keys": keys}, timeout=5)
        if response.ok:
            return response.json()
        try:
            return str(response.json().get("detail", response.text))
        except ValueError:
            return response.text

    def clients(self) -> list[dict]:
        try:
            return requests.get(f"{SERVER_URL}/clients", timeout=5).json()
        except requests.RequestException:
            return []

    def create_client(self, name: str) -> dict | str:
        response = requests.post(f"{SERVER_URL}/clients", json={"name": name}, timeout=5)
        if response.ok:
            return response.json()
        try:
            return str(response.json().get("detail", response.text))
        except ValueError:
            return response.text

    def client_keys(self, client_id: str) -> list[dict]:
        try:
            return requests.get(f"{SERVER_URL}/clients/{client_id}/keys", timeout=5).json()
        except requests.RequestException:
            return []

    def create_key(self, client_id: str, name: str = "") -> dict | str:
        response = requests.post(
            f"{SERVER_URL}/clients/{client_id}/keys",
            json={"name": name},
            timeout=5,
        )
        if response.ok:
            return response.json()
        try:
            return str(response.json().get("detail", response.text))
        except ValueError:
            return response.text

    def delete_client(self, client_id: str) -> str | None:
        return self._delete(f"{SERVER_URL}/clients/{client_id}")

    def delete_key(self, key_id: str) -> str | None:
        return self._delete(f"{SERVER_URL}/keys/{key_id}")

    def _delete(self, url: str) -> str | None:
        try:
            response = requests.delete(url, timeout=10)
        except requests.RequestException:
            return "Server не ответил"
        if response.ok:
            return None
        try:
            return str(response.json().get("detail", response.text))
        except ValueError:
            return response.text
