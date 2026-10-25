# Общий контракт между детектором, анализатором и UI.

from typing import Literal

from pydantic import BaseModel

ObjectClass = Literal["person", "vehicle", "obstacle"]
EventType = Literal["sudden_appearance", "approaching"]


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
    """Результат разбора одного кадра."""
    session_id: str
    frame_id: int
    timestamp: float
    model: str
    detections: list[Detection]


Source = Literal["file", "stream"]


class StartSession(BaseModel):
    """Запрос на старт разбора файла или потока."""
    session_id: str
    source: Source = "file"
    video: str = ""
    model: str


class Event(BaseModel):
    """Предупреждение для водителя."""
    session_id: str
    frame_id: int
    timestamp: float
    type: EventType
    track_id: int
    message: str
