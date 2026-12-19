# Сохранить загруженное видео в data/videos.

from pathlib import Path

from core.config import VIDEOS_DIR


def save_upload(uploaded) -> str | None:
    if not uploaded:
        return None
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    path = VIDEOS_DIR / Path(uploaded.name).name
    path.write_bytes(uploaded.getbuffer())
    return path.name
