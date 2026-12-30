# Ошибки детектора, чтобы ручки вернули понятный 404.


class ModelNotFound(Exception):
    """Нет такого файла модели."""


class StreamMissing(Exception):
    """Нет RTSP-адреса источника."""


class ModelLoadError(Exception):
    """Файл .pt есть, но ultralytics его не открыл (возможно другая версия библиотеки)."""
