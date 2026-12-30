"""Метрики детекции при IoU 0.5."""
import numpy as np

from rod import GROUPS, boxes_of

MATCH_IOU = 0.5


def iou(box, boxes):
    boxes = np.reshape(boxes, (-1, 4))
    inter = np.clip(np.minimum(box[2:], boxes[:, 2:]) - np.maximum(box[:2], boxes[:, :2]), 0, None).prod(1)
    return inter / ((box[2:] - box[:2]).prod() + (boxes[:, 2:] - boxes[:, :2]).prod(1) - inter)


def match(boxes, gts, thr=MATCH_IOU):
    """Для каждой рамки по убыванию уверенности: найдена ли ещё не занятая цель."""
    free = np.ones(len(gts), bool)
    hits = np.zeros(len(boxes), bool)
    for i, box in enumerate(boxes):
        overlap = iou(box, gts) * free
        if overlap.max(initial=0) >= thr:
            free[overlap.argmax()] = False
            hits[i] = True
    return hits


def rank(frames, thr=MATCH_IOU):
    """Кадры -> {группа: (оценки по убыванию, попадания, число целей)}."""
    ranked = {}
    for g in GROUPS:
        scores, hits, gt_count = [], [], 0
        for frame in frames:
            gts = boxes_of(frame["targets"], lambda c: c == g)
            boxes, s = frame["preds"][g]
            scores.append(s)
            hits.append(match(boxes, gts, thr))
            gt_count += len(gts)
        scores = np.concatenate(scores)
        order = np.argsort(-scores, kind="stable")
        ranked[g] = (scores[order], np.concatenate(hits)[order], gt_count)
    return ranked


def average_precision(hits, gt_count):
    precision = np.maximum.accumulate((np.cumsum(hits) / np.arange(1, len(hits) + 1))[::-1])[::-1]
    return float((precision * hits).sum() / gt_count)


def rates(tp, n_pred, gt_count):
    tp, fp, fn = int(tp), int(n_pred - tp), int(gt_count - tp)
    return {"gt": gt_count, "tp": tp, "fp": fp, "fn": fn,
            "precision": tp / max(n_pred, 1), "recall": tp / gt_count, "f1": 2 * tp / (2 * tp + fp + fn)}


def evaluate(model, split, ranked, images, thr, seconds):
    per_class = {}
    for g, (scores, hits, gt_count) in ranked.items():
        kept = hits[scores >= thr[g]]
        per_class[g] = {**rates(kept.sum(), len(kept), gt_count), "ap50": average_precision(hits, gt_count)}
    tp, fp, gt_count = (sum(m[k] for m in per_class.values()) for k in ("tp", "fp", "gt"))
    total = rates(tp, tp + fp, gt_count)
    return {
        "model": model, "split": split, "images": images,
        "score_thr": thr, "match_iou": MATCH_IOU,
        **{k: total[k] for k in ("precision", "recall", "f1")},
        "accuracy": tp / (gt_count + fp),
        "mAP50": float(np.mean([m["ap50"] for m in per_class.values()])),
        "seconds": seconds, "per_class": per_class,
    }


def search_threshold(scores, hits, gt_count):
    """Порог с лучшим F1 и несколько точек перебора для отчёта."""
    tp = np.cumsum(hits)
    best = int((2 * tp / (np.arange(1, len(hits) + 1) + gt_count)).argmax())
    grid = np.unique(np.append(np.geomspace(1, len(hits), 20).astype(int) - 1, best))
    rows = [{"score_thr": float(scores[i]),
             **{k: v for k, v in rates(tp[i], i + 1, gt_count).items() if k in ("precision", "recall", "f1")}}
            for i in grid]
    return float(scores[best]), rows
