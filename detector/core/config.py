# Пути к data/models и URL server (env).

import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
VIDEOS_DIR = DATA_DIR / "videos"
MODELS_DIR = Path(os.environ.get("MODELS_DIR", "/models"))
SERVER_URL = os.environ["SERVER_URL"]
DB_PATH = Path(os.environ.get("DB_PATH", str(DATA_DIR / "server.db")))
VIDEO_SUFFIXES = {".mp4", ".avi", ".mkv", ".webm", ".mov"}
MODEL_SUFFIXES = {".pt", ".onnx"}
