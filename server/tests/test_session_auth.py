# Ключ обязателен, чужая сессия не отдаётся.
# Запуск: PYTHONPATH=server:. python server/tests/test_session_auth.py

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("DETECTOR_URL", "http://detector:8000")
os.environ.setdefault("ANALYZER_URL", "http://analyzer:8000")
os.environ.setdefault("DATA_DIR", "/tmp")

from fastapi import HTTPException

from api.auth import require_client
from api.routes import _session_or_404, admin_create_stream
from contracts.schemas import RegisterStream, Session


def _session(client_id: str = "demo") -> Session:
    return Session(
        session_id="s" * 32,
        source="file",
        video="dtp_1.mp4",
        client_id=client_id,
        model="test",
        created_at=1.0,
    )


class SessionAuthTest(unittest.TestCase):
    def test_missing_key(self) -> None:
        with self.assertRaises(HTTPException) as raised:
            require_client(None)
        self.assertEqual(raised.exception.status_code, 401)

    def test_bad_key(self) -> None:
        with patch("api.auth.clients.resolve", return_value=None):
            with self.assertRaises(HTTPException) as raised:
                require_client("key_bad")
        self.assertEqual(raised.exception.status_code, 401)

    def test_good_key(self) -> None:
        caller = {"client_id": "demo", "key_id": "k"}
        with patch("api.auth.clients.resolve", return_value=caller):
            self.assertEqual(require_client("key_demo"), caller)

    def test_own_session(self) -> None:
        found = _session("acme")
        with patch("api.routes.store.get_session", return_value=found):
            self.assertEqual(_session_or_404(found.session_id, "acme"), found)

    def test_foreign_session_hidden(self) -> None:
        found = _session("acme")
        with patch("api.routes.store.get_session", return_value=found):
            with self.assertRaises(HTTPException) as raised:
                _session_or_404(found.session_id, "demo")
        self.assertEqual(raised.exception.status_code, 404)

    def test_missing_session(self) -> None:
        with patch("api.routes.store.get_session", return_value=None):
            with self.assertRaises(HTTPException) as raised:
                _session_or_404("missing")
        self.assertEqual(raised.exception.status_code, 404)

    def test_demo_closed_in_prod(self) -> None:
        stream = RegisterStream(source="stream", rtsp_url="rtsp://mediamtx:8554/phone")
        with patch("api.routes.DEV", False):
            with self.assertRaises(HTTPException) as raised:
                admin_create_stream(stream)
        self.assertEqual(raised.exception.status_code, 404)
