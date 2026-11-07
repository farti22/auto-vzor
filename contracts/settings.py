# Реестр настроек всех сервисов: метаданные для формы (ключ, название,
# описание, тип, диапазон, дефолт), валидация значений и чтение из SQLite.
# Метаданные живут тут, в коде; в БД хранятся только значения.
# Без зависимостей вне stdlib: UI импортирует его через JSON от server.

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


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


PARAMS: list[Param] = [
    # Детектор.
    Param(
        "detector.yolo_conf", "Порог уверенности YOLO",
        "Детекции с уверенностью ниже порога отбрасываются",
        float, 0.25, 0.05, 0.95,
    ),
    Param(
        "detector.yolo_imgsz", "Размер входа YOLO",
        "Кадр ресайзится в квадрат imgsz перед нейросетью; меньше — быстрее, хуже мелкие объекты",
        int, 640, 320, 1280,
    ),

    # TTC.
    Param(
        "analyzer.ttc.min_samples", "Мин. кадров для TTC",
        "Сколько точек истории размера рамки нужно, чтобы считать время до столкновения",
        int, 5, 2, 50,
    ),
    Param(
        "analyzer.ttc.min_span", "Мин. интервал истории, с",
        "История должна покрывать хотя бы этот интервал времени",
        float, 0.3, 0.05, 5.0,
    ),
    Param(
        "analyzer.ttc.max_ttc", "Макс. TTC, с",
        "Больше этого времени до столкновения считается «далеко/стоит» и не оценивается",
        float, 8.0, 1.0, 30.0,
    ),
    Param(
        "analyzer.ttc.grow_min", "Мин. рост размера",
        "Размер рамки должен вырасти минимум во столько раз, иначе объект точно не сближается",
        float, 1.02, 1.0, 2.0,
    ),

    # Лестница уровней.
    Param(
        "analyzer.levels.attention.tau", "Порог «внимание», с",
        "TTC ниже порога — событие «в зоне внимания»",
        float, 4.0, 0.5, 15.0,
    ),
    Param(
        "analyzer.levels.approaching.tau", "Порог «приближение», с",
        "TTC ниже порога — событие «приближается»",
        float, 2.5, 0.5, 15.0,
    ),
    Param(
        "analyzer.levels.collision_risk.tau", "Порог «риск столкновения», с",
        "TTC ниже порога — событие «риск столкновения»",
        float, 1.2, 0.3, 15.0,
    ),
    Param(
        "analyzer.persist_k", "Стойкость смены уровня, кадров",
        "Сколько кадров подряд условие должно держаться, чтобы уровень изменился",
        int, 3, 1, 10,
    ),
    Param(
        "analyzer.hysteresis", "Гистерезис снижения уровня",
        "Во сколько раз TTC должен превысить текущий порог, чтобы уровень снизился",
        float, 1.2, 1.0, 3.0,
    ),

    # Общее состояние треков и сессий.
    Param(
        "analyzer.history_len", "Длина истории рамки",
        "Сколько последних точек (время, размер) помнит каждый трек",
        int, 12, 4, 60,
    ),
    Param(
        "analyzer.session_idle_s", "Таймаут сессии, с",
        "Сессия без кадров дольше таймаута выкидывается из памяти",
        int, 600, 60, 86400,
    ),
    Param(
        "analyzer.track_miss_max", "Забыть трек после пропусков, кадров",
        "Трек, пропавший из детекций больше чем на столько кадров, удаляется",
        int, 15, 3, 100,
    ),
    Param(
        "analyzer.close_y", "Горизонт близости, доля кадра",
        "Низ рамки ниже этой доли высоты кадра — объект уже близко, а не у горизонта",
        float, 0.62, 0.3, 0.95,
    ),

    # Ситуации: внезапное появление, съезд, резкое торможение.
    Param(
        "analyzer.sudden_hold", "Стойкость появления, кадров",
        "Сколько кадров подряд объект должен быть в близком коридоре для «внезапного появления»",
        int, 2, 1, 10,
    ),
    Param(
        "analyzer.lateral_creep", "Боковой сдвиг, доля ширины",
        "Порог различения съезда и вклинивания: меньше — едва пересёк границу, больше — перестроился поперёк",
        float, 0.15, 0.05, 0.5,
    ),
    Param(
        "analyzer.drift_outside_min", "Мин. кадров вне коридора",
        "Сколько кадров подряд объект должен быть вне коридора, чтобы вооружить детекцию съезда",
        int, 3, 1, 10,
    ),
    Param(
        "analyzer.drift_grow", "Рост размера при съезде",
        "Размер рамки должен вырасти минимум во столько раз относительно размера вне коридора",
        float, 1.05, 1.0, 2.0,
    ),
    Param(
        "analyzer.drift_hold", "Стойкость съезда, кадров",
        "Сколько кадров внутри коридора подряд проверяется условие съезда",
        int, 2, 1, 10,
    ),
    Param(
        "analyzer.drift_give_up", "Отмена съезда, кадров",
        "Если условие съезда не выполнилось за столько кадров, тревога отменяется",
        int, 4, 1, 20,
    ),
    Param(
        "analyzer.hard_brake_min", "Мин. история резкого торможения",
        "Сколько точек истории размера нужно для детекции резкого торможения",
        int, 8, 4, 60,
    ),
    Param(
        "analyzer.hard_brake_flat", "Порог «стоял» (рост размера)",
        "Первая половина истории не должна расти больше чем во столько раз",
        float, 1.03, 1.0, 1.5,
    ),
    Param(
        "analyzer.hard_brake_grow", "Порог «рванул» (рост размера)",
        "Медиана второй половины истории должна превысить первую минимум во столько раз",
        float, 1.12, 1.01, 3.0,
    ),
    Param(
        "analyzer.hard_brake_tau", "TTC резкого торможения, с",
        "Резкое торможение детектируется только при TTC ниже порога",
        float, 4.0, 0.5, 15.0,
    ),
]

PARAM_BY_KEY = {param.key: param for param in PARAMS}
DEFAULTS = {param.key: param.default for param in PARAMS}
TYPE_NAMES = {int: "int", float: "float", str: "str"}


def parse(param: Param, raw: Any) -> Any:
    """Привести сырое значение (из JSON-запроса или TEXT БД) к типу параметра."""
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
    return {key: check_range(PARAM_BY_KEY[key], parse(PARAM_BY_KEY[key], raw)) for key, raw in payload.items()}


def read_values(db_path: Path) -> dict[str, Any]:
    """Текущие значения из БД, слитые с дефолтами. Нет БД или таблицы — дефолты."""
    values = dict(DEFAULTS)
    path = Path(db_path)
    if not path.exists():
        return values
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
    except sqlite3.Error:
        return values
    for key, raw in rows:
        param = PARAM_BY_KEY.get(key)
        if param is None:
            continue
        try:
            values[key] = check_range(param, parse(param, raw))
        except ValueError:
            continue  # битое значение в БД: молча откатываемся на дефолт
    return values


class SettingsView:
    """TTL-кеш поверх read_values для сервисов-читателей (analyzer, detector).

    get() дёшев после первого чтения: перечитывает БД не чаще раза в ttl секунд.
    """

    def __init__(self, db_path: Path, ttl: float = 1.0) -> None:
        self._db_path = Path(db_path)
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
                self._values = read_values(self._db_path)
                self._loaded_at = now
            return self._values.get(key, param.default)

    def reset(self) -> None:
        with self._lock:
            self._values = None
