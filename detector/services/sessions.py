# Одна поездка: проверить вход, прогнать пайплайн, запомнить кадр, отдать в анализатор.

from contracts.schemas import DetectionResult, StartSession
from core.errors import ModelNotFound, VideoNotFound
from services import analyzer_client, catalog, pipeline

results: dict[str, DetectionResult] = {}  # последний кадр по сессии


def start(session: StartSession) -> DetectionResult:
    if not catalog.model_path(session.model).is_file():
        raise ModelNotFound
    if session.source == "file" and not catalog.video_path(session.video).is_file():
        raise VideoNotFound

    result = pipeline.detect(session)
    results[session.session_id] = result
    analyzer_client.send(result)
    return result


def last(session_id: str) -> DetectionResult | None:
    return results.get(session_id)
