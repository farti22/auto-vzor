# POST /streams: session_id, старт детектора.

import logging
import threading
import time

import requests

from contracts.schemas import RegisterStream, Session
from services import detector_client, files, frames, ingest, outstream, store

log = logging.getLogger("streams")

# Секунд без кадра, после которых поток считаем оборванным.
STALE_S = 15
# Сессия здесь, пока детектор ещё не запущен.
_pending: set[str] = set()
# session_id -> время ответа детектора. Кадра может ещё не быть.
_armed: dict[str, float] = {}


def register(stream: RegisterStream, client_id: str = "", choose_model: bool = False) -> Session:
    if stream.source == "file" and not stream.video:
        raise RuntimeError("Нужно видео")
    if stream.source == "file" and files.video_file(stream.video) is None:
        raise RuntimeError("Видео не найдено")
    if stream.source == "stream" and not stream.rtsp_url:
        raise RuntimeError("Нужен RTSP URL")

    _close_broken_duplicate(stream)

    models = detector_client.models()
    # Модель задаёт только страница «Демо». Запрос с API-ключом её не выбирает.
    if choose_model and stream.model:
        model = stream.model
    else:
        model = models[0] if models else ""
    if not model:
        raise RuntimeError("Нет доступных моделей")

    session = store.add_session(stream, model, client_id=client_id)
    try:
        if stream.source == "file":
            _schedule_file_start(session, stream, model)
        else:
            _pending.add(session.session_id)
            try:
                if not _launch(session, stream, model):
                    raise RuntimeError("Сессия остановлена")
            finally:
                _pending.discard(session.session_id)
    except requests.HTTPError as exc:
        _pending.discard(session.session_id)
        store.delete_session(session.session_id)
        detail = exc.response.text if exc.response is not None else str(exc)
        raise RuntimeError(detail) from exc
    return session


def stop_session(session_id: str, *, delete: bool = False) -> bool:
    """Закрыть сессию и освободить ресурсы. Вернуть False, если её нет."""
    _pending.discard(session_id)
    _armed.pop(session_id, None)
    if delete:
        existed = store.delete_session(session_id)
    else:
        existed = store.get_session(session_id) is not None
        if existed:
            store.mark_done(session_id)
    if not existed:
        return False
    _stop_worker(session_id)
    return True


def _stop_worker(session_id: str) -> None:
    ingest.stop(session_id)
    try:
        detector_client.stop(session_id)
    except requests.RequestException:
        log.warning("детектор не остановил воркер %s", session_id[:8])
    outstream.stop(session_id)


def _alive(session: Session) -> bool:
    """Свежий кадр или старт, который ещё не прислал кадр."""
    if session.session_id in _pending:
        return True
    last = frames.last_result(session.session_id)
    if last is not None:
        return time.time() - last.timestamp < STALE_S
    armed_at = _armed.get(session.session_id)
    return armed_at is not None and time.time() - armed_at < STALE_S


def _launch(session: Session, stream: RegisterStream, model: str) -> bool:
    """Запустить детектор. False: сессию уже остановили."""
    try:
        if stream.source == "file":
            ingest.start(session.session_id, stream.video)
        else:
            ingest.pull(session.session_id, stream.rtsp_url)
        detector_client.start(session.session_id, stream, model)
    except Exception:
        ingest.stop(session.session_id)
        raise
    current = store.get_session(session.session_id)
    if current is not None and not current.finished_at:
        _armed[session.session_id] = time.time()
        return True
    _stop_worker(session.session_id)
    return False


def _schedule_file_start(session: Session, stream: RegisterStream, model: str) -> None:
    _pending.add(session.session_id)
    # Путь публикуем сразу. Иначе плеер MediaMTX не находит поток и ждёт 2 секунды.
    outstream.standby(session.session_id)
    threading.Thread(
        target=_start_file,
        args=(session, stream, model),
        daemon=True,
    ).start()


def _start_file(session: Session, stream: RegisterStream, model: str) -> None:
    try:
        current = store.get_session(session.session_id)
        if current is None or current.finished_at:
            return
        try:
            if not _launch(session, stream, model):
                log.info("сессия %s остановлена до первого кадра", session.session_id[:8])
        except requests.HTTPError as exc:
            log.error("файл %s не стартовал: %s", session.session_id[:8], exc)
            stop_session(session.session_id)
    finally:
        _pending.discard(session.session_id)


def _close_broken_duplicate(stream: RegisterStream) -> None:
    """Один источник на одну сессию. Живой дубликат отклоняем, оборванный закрываем."""
    for session in store.list_sessions(active_only=True):
        same_source = (bool(stream.video) and session.video == stream.video) or (
            bool(stream.rtsp_url) and session.rtsp_url == stream.rtsp_url
        )
        if not same_source:
            continue
        if _alive(session):
            raise RuntimeError(f"Источник уже зарегистрирован (сессия {session.session_id[:8]})")
        log.info(
            "сессия %s оборвана: закрываем перед повторной регистрацией", session.session_id[:8]
        )
        stop_session(session.session_id)


def reconcile_sessions() -> None:
    """Фоном сверяем активные сессии с воркерами детектора.

    После рестарта поднимаем недостающие и гасим лишние.
    """
    threading.Thread(target=_reconcile_loop, daemon=True).start()


def _reconcile_loop() -> None:
    while True:
        try:
            active = {s.session_id: s for s in store.list_sessions(active_only=True)}
            running = set(detector_client.running())
            for session_id, session in active.items():
                if session_id in running or session_id in _pending:
                    continue
                stream = RegisterStream(
                    source=session.source,
                    video=session.video,
                    rtsp_url=session.rtsp_url,
                    car_id=session.car_id,
                    model=session.model,
                )
                if session.source == "file":
                    log.info("перезапускаем файл %s", session_id[:8])
                    _schedule_file_start(session, stream, session.model)
                    continue
                log.info("оживляем сессию %s", session_id[:8])
                try:
                    ingest.pull(session_id, session.rtsp_url)
                    detector_client.start(session_id, stream, session.model)
                except requests.HTTPError as exc:
                    # 4xx (модель/видео пропали) само не починится
                    log.error("сессия %s не оживилась: %s", session_id[:8], exc)
                    stop_session(session_id)
            for session_id in running - set(active):
                log.info("останавливаем лишний воркер %s", session_id[:8])
                detector_client.stop(session_id)
        except requests.RequestException:
            # Детектор ещё не поднялся
            log.warning("детектор недоступен, сверка отложена")
        time.sleep(10)
