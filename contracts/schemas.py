# Общие модели: detector, analyzer, server, UI.

from typing import Literal

from pydantic import BaseModel, Field

from contracts.corridor import Lane

ObjectClass = Literal["person", "vehicle", "obstacle"]
# sudden_appearance, hard_brake, drift остаются: так архив читает уже записанные события.
EventType = Literal[
    "sudden_appearance",
    "hard_brake",
    "drift",
    "attention",
    "approaching",
    "collision_risk",
    "encroaching",
]
Source = Literal["file", "stream"]

CLASS_LABEL = {
    "person": "Человек",
    "vehicle": "Машина",
    "obstacle": "Препятствие",
}


class BBox(BaseModel):
    """Рамка объекта на кадре."""

    x1: float
    y1: float
    x2: float
    y2: float


class Detection(BaseModel):
    """Один найденный объект."""

    track_id: int
    cls: ObjectClass
    conf: float
    bbox: BBox


class DetectionResult(BaseModel):
    """Результат разбора одного кадра. session_id не меняется."""

    session_id: str
    frame_id: int
    timestamp: float
    model: str
    frame_w: float = 0
    frame_h: float = 0
    detections: list[Detection]
    corridor_ready: bool = False
    # Края своей полосы. Пусто, пока TwinLite ещё не увидел линии.
    lane: Lane | None = None
    # Сумма этапов YOLO на этом кадре, мс. 0, если не замеряли.
    yolo_ms: float = 0.0
    # Время чтения кадра из файла или RTSP. 0, если неизвестно.
    captured_at: float = 0.0
    # True: только обновить выходное видео (боксы с прошлого просчёта), analyzer не звать.
    skip_analyze: bool = False


class StartSession(BaseModel):
    """Детектор начинает разбор уже известной сессии."""

    session_id: str
    source: Source = "file"
    video: str = ""
    rtsp_url: str = ""
    car_id: str = ""
    model: str


class OpenStream(BaseModel):
    """Клиент открывает RTSP-поток. session_id выдаёт server."""

    rtsp_url: str
    car_id: str = ""


class RegisterStream(BaseModel):
    """Регистрация входа: файл или RTSP. session_id выдаёт server."""

    source: Source = "file"
    video: str = ""
    rtsp_url: str = ""
    car_id: str = ""
    model: str = ""


class Client(BaseModel):
    """Внешний клиент API."""

    client_id: str
    name: str
    created_at: float


class ApiKeyInfo(BaseModel):
    """Метаданные ключа. Сам секрет здесь не возвращается."""

    key_id: str
    client_id: str
    name: str = ""
    key_prefix: str
    created_at: float


class CreateClient(BaseModel):
    name: str


class CreateApiKey(BaseModel):
    name: str = ""


class CreatedApiKey(ApiKeyInfo):
    """Ответ при выпуске: полный ключ показывается один раз."""

    api_key: str


class CarTime(BaseModel):
    """Машина клиента и время её обработки."""

    car_id: str
    seconds: float = Field(description="Секунды, затраченные на обработку потоков этой машины.")


class Session(BaseModel):
    """Один поток / одна машина."""

    session_id: str
    source: Source
    video: str = ""
    rtsp_url: str = ""
    car_id: str = ""
    client_id: str = ""
    model: str
    created_at: float
    finished_at: float = 0
    output_rtsp: str = ""
    output_hls: str = ""
    output_webrtc: str = ""


class Event(BaseModel):
    """Предупреждение для водителя и для клиента API."""

    session_id: str
    car_id: str = ""
    frame_id: int
    timestamp: float
    type: EventType
    track_id: int
    message: str
