# POST /streams: session_id в SQLite, старт детектора.

import requests

from contracts.schemas import RegisterStream, Session
from services import detector_client, store


def register(stream: RegisterStream) -> Session:
    if stream.source == "file" and not stream.video:
        raise RuntimeError("Нужно видео")
    if stream.source == "stream" and not stream.rtsp_url:
        raise RuntimeError("Нужен RTSP URL")

    models = detector_client.models()
    model = stream.model or (models[0] if models else "")
    if not model:
        raise RuntimeError("Нет доступных моделей")

    session = store.add_session(stream, model)
    try:
        detector_client.start(session.session_id, stream, model)
    except requests.HTTPError as exc:
        store.delete_session(session.session_id)
        detail = exc.response.text if exc.response is not None else str(exc)
        raise RuntimeError(detail) from exc
    return session
