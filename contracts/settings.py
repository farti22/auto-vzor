# Реестр настроек всех сервисов: метаданные для формы (ключ, название,
# описание, тип, диапазон, дефолт), валидация значений и чтение из Postgres.
# Метаданные живут тут, в коде; в БД хранятся только значения.
# UI получает реестр через JSON от server, сам к БД не ходит.

import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import psycopg


@dataclass(frozen=True)
class Param:
    """Один настраиваемый параметр."""

    key: str
    ru_name: str
    description: str
    type: type
    default: Any
    min: Any | None = None
    max: Any | None = None
    group: str = ""


PARAMS: list[Param] = [
    # Детектор.
    Param(
        "detector.yolo_conf",
        "Порог уверенности YOLO",
        "Детекции с уверенностью ниже порога отбрасываются",
        float,
        0.25,
        0.05,
        0.95,
        group="Детектор",
    ),
    Param(
        "detector.yolo_imgsz",
        "Размер входа YOLO",
        "Кадр ресайзится в квадрат imgsz перед нейросетью; меньше значит быстрее, хуже мелкие объекты",
        int,
        640,
        320,
        1280,
        group="Детектор",
    ),
    # Калибровка своей полосы.
    Param(
        "lane.road_fraction",
        "Доля зелёного в полосе",
        "Строка между линиями считается дорогой, если зелёного в ней не меньше этой доли",
        float,
        0.25,
        0.05,
        0.9,
        group="Полоса",
    ),
    Param(
        "lane.bridge",
        "Короткий пропуск",
        "Пропуск линии или зелёного короче этой доли высоты ещё не разрыв",
        float,
        0.05,
        0.0,
        0.3,
        group="Полоса",
    ),
    Param(
        "lane.max_width",
        "Макс. ширина полосы",
        "Зелёное шире этой доли кадра уже пол, а не граница полосы",
        float,
        0.55,
        0.2,
        0.9,
        group="Полоса",
    ),
    Param(
        "lane.far_width",
        "Ширина клина у горизонта",
        "На широком полу клин к дальнему краю сужается до этой доли кадра",
        float,
        0.16,
        0.05,
        0.5,
        group="Полоса",
    ),
    Param(
        "lane.floor_far",
        "Дальний край клина",
        "На широком полу область обрывается на этой доле высоты кадра",
        float,
        0.45,
        0.15,
        0.8,
        group="Полоса",
    ),
    Param(
        "lane.seed",
        "Допуск к узкой дороге",
        "Насколько узкая дорога без разметки может стоять в стороне от середины кадра",
        float,
        0.12,
        0.0,
        0.4,
        group="Полоса",
    ),
    Param(
        "lane.jump",
        "Порог скачка",
        "Сдвиг середины или ширины больше этой доли кадра пропускается, пока то же место не повторится",
        float,
        0.06,
        0.02,
        0.5,
        group="Полоса",
    ),
    # Уведомления по времени до столкновения.
    Param(
        "analyzer.levels.attention.tau",
        "Порог «внимание», с",
        "TTC ниже порога: событие «в зоне внимания»",
        float,
        4.0,
        0.5,
        15.0,
        group="Уведомления",
    ),
    Param(
        "analyzer.levels.approaching.tau",
        "Порог «приближение», с",
        "TTC ниже порога: событие «приближается»",
        float,
        2.5,
        0.5,
        15.0,
        group="Уведомления",
    ),
    Param(
        "analyzer.levels.collision_risk.tau",
        "Порог «риск столкновения», с",
        "TTC ниже порога: событие «риск столкновения»",
        float,
        1.2,
        0.3,
        15.0,
        group="Уведомления",
    ),
    Param(
        "analyzer.persist_k",
        "Стойкость смены уровня, кадров",
        "Сколько кадров подряд условие должно держаться, чтобы уровень изменился",
        int,
        3,
        1,
        10,
        group="Уведомления",
    ),
    # Когда вообще считать время до столкновения.
    Param(
        "analyzer.ttc.min_samples",
        "Мин. кадров для TTC",
        "Сколько точек истории размера рамки нужно, чтобы считать время до столкновения",
        int,
        5,
        2,
        50,
        group="Время до столкновения",
    ),
    Param(
        "analyzer.ttc.max_ttc",
        "Макс. TTC, с",
        "Больше этого времени до столкновения считается «далеко/стоит» и не оценивается",
        float,
        8.0,
        1.0,
        30.0,
        group="Время до столкновения",
    ),
    Param(
        "analyzer.ttc.grow_min",
        "Мин. рост размера",
        "Размер рамки должен вырасти минимум во столько раз, иначе объект точно не сближается",
        float,
        1.02,
        1.0,
        2.0,
        group="Время до столкновения",
    ),
    # Ситуации, которые смотрят на кадре.
    Param(
        "analyzer.close_y",
        "Горизонт близости, доля кадра",
        "Низ рамки ниже этой доли высоты кадра: объект уже близко, а не у горизонта",
        float,
        0.62,
        0.3,
        0.95,
        group="Ситуации",
    ),
    Param(
        "analyzer.lateral_creep",
        "Боковой сдвиг, доля ширины",
        "Порог различения съезда и вклинивания: меньше значит едва пересёк границу, больше значит перестроился поперёк",
        float,
        0.15,
        0.05,
        0.5,
        group="Ситуации",
    ),
    Param(
        "analyzer.drift_grow",
        "Рост размера при съезде",
        "Размер рамки должен вырасти минимум во столько раз относительно размера вне коридора",
        float,
        1.05,
        1.0,
        2.0,
        group="Ситуации",
    ),
    Param(
        "analyzer.hard_brake_grow",
        "Порог «рванул» (рост размера)",
        "Медиана второй половины истории должна превысить первую минимум во столько раз",
        float,
        1.12,
        1.01,
        3.0,
        group="Ситуации",
    ),
    Param(
        "analyzer.hard_brake_tau",
        "TTC резкого торможения, с",
        "Резкое торможение детектируется только при TTC ниже порога",
        float,
        4.0,
        0.5,
        15.0,
        group="Ситуации",
    ),
    # Дебаг-отрисовка на выходном кадре (server/render).
    Param(
        "debug.boxes",
        "Боксы объектов",
        "Рамки и подписи детекций на выходном кадре",
        bool,
        True,
        group="Дебаг",
    ),
    Param(
        "debug.lane",
        "Область своей полосы",
        "Жёлтый контур текущей полосы, точки низа рамок и подсказка, пока полоса не найдена",
        bool,
        False,
        group="Дебаг",
    ),
    Param(
        "debug.twinlite",
        "Сырой результат TwinLiteNet+",
        "Наложение необработанной маски TwinLiteNet+: проезжая часть и разметка",
        bool,
        False,
        group="Дебаг",
    ),
    Param(
        "debug.risk",
        "Векторы риска",
        "Линия от точки до границы: зелёная, если едет вдоль, красная, если сближается",
        bool,
        False,
        group="Дебаг",
    ),
    Param(
        "debug.perf",
        "FPS и этапы",
        "На кадре: FPS, лаг от источника (мс), треки, YOLO, сеть, анализатор, отрисовка",
        bool,
        False,
        group="Дебаг",
    ),
]

