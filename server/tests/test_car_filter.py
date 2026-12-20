# Фильтр сессий и событий по машине, car_id в событии.
# Запуск: PYTHONPATH=server:. python server/tests/test_car_filter.py

import os
import unittest

os.environ.setdefault("DETECTOR_URL", "http://detector:8000")
os.environ.setdefault("ANALYZER_URL", "http://analyzer:8000")
os.environ.setdefault("DATA_DIR", "/tmp")
os.environ.setdefault("DEMO_API_KEY", "key_demo")
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://auto_vzor:auto_vzor@localhost:5432/auto_vzor",
)

from contracts.schemas import Event, OpenStream, RegisterStream
from services import clients, store


def _event(session_id: str, timestamp: float) -> Event:
    return Event(
        session_id=session_id,
        frame_id=1,
        timestamp=timestamp,
        type="attention",
        track_id=1,
        message="Человек в зоне внимания",
    )


class CarFilterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        store.init()

    def setUp(self) -> None:
        self.session_ids: list[str] = []

    def tearDown(self) -> None:
        for session_id in self.session_ids:
            store.delete_session(session_id)

    def _session(self, car_id: str, client_id: str) -> str:
        session = store.add_session(
            RegisterStream(
                source="stream",
                rtsp_url=f"rtsp://cam/{car_id}/{client_id}",
                car_id=car_id,
            ),
            "test",
            client_id=client_id,
        )
        self.session_ids.append(session.session_id)
        return session.session_id

    def test_open_stream_has_no_file_fields(self) -> None:
        self.assertEqual(set(OpenStream.model_fields), {"rtsp_url", "car_id"})

    def test_sessions_by_car(self) -> None:
        first = self._session("car-a", "acme")
        self._session("car-b", "acme")
        found = store.list_sessions(active_only=True, client_id="acme", car_id="car-a")
        self.assertEqual([item.session_id for item in found], [first])

    def test_events_keep_car_and_filter(self) -> None:
        first = self._session("car-a", "acme")
        second = self._session("car-b", "acme")
        foreign = self._session("car-a", "other")
        store.add_events([_event(first, 10)])
        store.add_events([_event(second, 11)])
        store.add_events([_event(foreign, 12)])

        by_car = store.list_events(car_id="car-a", client_id="acme")
        self.assertEqual(len(by_car), 1)
        self.assertEqual(by_car[0].session_id, first)
        self.assertEqual(by_car[0].car_id, "car-a")

        by_session = store.list_events(session_id=second, client_id="acme")
        self.assertEqual(len(by_session), 1)
        self.assertEqual(by_session[0].car_id, "car-b")

    def test_car_usage_stays_inside_client(self) -> None:
        self._session("car-a", "acme")
        self._session("car-a", "other")
        rows = clients.car_usage("acme", "car-a")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["client_id"], "acme")
        self.assertEqual(rows[0]["car_id"], "car-a")
        self.assertGreaterEqual(rows[0]["seconds"], 0)


if __name__ == "__main__":
    unittest.main()
