# Пути к data/models и URL server (env).

import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
VIDEOS_DIR = DATA_DIR / "videos"
MODELS_DIR = Path(os.environ.get("MODELS_DIR", "/models"))
SERVER_URL = os.environ["SERVER_URL"]
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://auto_vzor:auto_vzor@localhost:5432/auto_vzor",
)
VIDEO_SUFFIXES = {".mp4", ".avi", ".mkv", ".webm", ".mov"}
MODEL_SUFFIXES = {".pt", ".onnx"}
