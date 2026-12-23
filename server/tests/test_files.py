# Список роликов, запись сессии и хвост логов.
# Запуск: PYTHONPATH=server:. python server/tests/test_files.py

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("DETECTOR_URL", "http://detector:8000")
os.environ.setdefault("ANALYZER_URL", "http://analyzer:8000")
os.environ.setdefault("DATA_DIR", "/tmp")

from services import files, logs


class FilesTest(unittest.TestCase):
    def test_save_video_writes_temp_then_final_name(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            with patch.object(files, "VIDEOS_DIR", folder):
                name = files.save_video("clip.mp4", [b"abc", b"def"])
            self.assertEqual(name, "clip.mp4")
            self.assertEqual((folder / "clip.mp4").read_bytes(), b"abcdef")
            self.assertEqual(list(folder.glob(".upload-*")), [])

    def test_save_video_rejects_other_suffix(self) -> None:
        with self.assertRaises(ValueError):
            files.save_video("note.txt", [b"abc"])

    def test_recording_file_takes_the_latest_name(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            day = folder / "2026-01-01"
            day.mkdir()
            (day / "10-00-00-000000_abcd_out.mp4").write_bytes(b"")
            latest = day / "11-00-00-000000_abcd_out.mp4"
            latest.write_bytes(b"")
            with patch.object(files, "RECORDINGS_DIR", folder):
                self.assertEqual(files.recording_file("abcd"), latest)


class LogsTest(unittest.TestCase):
    def test_read_filters_service_and_level(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            (folder / "server.log").write_text(
                "2026-01-01 10:00:00,000 INFO server started\n"
                "2026-01-01 10:00:01,000 ERROR server boom\n",
                encoding="utf-8",
            )
            with (
                patch.object(logs, "LOGS_DIR", folder),
                patch.object(logs.detector_client, "logs", return_value=[]),
            ):
                rows = logs.read("server", "ERROR", 10)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["message"], "boom")
        self.assertEqual(rows[0]["service"], "server")

    def test_read_takes_detector_rows_from_http(self) -> None:
        detector_row = {
            "time": "10:00:02",
            "sort": "2026-01-01 10:00:02",
            "service": "detector",
            "level": "INFO",
            "logger": "detector",
            "message": "ready",
        }
        with patch.object(logs.detector_client, "logs", return_value=[detector_row]) as fetch:
            rows = logs.read("detector", "INFO", 10)
        fetch.assert_called_once_with("INFO", 10)
        self.assertEqual(rows, [detector_row])
