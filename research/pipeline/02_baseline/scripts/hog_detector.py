"""Детектор на скользящем окне: HOG, цвет и линейный SVM для каждого класса ROD."""
import zlib
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from sklearn.mixture import GaussianMixture
from sklearn.svm import LinearSVC

from metrics import iou
from rod import CLASSES, FRAME_SIZE, GROUP_OF, GROUPS, SEED, boxes_of, load_image, load_labels

cv2.setNumThreads(1)

CELL = 8
SHAPES = ((8, 8), (6, 10), (10, 6))  # окна (ширина, высота) в ячейках HOG
COLOR_WEIGHT = 0.5
PRIOR_WEIGHT = 0.2
PRIOR_COMPONENTS = 3
SVM_C = 0.01
PAD = 16
PYRAMID_SCALE = 1.25
NMS_IOU = 0.4
MAX_DET = 20
NEG_PER_IMAGE = 3
MAX_NEG = 4000
HNM_ROUNDS = 4
HNM_IMAGES = 500
HNM_PER_IMAGE = 2

CONFIG = {k.lower(): v for k, v in globals().items() if k.isupper() and k not in ("CLASSES", "GROUP_OF", "GROUPS")}
WORKERS = 8

HOG = cv2.HOGDescriptor((16, 16), (16, 16), (CELL, CELL), (CELL, CELL), 9)


def parallel(fn, items):
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(fn, items))


# Признаки

def feature_grids(image):
    """Сетка блоков HOG и сетка среднего цвета ячеек."""
    rows, cols = image.shape[0] // CELL, image.shape[1] // CELL
    hog = HOG.compute(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)).reshape(rows - 1, cols - 1, 36)
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB).astype(np.float32) / 255
    color = (cv2.resize(lab, (cols, rows), interpolation=cv2.INTER_AREA) - 0.5) * COLOR_WEIGHT
    return hog, color


def window_features(image, box, shape):
    size = np.array(shape) * CELL
    scale = size / (box[2:] - box[:2])
    if scale.min() < 0.5:
        k = int(1 / scale.min())
        image = cv2.blur(image, (k, k))
    matrix = np.hstack([np.diag(scale), (-box[:2] * scale)[:, None]])
    patch = cv2.warpAffine(image, matrix, tuple(int(s) for s in size), borderMode=cv2.BORDER_REFLECT)
    return np.concatenate([grid.ravel() for grid in feature_grids(patch)])


def convolve(grid, kernels):
    """Отклик всех линейных шаблонов в каждой позиции сетки."""
    k, kh, kw, c = kernels.shape
    rows, cols = grid.shape[0] - kh + 1, grid.shape[1] - kw + 1
    strips = np.lib.stride_tricks.sliding_window_view(grid.reshape(len(grid), -1), kw * c, axis=1)[:, ::c]
    partial = (strips.reshape(-1, kw * c) @ kernels.reshape(k * kh, kw * c).T).reshape(len(grid), cols, k, kh)
    return sum(partial[i:i + rows, :, :, i] for i in range(kh)).transpose(2, 0, 1)


# Окна и пирамида

def fit_window(box, shape):
    """Окно с пропорциями шаблона, тем же центром и той же площадью, что у рамки."""
    center = (box[:2] + box[2:]) / 2
    size = np.array(shape) * np.sqrt((box[2:] - box[:2]).prod() / (shape[0] * shape[1]))
    return np.concatenate([center - size / 2, center + size / 2])


def usable(box, shape):
    window = fit_window(box, shape)
    return iou(window, [box])[0] >= 0.6 and window[2] - window[0] >= shape[0] * CELL / 2


def random_window(shape, rng):
    size = np.array(shape) * CELL * np.exp(rng.uniform(0, np.log(FRAME_SIZE / (max(shape) * CELL))))
    corner = rng.uniform(0, FRAME_SIZE - size)
    return np.concatenate([corner, corner + size])


def pyramid_sides():
    sides, n = [], FRAME_SIZE
    while n >= 40:
        sides.append(round(n / CELL) * CELL)
        n /= PYRAMID_SCALE
    return sides


