# Жизненный цикл файловой сессии: старт и reconcile.
# Запуск: PYTHONPATH=server:. python server/tests/test_streams.py

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("DETECTOR_URL", "http://detector:8000")
os.environ.setdefault("ANALYZER_URL", "http://analyzer:8000")
os.environ.setdefault("DATA_DIR", "/tmp")

from contracts.schemas import RegisterStream, Session
from services import streams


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

    def test_file_publishes_the_path_before_start(self) -> None:
        session = _session()
        stream = RegisterStream(source="file", video=session.video, model=session.model)
        with (
            patch.object(streams.outstream, "standby") as standby,
            patch.object(streams.threading.Thread, "start"),
        ):
            streams._schedule_file_start(session, stream, session.model)
        standby.assert_called_once_with(session.session_id)

    def test_file_starts_immediately(self) -> None:
        session = _session()
        stream = RegisterStream(source="file", video=session.video, model=session.model)
        with (
            patch.object(streams.store, "get_session", return_value=session),
            patch.object(streams.ingest, "start") as ingest_start,
            patch.object(streams.detector_client, "start") as start,
        ):
            streams._start_file(session, stream, session.model)
        ingest_start.assert_called_once_with(session.session_id, session.video)
        start.assert_called_once_with(session.session_id, stream, session.model)

    def test_stream_is_pulled_through_mediamtx(self) -> None:
        session = _session("stream")
        stream = RegisterStream(source="stream", rtsp_url=session.rtsp_url, model=session.model)
        with (
            patch.object(streams.store, "get_session", return_value=session),
            patch.object(streams.ingest, "pull") as pull,
            patch.object(streams.detector_client, "start") as start,
        ):
            streams._launch(session, stream, session.model)
        pull.assert_called_once_with(session.session_id, session.rtsp_url)
        start.assert_called_once_with(session.session_id, stream, session.model)

    def test_reconcile_schedules_file_start(self) -> None:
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
