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


def reconcile_sessions() -> None:
    """Периодически сверяем активные сессии с воркерами детектора.

    Лечит осиротевшие воркеры после рестарта detector или server:
    недостающие запускаем, лишние останавливаем.
    """
    threading.Thread(target=_reconcile_loop, daemon=True).start()


def _reconcile_loop() -> None:
    while True:
        try:
            active = {s.session_id: s for s in store.list_sessions(active_only=True)}
            running = set(detector_client.running())
            for session_id, session in active.items():
                if session_id in running:
                    continue
                log.info("оживляем сессию %s", session_id[:8])
                stream = RegisterStream(
                    source=session.source,
                    video=session.video,
                    rtsp_url=session.rtsp_url,
                    car_id=session.car_id,
                    model=session.model,
                )
                try:
                    detector_client.start(session_id, stream, session.model)
                except requests.HTTPError as exc:
                    # 4xx (модель/видео пропали) само не починится
                    log.error("сессия %s не оживилась: %s", session_id[:8], exc)
                    store.mark_done(session_id)
            for session_id in running - set(active):
                log.info("останавливаем лишний воркер %s", session_id[:8])
                detector_client.stop(session_id)
        except requests.RequestException:
            # Детектор ещё не поднялся
            log.warning("детектор недоступен, сверка отложена")
        time.sleep(10)