SIDES = pyramid_sides()


def level_boxes(side, shape):
    w, h = shape
    cells = (side + 2 * PAD) // CELL
    ys, xs = np.mgrid[:cells - h + 1, :cells - w + 1]
    scale = FRAME_SIZE / side
    corner = (np.column_stack([xs.ravel(), ys.ravel()]) * CELL - PAD) * scale
    return np.hstack([corner, corner + np.array(shape) * CELL * scale])


def pyramid(image):
    for side in SIDES:
        small = cv2.resize(image, (side, side), interpolation=cv2.INTER_AREA)
        yield side, *feature_grids(cv2.copyMakeBorder(small, PAD, PAD, PAD, PAD, cv2.BORDER_REFLECT))


def nms(boxes, scores, limit, thr=NMS_IOU):
    order = np.argsort(-scores)[:400]
    boxes, scores = boxes[order], scores[order]
    rects = np.hstack([boxes[:, :2], boxes[:, 2:] - boxes[:, :2]])
    # NMSBoxes принимает только неотрицательные оценки.
    keep = np.array(cv2.dnn.NMSBoxes(rects.tolist(), (scores - scores.min() + 1).tolist(), 0.0, thr), int)
    keep = keep.ravel()[:limit]
    return boxes[keep], scores[keep]


def merge(parts, limit):
    return nms(np.vstack([b for b, _ in parts]), np.concatenate([s for _, s in parts]), limit)


# Поправка за размер и положение

def geometry(boxes):
    center = (boxes[:, :2] + boxes[:, 2:]) / 2 / FRAME_SIZE
    log_area = np.log((boxes[:, 2:] - boxes[:, :2]).prod(1) / FRAME_SIZE ** 2)
    return np.column_stack([log_area, center])


