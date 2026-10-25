# Пока сохраняет загруженное видео в папку data.

from pathlib import Path

from core.config import DATA_DIR


def save_upload(uploaded) -> str | None:
    if not uploaded:
        return None
    path = DATA_DIR / Path(uploaded.name).name
    path.write_bytes(uploaded.getbuffer())
    return path.name
