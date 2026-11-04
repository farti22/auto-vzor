# UI ходит только в server. Сессию берёт из URL или из env.

import os
from pathlib import Path

SERVER_URL = os.environ["SERVER_URL"]
SESSION_ID = os.environ.get("SESSION_ID", "")
MEDIAMTX_HLS_URL = os.environ.get("MEDIAMTX_HLS_URL", "http://localhost:8888")
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
VIDEOS_DIR = DATA_DIR / "videos"
VIDEO_SUFFIXES = {".mp4", ".avi", ".mkv", ".webm", ".mov"}
EVENT_TEXT = {
    "sudden_appearance": "Резко появился объект на проезжей части",
    "attention": "Объект в зоне внимания",
    "approaching": "Объект приближается",
    "collision_risk": "Риск столкновения!",
}
