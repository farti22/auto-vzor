from typing import Literal

from pydantic import BaseModel

ObjectClass = Literal["person", "vehicle", "obstacle"]
EventType = Literal["sudden_appearance", "approaching"]


class BBox(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float


class Detection(BaseModel):
    track_id: int
    cls: ObjectClass
    conf: float
    bbox: BBox


class DetectionResult(BaseModel):
    session_id: str
    frame_id: int
    timestamp: float
    model: str
    detections: list[Detection]


class Event(BaseModel):
    session_id: str
    frame_id: int
    timestamp: float
    type: EventType
    track_id: int
    message: str