def fit_prior(boxes):
    points = geometry(np.array(boxes))
    gmm = GaussianMixture(min(PRIOR_COMPONENTS, max(1, len(points) // 40)), reg_covar=0.01, random_state=SEED).fit(points)
    return gmm, gmm.score_samples(points).mean()


def fit_svm(data):
    pos, neg = data
    clf = LinearSVC(C=SVM_C, max_iter=2000, random_state=SEED).fit(np.vstack([pos, neg]), [1] * len(pos) + [0] * len(neg))
    return clf.coef_[0].astype(np.float32), np.float32(clf.intercept_[0])


class HogDetector:
    def __init__(self, shapes, priors, weights=None, score_thr=None):
        self.shapes, self.priors, self.score_thr = shapes, priors, score_thr
        self.members = {shape: [c for c in CLASSES if shapes[c] == shape] for shape in SHAPES}
        # Сетка окон и поправка одинаковы для всех кадров, поэтому считаются один раз.
        self.layout = {}
        for side in SIDES:
            for shape, names in self.members.items():
                if names and (side + 2 * PAD) // CELL >= max(shape):
                    boxes = level_boxes(side, shape)
                    self.layout[side, shape] = boxes, np.array([self.prior(boxes, c) for c in names])
        if weights:
            self.set_weights(weights)

    def state(self):
        return {"shapes": self.shapes, "priors": self.priors, "weights": self.weights, "score_thr": self.score_thr}

    def prior(self, boxes, cls):
        gmm, offset = self.priors[cls]
        return PRIOR_WEIGHT * (gmm.score_samples(geometry(boxes)) - offset)

    def set_weights(self, weights):
        self.weights, self.packed = weights, {}
        for (w, h), names in self.members.items():
            if not names:
                continue
            coef = np.array([weights[c][0] for c in names])
            n_hog = (w - 1) * (h - 1) * 36
            self.packed[w, h] = (coef[:, :n_hog].reshape(-1, h - 1, w - 1, 36), coef[:, n_hog:].reshape(-1, h, w, 3),
                                 np.array([weights[c][1] for c in names]))

    def detect(self, image, use_prior=True, limit=10):
        """Лучшие окна каждого исходного класса."""
        found = {cls: [] for cls in CLASSES}
        for side, hog, color in pyramid(image):
            for shape, (k_hog, k_color, bias) in self.packed.items():
                if (side, shape) not in self.layout:
                    continue
                boxes, bonus = self.layout[side, shape]
                response = (convolve(hog, k_hog) + convolve(color, k_color)).reshape(len(bias), -1) + bias[:, None]
                if use_prior:
                    response = response + bonus
                for cls, scores in zip(self.members[shape], response):
                    top = np.argsort(-scores)[:50]
                    found[cls].append((boxes[top], scores[top]))
        return {cls: merge(parts, limit) for cls, parts in found.items()}

    def predict(self, path):
        """Кадр с разметкой и предсказаниями по трём рабочим классам."""
        found = self.detect(load_image(path))
        preds = {g: merge([found[c] for c in CLASSES if GROUP_OF[c] == g], MAX_DET) for g in GROUPS}
        return {"path": path, "targets": [(GROUP_OF[c], box) for c, box in load_labels(path)], "preds": preds}

    def collect(self, path):
        image, targets = load_image(path), load_labels(path)
        rng = np.random.default_rng(zlib.crc32(path.name.encode()))
        taken = boxes_of(targets, lambda cls: True)
        pos = [(cls, window_features(image, fit_window(box, self.shapes[cls]), self.shapes[cls]))
               for cls, box in targets if usable(box, self.shapes[cls])]
        neg = []
        for shape in SHAPES:
            for _ in range(NEG_PER_IMAGE):
                window = random_window(shape, rng)
                covered = {targets[i][0] for i in np.where(iou(window, taken) >= 0.3)[0]}
                neg.append((shape, covered, window_features(image, window, shape)))
        return pos, neg

    def mine(self, path):
        image, targets = load_image(path), load_labels(path)
        out = {}
        for cls, (boxes, scores) in self.detect(image, use_prior=False, limit=4).items():
            gts = boxes_of(targets, lambda c: c == cls)
            hard = [b for b, s in zip(boxes, scores) if s > -1 and iou(b, gts).max(initial=0) < 0.3]
            out[cls] = [window_features(image, b, self.shapes[cls]) for b in hard[:HNM_PER_IMAGE]]
        return out

    @classmethod
    def fit(cls, paths):
        boxes = {c: [] for c in CLASSES}
        for path in paths:
            for c, box in load_labels(path):
                boxes[c].append(box)
        # Для каждого класса берётся форма окна, подходящая большинству его объектов.
        shapes = {c: max(SHAPES, key=lambda s: sum(usable(b, s) for b in bs)) for c, bs in boxes.items()}
        model = cls(shapes, {c: fit_prior(bs) for c, bs in boxes.items()})

        pos = {c: [] for c in CLASSES}
        neg = {shape: [] for shape in SHAPES}
        for frame_pos, frame_neg in parallel(model.collect, paths):
            for c, f in frame_pos:
                pos[c].append(f)
            for shape, covered, f in frame_neg:
                neg[shape].append((covered, f))

        rng = np.random.default_rng(SEED)
        data = {}
        for c in CLASSES:
            # Фон: случайные окна и объекты других классов той же формы.
            pool = [f for covered, f in neg[shapes[c]] if c not in covered]
            pool += [f for other in model.members[shapes[c]] if other != c for f in pos[other]]
            picked = rng.choice(len(pool), min(MAX_NEG, len(pool)), replace=False)
            data[c] = [np.array(pos[c]), np.array([pool[i] for i in picked])]
        model.set_weights(dict(zip(CLASSES, parallel(fit_svm, data.values()))))

        # Hard negative mining: ложные срабатывания на train добавляются в фон.
        for r in range(HNM_ROUNDS):
            mined = parallel(model.mine, paths[r * HNM_IMAGES:(r + 1) * HNM_IMAGES])
            added = 0
            for c in CLASSES:
                extra = [f for frame in mined for f in frame[c]]
                if extra:
                    data[c][1] = np.vstack([data[c][1], extra])
                    added += len(extra)
            model.set_weights(dict(zip(CLASSES, parallel(fit_svm, data.values()))))
            print(f"раунд hard negative mining {r + 1}: добавлено {added} окон фона")
        return model
