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
    """Грузим модель и один раз гоняем пустой кадр при регистрации сессии,
    чтобы начало видео не ждало холодный старт.
    Повторный вызов для той же модели ничего не делает."""
    if name in _warmed:
        return
    blank = np.zeros((640, 640, 3), dtype=np.uint8)
    load(name).predict(blank, verbose=False, device=DEVICE, imgsz=cfg.get("detector.yolo_imgsz"))
    _warmed.add(name)


_ANIMALS = frozenset(
    {
        "bird",
        "cat",
        "dog",
        "horse",
        "sheep",
        "cow",
        "elephant",
        "bear",
        "zebra",
        "giraffe",
    }
)


def map_class(name: str) -> ObjectClass | None:
    """None, если объект не с дороги: в кадр и в анализ не попадает."""
    label = name.lower().replace("_", " ")
    if (
        "traffic light" in label
        or "sign" in label
        or label == "parking meter"
        or set(label.split()) & _ANIMALS
    ):
        return None
    if "person" in label or label == "pedestrian":
        return "person"
    if any(word in label for word in ("car", "truck", "bus", "motor", "bike", "bicycle")):
        return "vehicle"
    return "obstacle"


_SPEED = ("preprocess", "inference", "postprocess")


def predict(
    name: str,
    frame,
    conf: float | None = None,
) -> tuple[list[tuple[str, float, tuple[float, float, float, float]]], dict[str, float]]:
    result = load(name).predict(
        frame,
        verbose=False,
        device=DEVICE,
        imgsz=cfg.get("detector.yolo_imgsz"),
        conf=cfg.get("detector.yolo_conf") if conf is None else conf,
    )[0]
    found: list[tuple[str, float, tuple[float, float, float, float]]] = []
    if result.boxes is not None:
        names = result.names
        for box in result.boxes:
            mapped = map_class(str(names[int(box.cls[0])]))
            if mapped is None:
                continue
            x1, y1, x2, y2 = (float(v) for v in box.xyxy[0])
            found.append((mapped, float(box.conf[0]), (x1, y1, x2, y2)))
    raw = result.speed or {}
    speed = {key: float(raw[key]) for key in _SPEED if raw.get(key) is not None}
    return found, speed
