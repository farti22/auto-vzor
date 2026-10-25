# Сюда потом встанут модель, трекер и чтение кадров. Пока пустой результат.

import time

from contracts.schemas import DetectionResult, StartSession


def detect(session: StartSession) -> DetectionResult:
    return DetectionResult(
        session_id=session.session_id,
        frame_id=0,
        timestamp=time.time(),
        model=session.model,
        detections=[],
    )
