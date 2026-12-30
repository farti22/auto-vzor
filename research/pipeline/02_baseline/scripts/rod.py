"""Чтение ROD-Dataset и сведение 25 классов к четырём группам."""
import random
from pathlib import Path

import cv2
import numpy as np
import yaml

RESEARCH = Path(__file__).resolve().parents[3]
DATA = RESEARCH / "dataset" / "ROD-Dataset" / "dataset"
MODELS = RESEARCH / "models"

SEED = 42
FRAME_SIZE = 640
GROUPS = ("person", "vehicle", "obstacle", "scenery")
# scenery: элементы сцены, о которых не нужно предупреждать. Остальные классы, включая Dog, препятствия.
ROD_TO_WORK = {
    "Person": "person",
    **dict.fromkeys(("Bike", "Car", "Motorcycle", "Truck", "Bus"), "vehicle"),
    **dict.fromkeys(("Road", "Pedestrian crosswalk", "Manhole", "Building", "Traffic sign"), "scenery"),
}
NAMES = yaml.safe_load((DATA / "data.yaml").read_text())["names"]
GROUP_OF = {name: ROD_TO_WORK.get(name, "obstacle") for name in NAMES}
CLASSES = [name for name in NAMES if GROUP_OF[name]]


def list_images(split, fraction=1.0):
    files = sorted((DATA / split / "images").glob("*.jpg"))
    return random.Random(SEED).sample(files, round(len(files) * fraction))


def parse_label(line):
    """Строка YOLO или полигон -> (класс ROD, рамка x1 y1 x2 y2 в кадре FRAME_SIZE)."""
    cls_id, *coords = line.split()
    c = np.clip(np.array(coords, float), 0, 1) * FRAME_SIZE
    if len(c) == 4:
        c = np.concatenate([c[:2] - c[2:] / 2, c[:2] + c[2:] / 2])
    else:
        pts = c.reshape(-1, 2)
        c = np.concatenate([pts.min(0), pts.max(0)])
    return NAMES[int(cls_id)], np.clip(c, 0, FRAME_SIZE)


def load_labels(path):
    lines = (path.parent.parent / "labels" / f"{path.stem}.txt").read_text().splitlines()
    targets = [parse_label(line) for line in lines if line.strip()]
    return [(cls, box) for cls, box in targets if GROUP_OF[cls] and min(box[2:] - box[:2]) >= 2]


def load_image(path):
    return cv2.resize(cv2.imread(str(path)), (FRAME_SIZE, FRAME_SIZE), interpolation=cv2.INTER_AREA)


def boxes_of(targets, keep):
    return np.array([box for cls, box in targets if keep(cls)]).reshape(-1, 4)
