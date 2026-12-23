# Адреса внутренних сервисов, MediaMTX и Postgres.

import os
from pathlib import Path

DETECTOR_URL = os.environ["DETECTOR_URL"]
ANALYZER_URL = os.environ["ANALYZER_URL"]
ENV = os.environ.get("ENV", "dev").strip().lower()
DEV = ENV == "dev"
DEMO_API_KEY = os.environ.get("DEMO_API_KEY", "").strip()
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://auto_vzor:auto_vzor@localhost:5432/auto_vzor",
)
VIDEOS_DIR = DATA_DIR / "videos"
# Записи MediaMTX: data/recordings/ГГГГ-ММ-ДД/ЧЧ-ММ-СС-мкс_{session_id}_out.mp4
RECORDINGS_DIR = DATA_DIR / "recordings"
LOGS_DIR = DATA_DIR / "logs"
VIDEO_SUFFIXES = {".mp4", ".avi", ".mkv", ".webm", ".mov"}
MEDIAMTX_RTSP = os.environ.get("MEDIAMTX_RTSP", "")
MEDIAMTX_API = os.environ.get("MEDIAMTX_API", "")
MEDIAMTX_RTSP_PUBLIC = os.environ.get("MEDIAMTX_RTSP_PUBLIC", "rtsp://localhost:8554")
MEDIAMTX_WEBRTC_PUBLIC = os.environ.get("MEDIAMTX_WEBRTC_PUBLIC", "http://localhost:8889")
