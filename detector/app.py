import time

from fastapi import FastAPI, Form, UploadFile

from contracts.schemas import DetectionResult

app = FastAPI(title="detector")

MODELS: list[str] = []


@app.get("/health")
def health() -> dict:
    """Проверить, что сервис запущен."""
    return {"status": "ok"}


@app.get("/models")
def models() -> list[str]:
    """Какие модели можно выбрать для распознавания."""
    return MODELS


@app.post("/detect")
async def detect(
    frame: UploadFile,
    session_id: str = Form(),
    frame_id: int = Form(),
    model: str = Form(),
) -> DetectionResult:
    """Найти на кадре пешеходов и машины."""
    await frame.read()
    return DetectionResult(
        session_id=session_id,
        frame_id=frame_id,
        timestamp=time.time(),
        model=model,
        detections=[],
    )
