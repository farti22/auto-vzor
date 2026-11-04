# POST /streams: session_id в SQLite, старт детектора.

import logging
import threading
import time

import requests

from contracts.schemas import RegisterStream, Session
from services import detector_client, store

log = logging.getLogger("streams")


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


def revive_sessions() -> None:
    """После рестарта заново запустить разбор активных сессий на детекторе."""
    threading.Thread(target=_revive, daemon=True).start()


def _revive() -> None:
    while True:
        active = store.list_sessions(active_only=True)
        if not active:
            return
        unreachable = False
        for session in active:
            stream = RegisterStream(
                source=session.source,
                video=session.video,
                rtsp_url=session.rtsp_url,
                car_id=session.car_id,
                model=session.model,
            )
            try:
                detector_client.start(session.session_id, stream, session.model)
            except requests.HTTPError as exc:
                # 4xx (модель/видео пропали)
                log.error("сессия %s не оживилась: %s", session.session_id[:8], exc)
                store.mark_done(session.session_id)
            except requests.RequestException:
                # Детектор ещё не поднялся
                unreachable = True
        if not unreachable:
            return
        time.sleep(5)
