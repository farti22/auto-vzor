# Загрузка .pt и разбор одного кадра.

import os

from ultralytics import YOLO

from contracts.schemas import ObjectClass
from services import catalog

_models: dict[str, YOLO] = {}
DEVICE = os.environ.get("YOLO_DEVICE", "cpu")


def load(name: str) -> YOLO:
    if name not in _models:
        _models[name] = YOLO(str(catalog.model_path(name)))
    return _models[name]


def map_class(name: str) -> ObjectClass:
    label = name.lower().replace("_", " ")
    if "person" in label or label == "pedestrian":
        return "person"
    if any(word in label for word in ("car", "truck", "bus", "motor", "bike", "bicycle")):
        return "vehicle"
    return "obstacle"


def predict(name: str, frame) -> list[tuple[str, float, tuple[float, float, float, float]]]:
    result = load(name).predict(frame, verbose=False, device=DEVICE, imgsz=640)[0]
    found: list[tuple[str, float, tuple[float, float, float, float]]] = []
    if result.boxes is None:
        return found
    names = result.names
    for box in result.boxes:
        cls_name = str(names[int(box.cls[0])])
        mapped = map_class(cls_name)
        x1, y1, x2, y2 = (float(v) for v in box.xyxy[0])
        found.append((mapped, float(box.conf[0]), (x1, y1, x2, y2)))
    return found