PARAM_BY_KEY = {param.key: param for param in PARAMS}
DEFAULTS = {param.key: param.default for param in PARAMS}
TYPE_NAMES = {int: "int", float: "float", str: "str", bool: "bool"}


def parse(param: Param, raw: Any) -> Any:
    """Привести сырое значение (из JSON-запроса или TEXT БД) к типу параметра."""
    if param.type is bool:
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, int) and raw in (0, 1):
            return bool(raw)
        if isinstance(raw, str):
            text = raw.strip().lower()
            if text in ("1", "true"):
                return True
            if text in ("0", "false"):
                return False
        raise ValueError(f"{param.key}: ожидался bool, получено {raw!r}")
    if isinstance(raw, bool):
        raise ValueError(f"{param.key}: неожиданный тип bool")
    if param.type is float and isinstance(raw, int):
        return float(raw)
    if isinstance(raw, param.type):
        return raw
    if isinstance(raw, str):
        try:
            return param.type(raw)
        except ValueError:
            pass
    raise ValueError(f"{param.key}: ожидался {TYPE_NAMES[param.type]}, получено {raw!r}")


def check_range(param: Param, value: Any) -> Any:
    if param.min is not None and value < param.min:
        raise ValueError(f"{param.key}: меньше минимума {param.min}")
    if param.max is not None and value > param.max:
        raise ValueError(f"{param.key}: больше максимума {param.max}")
    return value


def validate_update(payload: dict[str, Any]) -> dict[str, Any]:
    """Проверить тело PUT /settings: только известные ключи, типы и диапазоны."""
    unknown = sorted(set(payload) - set(PARAM_BY_KEY))
    if unknown:
        raise ValueError(f"неизвестные ключи: {', '.join(unknown)}")
    return {
        key: check_range(PARAM_BY_KEY[key], parse(PARAM_BY_KEY[key], raw))
        for key, raw in payload.items()
    }


def merge(rows: Iterable[tuple[Any, Any]]) -> dict[str, Any]:
    """Дефолты и сохранённые пары. Чужой ключ и битое значение пропускаются."""
    values = dict(DEFAULTS)
    for key, raw in rows:
        param = PARAM_BY_KEY.get(key)
        if param is None:
            continue
        try:
            values[key] = check_range(param, parse(param, raw))
        except ValueError:
            continue
    return values


def read_values(database_url: str) -> dict[str, Any]:
    """Текущие значения из Postgres, слитые с дефолтами. Нет БД или таблицы: дефолты."""
    try:
        with psycopg.connect(database_url) as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
    except psycopg.Error:
        return dict(DEFAULTS)
    return merge(rows)


class SettingsView:
    """TTL-кеш поверх read_values для сервисов-читателей (analyzer, detector).

    get() дёшев после первого чтения: перечитывает БД не чаще раза в ttl секунд.
    """

    def __init__(self, database_url: str, ttl: float = 1.0) -> None:
        self._database_url = database_url
        self._ttl = ttl
        self._values: dict[str, Any] | None = None
        self._loaded_at = 0.0
        self._lock = threading.Lock()

    def get(self, key: str) -> Any:
        param = PARAM_BY_KEY.get(key)
        if param is None:
            raise KeyError(key)
        with self._lock:
            now = time.monotonic()
            if self._values is None or now - self._loaded_at > self._ttl:
                self._values = read_values(self._database_url)
                self._loaded_at = now
            return self._values.get(key, param.default)

    def reset(self) -> None:
        with self._lock:
            self._values = None
