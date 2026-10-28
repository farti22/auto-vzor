# Загрузка .pt и разбор одного кадра.

from ultralytics import YOLO

from contracts.schemas import ObjectClass
from services import catalog

_models: dict[str, YOLO] = {}

PERSON = {"person"}
VEHICLE = {"car", "truck", "bus", "motorcycle", "bicycle", "van", "vehicle"}
OBSTACLE = {"obstacle", "cone", "barrier", "debris"}


def load(name: str) -> YOLO:
    if name not in _models:
        _models[name] = YOLO(str(catalog.model_path(name)))
    return _models[name]


def map_class(name: str) -> ObjectClass | None:
    label = name.lower()
    if label in PERSON:
        return "person"
    if label in VEHICLE:
        return "vehicle"
    if label in OBSTACLE:
        return "obstacle"
    return None


def predict(name: str, frame) -> list[tuple[str, float, tuple[float, float, float, float]]]:
    result = load(name).predict(frame, verbose=False, device="cpu")[0]
    found: list[tuple[str, float, tuple[float, float, float, float]]] = []
    if result.boxes is None:
        return found
    names = result.names
    for box in result.boxes:
        mapped = map_class(str(names[int(box.cls[0])]))
        if mapped is None:
            continue
        x1, y1, x2, y2 = (float(v) for v in box.xyxy[0])
        found.append((mapped, float(box.conf[0]), (x1, y1, x2, y2)))
    return found
