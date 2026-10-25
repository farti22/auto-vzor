# Ошибки детектора, чтобы ручки вернули понятный 404.

class ModelNotFound(Exception):
    """Нет такого файла модели."""


class VideoNotFound(Exception):
    """Нет такого видео на диске."""
