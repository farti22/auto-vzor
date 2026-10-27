# Конфиг детектора. Можно поменять через переменные окружения.

import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
VIDEOS_DIR = DATA_DIR / "videos"
MODELS_DIR = Path(os.environ.get("MODELS_DIR", "/models"))
ANALYZER_URL = os.environ["ANALYZER_URL"]
VIDEO_SUFFIXES = {".mp4", ".avi", ".mkv", ".webm", ".mov"}
MODEL_SUFFIXES = {".pt", ".onnx"}
