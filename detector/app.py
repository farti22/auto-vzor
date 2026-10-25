import os
import time
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException

from contracts.schemas import DetectionResult, StartSession

app = FastAPI(title="detector")

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
ANALYZER_URL = os.environ["ANALYZER_URL"]
VIDEO_SUFFIXES = {".mp4", ".avi", ".mkv", ".webm", ".mov"}

MODELS: list[str] = []
results: dict[str, DetectionResult] = {}


@app.get("/health")
def health() -> dict:
    """Проверить, что сервис запущен."""
    return {"status": "ok"}


@app.get("/models")
def models() -> list[str]:
    """Какие модели можно выбрать для распознавания."""
    return MODELS


@app.get("/videos")
def videos() -> list[str]:
    """Какие ролики лежат в папке data на диске."""
    if not DATA_DIR.is_dir():
        return []
    return sorted(p.name for p in DATA_DIR.iterdir() if p.suffix.lower() in VIDEO_SUFFIXES)


@app.post("/sessions")
def start(session: StartSession) -> DetectionResult:
    """Разобрать ролик с диска или поток и отдать найденные объекты в анализатор."""
    if session.source == "file":
        path = DATA_DIR / Path(session.video).name
        if not path.is_file():
            raise HTTPException(404, "Видео не найдено")

    result = DetectionResult(
        session_id=session.session_id,
        frame_id=0,
        timestamp=time.time(),
        model=session.model,
        detections=[],
    )
    results[session.session_id] = result
    requests.post(f"{ANALYZER_URL}/frames", json=result.model_dump(), timeout=5)
    return result


@app.get("/sessions/{session_id}")
def last_result(session_id: str) -> DetectionResult:
    """Показать последний разобранный кадр сессии."""
    if session_id not in results:
        raise HTTPException(404, "Сессия не найдена")
    return results[session_id]
