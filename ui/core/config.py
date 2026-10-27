# Адреса сервисов и тексты предупреждений для водителя.

import os
from pathlib import Path

DETECTOR_URL = os.environ["DETECTOR_URL"]
ANALYZER_URL = os.environ["ANALYZER_URL"]
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
VIDEOS_DIR = DATA_DIR / "videos"
VIDEO_SUFFIXES = {".mp4", ".avi", ".mkv", ".webm", ".mov"}
EVENT_TEXT = {
    "sudden_appearance": "Резко появился объект на проезжей части",
    "approaching": "Объект приближается",
}
