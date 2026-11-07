# Адреса внутренних сервисов, MediaMTX и файл истории.

import os
from pathlib import Path

DETECTOR_URL = os.environ["DETECTOR_URL"]
ANALYZER_URL = os.environ["ANALYZER_URL"]
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
DB_PATH = Path(os.environ.get("DB_PATH", str(DATA_DIR / "server.db")))
VIDEOS_DIR = DATA_DIR / "videos"
# Записи выходных потоков MediaMTX (record: yes), одна папка на сессию.
RECORDINGS_DIR = DATA_DIR / "recordings"
MEDIAMTX_RTSP = os.environ.get("MEDIAMTX_RTSP", "")
MEDIAMTX_RTSP_PUBLIC = os.environ.get("MEDIAMTX_RTSP_PUBLIC", "rtsp://localhost:8554")
MEDIAMTX_HLS_PUBLIC = os.environ.get("MEDIAMTX_HLS_PUBLIC", "http://localhost:8888")
MEDIAMTX_WEBRTC_PUBLIC = os.environ.get("MEDIAMTX_WEBRTC_PUBLIC", "http://localhost:8889")
DEBUG = os.environ.get("DEBUG", "").lower() in ("1", "true", "yes")
