# Ошибки детектора, чтобы ручки вернули понятный 404.


class ModelNotFound(Exception):
    """Нет такого файла модели."""


class VideoNotFound(Exception):
    """Нет такого видео на диске."""


class ModelLoadError(Exception):
    """Файл .pt есть, но ultralytics его не открыл (возможно другая версия библиотеки)."""
