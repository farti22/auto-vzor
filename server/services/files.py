# Сохранение исходного ролика и проверка записи сессии.

import os
import tempfile
from collections.abc import Iterable
from pathlib import Path

from core.config import RECORDINGS_DIR, VIDEO_SUFFIXES, VIDEOS_DIR


def save_video(name: str, chunks: Iterable[bytes]) -> str:
    """Пишет ролик во временный файл рядом и затем кладёт его в data/videos."""
    safe = Path(name).name
    if not safe or Path(safe).suffix.lower() not in VIDEO_SUFFIXES:
        raise ValueError("нужен видеофайл")
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    fd, raw = tempfile.mkstemp(prefix=".upload-", suffix=".part", dir=VIDEOS_DIR)
    tmp = Path(raw)
    try:
        with os.fdopen(fd, "wb") as handle:
            for chunk in chunks:
                handle.write(chunk)
        tmp.replace(VIDEOS_DIR / safe)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return safe


def video_file(name: str) -> Path | None:
    path = VIDEOS_DIR / Path(name).name
    return path if path.is_file() else None


def recording_file(session_id: str) -> Path | None:
    """Последний файл сессии. В имени время начала, поэтому последний по имени и есть последний по времени."""
    name = Path(session_id).name
    found = sorted(RECORDINGS_DIR.glob(f"*/*_{name}_out.mp4"))
    return found[-1] if found else None
