# POST /sessions: проверки, прогрев YOLO, старт worker.

import time

from contracts.schemas import DetectionResult, StartSession
from core.errors import ModelLoadError, ModelNotFound, VideoNotFound
from services import catalog, state, worker, yolo


def start(session: StartSession) -> DetectionResult:
    if not catalog.model_path(session.model).is_file():
        raise ModelNotFound
    if session.source == "file" and not catalog.video_path(session.video).is_file():
        raise VideoNotFound

    result = DetectionResult(
        session_id=session.session_id,
        frame_id=0,
        timestamp=time.time(),
        model=session.model,
        detections=[],
    )
    state.results[session.session_id] = result
    try:
        yolo.warmup(session.model)
    except Exception as exc:
        raise ModelLoadError(str(exc)) from exc
    worker.start(session)
    return result
