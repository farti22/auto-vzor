"""Прогон моделей и разбор ошибок для сравнения на test."""
import sys
import time
from collections import Counter
from pathlib import Path

import cv2
import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "02_baseline" / "scripts"))
from hog_detector import HogDetector, nms, parallel  # noqa: E402
from metrics import MATCH_IOU, average_precision, iou, match, rank  # noqa: E402
from rod import FRAME_SIZE, GROUP_OF, GROUPS, MODELS, boxes_of, load_image, load_labels  # noqa: E402

YOLO_CONF = 0.001
YOLO_NMS = 0.6
YOLO_MAX_DET = 100
COLORS = {"person": (40, 180, 40), "vehicle": (40, 40, 220), "obstacle": (0, 165, 255), "scenery": (220, 120, 40)}


def cached(path, fn):
    """Предсказания считаются один раз и переиспользуются при повторном запуске."""
    if not path.exists():
        t0 = time.time()
        frames = fn()
        joblib.dump((frames, round(time.time() - t0, 1)), path, compress=3)
    return joblib.load(path)


def run_hog(paths):
    model = HogDetector(**joblib.load(MODELS / "hog_svm_baseline.joblib"))
    return parallel(model.predict, paths)


def run_yolo(model, paths, batch=16):
    frames = []
    for i in range(0, len(paths), batch):
        chunk = paths[i:i + batch]
        results = model.predict([str(p) for p in chunk], imgsz=model.ckpt["train_args"]["imgsz"],
                                conf=YOLO_CONF, iou=YOLO_NMS, verbose=False)
        for path, r in zip(chunk, results):
            boxes = r.boxes.xyxyn.cpu().numpy().astype(float) * FRAME_SIZE
            scores = r.boxes.conf.cpu().numpy().astype(float)
            groups = np.array([GROUP_OF[model.names[int(c)]] for c in r.boxes.cls.cpu().numpy()], object)
            preds = {}
            for g in GROUPS:
                sel = groups == g
                preds[g] = nms(boxes[sel], scores[sel], YOLO_MAX_DET, YOLO_NMS) if sel.any() else (boxes[sel], scores[sel])
            frames.append({"path": path, "targets": [(GROUP_OF[c], b) for c, b in load_labels(path)], "preds": preds})
    return frames


def map50_95(frames):
    return float(np.mean([average_precision(hits, n) for thr in np.arange(0.5, 0.96, 0.05)
                          for _, hits, n in rank(frames, thr).values()]))


def kept(frame, thr):
    """Рамки выше порога, по убыванию уверенности внутри класса."""
    return {g: (b[s >= thr[g]], s[s >= thr[g]]) for g, (b, s) in frame["preds"].items()}


def analyze(frames, thr):
    """Матрица ошибок, типы ошибок и полнота по размеру объекта.

    Строки матрицы: истинный класс, столбцы: ответ модели. Последний индекс означает фон.
    """
    labels = [*GROUPS, "фон"]
    idx = {g: i for i, g in enumerate(labels)}
    bg = idx["фон"]
    matrix = np.zeros((bg + 1, bg + 1), int)
    kinds, sizes = Counter(), []
    for frame in frames:
        targets = frame["targets"]
        gts = boxes_of(targets, lambda c: True)
        gt_cls = np.array([c for c, _ in targets], object)
        free = np.ones(len(gts), bool)
        rest = []
        for g, (boxes, _) in kept(frame, thr).items():
            own = np.where(gt_cls == g)[0]
            for box in boxes:
                ov = iou(box, gts[own]) * free[own]
                if ov.max(initial=0) >= MATCH_IOU:
                    free[own[ov.argmax()]] = False
                    matrix[idx[g], idx[g]] += 1
                else:
                    rest.append((g, box))
        for (g, box), missed in zip(targets, free):
            sizes.append((g, (box[2:] - box[:2]).prod() / FRAME_SIZE ** 2, not missed))
        for g, box in rest:
            ov = iou(box, gts)
            cand = ov * free * (gt_cls != g)
            if cand.max(initial=0) >= MATCH_IOU:
                j = cand.argmax()
                free[j] = False
                matrix[idx[gt_cls[j]], idx[g]] += 1
                kinds["неверный класс"] += 1
                continue
            matrix[bg, idx[g]] += 1
            same = ov[gt_cls == g].max(initial=0)
            kinds["дубль" if same >= MATCH_IOU else "неточная рамка" if same >= 0.1 else "срабатывание на фоне"] += 1
        for (g, box), missed in zip(targets, free):
            if missed:
                matrix[idx[g], bg] += 1
                kinds["пропуск"] += 1
    sizes = pd.DataFrame(sizes, columns=["group", "area", "found"])
    sizes["size"] = pd.cut(sizes["area"], [0, 0.02, 0.25, 1.01], right=False,
                           labels=["мелкие (<2%)", "средние (2-25%)", "крупные (>25%)"])
    return pd.DataFrame(matrix, index=labels, columns=labels), kinds, sizes


def frame_errors(frame, thr):
    """Для каждого класса: (пропуски, ложные рамки) на кадре."""
    out = {}
    for g, (boxes, _) in kept(frame, thr).items():
        gts = boxes_of(frame["targets"], lambda c: c == g)
        tp = int(match(boxes, gts).sum())
        out[g] = (len(gts) - tp, len(boxes) - tp)
    return out


def draw(image, items, title):
    canvas = image.copy()
    for g, box in items:
        x1, y1, x2, y2 = box.astype(int)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), COLORS[g], 4)
    cv2.rectangle(canvas, (0, 0), (170, 40), (0, 0, 0), -1)
    cv2.putText(canvas, title, (10, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
    return canvas


def panel(hog_frame, yolo_frame, hog_thr, yolo_thr):
    """Разметка, ответ HOG+SVM и ответ YOLO рядом."""
    image = load_image(hog_frame["path"])
    views = [draw(image, hog_frame["targets"], "GT")]
    for title, frame, thr in (("HOG+SVM", hog_frame, hog_thr), ("YOLO", yolo_frame, yolo_thr)):
        views.append(draw(image, [(g, b) for g, (boxes, _) in kept(frame, thr).items() for b in boxes], title))
    return np.hstack(views)
