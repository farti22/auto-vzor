# Загрузка .pt и разбор одного кадра.

import os

import numpy as np
from ultralytics import YOLO

from contracts.schemas import ObjectClass
from core.settings import cfg
from services import catalog

_models: dict[str, YOLO] = {}
_warmed: set[str] = set()
DEVICE = os.environ.get("YOLO_DEVICE", "cpu")


def load(name: str) -> YOLO:
    if name not in _models:
        _models[name] = YOLO(str(catalog.model_path(name)))
    return _models[name]


def warmup(name: str) -> None:
    """Загрузка + один холостой прогон на пустом кадре. Вызывается при
    регистрации сессии, чтобы начало видео не уходило в холодный инференс.
    Повторные вызовы по той же модели это no-op."""
    if name in _warmed:
        return
    blank = np.zeros((640, 640, 3), dtype=np.uint8)
    load(name).predict(blank, verbose=False, device=DEVICE, imgsz=cfg.get("detector.yolo_imgsz"))
    _warmed.add(name)


def map_class(name: str) -> ObjectClass | None:
    """None: объект не на дороге, в кадр и в анализ не попадает."""
    label = name.lower().replace("_", " ")
    # Светофор висит над полосой, низ рамки попадает в коридор и выглядит как препятствие.
    if "traffic light" in label:
        return None
    if "person" in label or label == "pedestrian":
        return "person"
    if any(word in label for word in ("car", "truck", "bus", "motor", "bike", "bicycle")):
        return "vehicle"
    return "obstacle"


def predict(name: str, frame) -> list[tuple[str, float, tuple[float, float, float, float]]]:
    result = load(name).predict(
        frame,
        verbose=False,
        device=DEVICE,
        imgsz=cfg.get("detector.yolo_imgsz"),
        conf=cfg.get("detector.yolo_conf"),
    )[0]
    found: list[tuple[str, float, tuple[float, float, float, float]]] = []
    if result.boxes is None:
        return found
    names = result.names
    for box in result.boxes:
        cls_name = str(names[int(box.cls[0])])
        mapped = map_class(cls_name)
        if mapped is None:
            continue
        x1, y1, x2, y2 = (float(v) for v in box.xyxy[0])
        found.append((mapped, float(box.conf[0]), (x1, y1, x2, y2)))
    return found
