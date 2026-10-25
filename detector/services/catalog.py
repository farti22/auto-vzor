# Список моделей и видео с диска.

from pathlib import Path

from core.config import DATA_DIR, MODEL_SUFFIXES, MODELS_DIR, VIDEO_SUFFIXES


def list_files(directory: Path, suffixes: set[str]) -> list[str]:
    if not directory.is_dir():
        return []
    return sorted(p.name for p in directory.iterdir() if p.suffix.lower() in suffixes)


def list_models() -> list[str]:
    return list_files(MODELS_DIR, MODEL_SUFFIXES)


def list_videos() -> list[str]:
    return list_files(DATA_DIR, VIDEO_SUFFIXES)


def model_path(name: str) -> Path:
    # Только имя файла, чтобы путь не ушёл из папки models.
    return MODELS_DIR / Path(name).name


def video_path(name: str) -> Path:
    return DATA_DIR / Path(name).name
