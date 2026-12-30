# Путь к models и URL server (env).

import os
from pathlib import Path

MODELS_DIR = Path(os.environ.get("MODELS_DIR", "/models"))
LOG_PATH = Path(os.environ.get("LOG_PATH", "/logs/detector.log"))
SERVER_URL = os.environ["SERVER_URL"]
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://auto_vzor:auto_vzor@localhost:5432/auto_vzor",
)
MODEL_SUFFIXES = {".pt", ".onnx"}
