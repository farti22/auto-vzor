# Жизненный цикл файловой сессии: заглушка, отложенный старт, reconcile.
# Запуск: PYTHONPATH=server:. python server/tests/test_streams.py

import os
import unittest
from io import BytesIO
from unittest.mock import Mock, patch

os.environ.setdefault("DETECTOR_URL", "http://detector:8000")
os.environ.setdefault("ANALYZER_URL", "http://analyzer:8000")
os.environ.setdefault("DATA_DIR", "/tmp")

from PIL import Image

from contracts.schemas import RegisterStream, Session
from services import outstream, streams


def _session(source: str = "file") -> Session:
    return Session(
        session_id="s" * 32,
        source=source,
        video="dtp_1.mp4" if source == "file" else "",
        rtsp_url="" if source == "file" else "rtsp://mediamtx:8554/phone",
        model="test",
        created_at=1.0,
    )


class StreamsTest(unittest.TestCase):
    def setUp(self) -> None:
        streams._pending.clear()
        streams._armed.clear()

    def test_standby_publishes_black_frame(self) -> None:
        pushed: list[bytes] = []
        with patch.object(outstream, "push", side_effect=lambda _sid, jpeg: pushed.append(jpeg)):
            outstream.standby("s")
        image = Image.open(BytesIO(pushed[0])).convert("RGB")
        self.assertTrue(all(channel <= 2 for channel in image.getpixel((0, 0))))

    def test_file_starts_after_delay(self) -> None:
        session = _session()
        stream = RegisterStream(source="file", video=session.video, model=session.model)
        sleep = Mock()
        with (
            patch.object(streams.time, "sleep", sleep),
            patch.object(streams.store, "get_session", return_value=session),
            patch.object(streams.detector_client, "start") as start,
        ):
            streams._start_after_delay(session, stream, session.model)
        sleep.assert_called_once_with(streams.FILE_START_DELAY_S)
        start.assert_called_once_with(session.session_id, stream, session.model)

    def test_reconcile_schedules_delayed_file_start(self) -> None:
        session = _session()
        with (
            patch.object(streams.store, "list_sessions", return_value=[session]),
            patch.object(streams.detector_client, "running", return_value=[]),
            patch.object(streams, "_schedule_file_start") as schedule,
            patch.object(streams.detector_client, "start") as start,
            patch.object(streams.time, "sleep", side_effect=KeyboardInterrupt),
        ):
            with self.assertRaises(KeyboardInterrupt):
                streams._reconcile_loop()
        schedule.assert_called_once_with(
            session,
            RegisterStream(
                source="file",
                video=session.video,
                rtsp_url="",
                car_id="",
                model=session.model,
            ),
            session.model,
        )
        start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
