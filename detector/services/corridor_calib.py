# Полоса по маске TwinLite. Две линии дают ленту между ними.
# Зазор пары и скачок ограничены, иначе лента не сходится с рядами.
# Нет двух линий: прямая трапеция по зелёному перед капотом. Выше зелёного не поднимаемся.
# Верхние углы не разъезжаются оба относительно нижних: поворот выпускает одну сторону.
# Машина перед серединой кадра тоже дорога, иначе дыра от неё стирает ленту.

import logging
import os
import time

import cv2
import numpy as np
import torch

from contracts.corridor import Lane
from core.config import MODELS_DIR
from core.settings import cfg
from services.twinlite_net import TwinLiteNetPlus

log = logging.getLogger("twinlite")

WEIGHTS = MODELS_DIR / "twinlitenetplus_medium.pth"
_IMG = 640
# Сколько строк у левого и правого края.
_GRID = 24


class _Cfg:
    config = "medium"


class LaneNet:
    def __init__(self) -> None:
        self._model: torch.nn.Module | None = None
        self._failed = False
        self._device = os.environ.get("YOLO_DEVICE", "cpu")

    def region(
        self,
        bgr: np.ndarray,
        want_mask: bool = False,
        cars: tuple[tuple[float, float, float, float], ...]
        | list[tuple[float, float, float, float]] = (),
    ) -> tuple[Lane | None, np.ndarray | None]:
        """Края полосы. cars это рамки машин в пикселях кадра. Если нужна маска, она тоже в ответе."""
        model = self._net()
        if model is None:
            return None, None
        blob, top, bottom, left, right = _letterbox(bgr)
        tensor = torch.from_numpy(blob).to(self._device)
        with torch.inference_mode():
            road, lane = model(tensor)
        road_m = road.argmax(1)[0].detach().cpu().numpy() == 1
        lane_m = lane.argmax(1)[0].detach().cpu().numpy() == 1
        road_m = road_m[top : road_m.shape[0] - bottom, left : road_m.shape[1] - right]
        lane_m = lane_m[top : lane_m.shape[0] - bottom, left : lane_m.shape[1] - right]
        if road_m.size == 0:
            return None, None
        mask = _color_mask(road_m, lane_m, bgr.shape[1], bgr.shape[0]) if want_mask else None
        return _ribbon(lane_m, road_m, _scale_cars(cars, bgr.shape, road_m.shape)), mask

    def close(self) -> None:
        self._model = None

    def _net(self) -> torch.nn.Module | None:
        if self._model is not None or self._failed:
            return self._model
        if not WEIGHTS.is_file():
            self._failed = True
            log.error("нет весов %s", WEIGHTS.name)
            return None
        try:
            model = TwinLiteNetPlus(_Cfg())
            model.load_state_dict(torch.load(WEIGHTS, map_location="cpu", weights_only=True))
            model.eval().to(self._device)
            # Общий пул torch. Половина ядер, иначе TwinLite вместе с YOLO забивает CPU.
            cores = os.cpu_count() or 2
            torch.set_num_threads(max(1, cores // 2))
        except Exception:
            self._failed = True
            log.exception("TwinLiteNet+ не загрузился")
            return None
        self._model = model
        log.info(
            "TwinLiteNet+ %s на %s, потоков torch %s",
            _Cfg.config,
            self._device,
            torch.get_num_threads(),
        )
        return model


def _letterbox(bgr: np.ndarray) -> tuple[np.ndarray, int, int, int, int]:
    height, width = bgr.shape[:2]
    scale = min(_IMG / height, _IMG / width)
    new_w, new_h = int(round(width * scale)), int(round(height * scale))
    pad_w = float(_IMG - new_w) % 32
    pad_h = float(_IMG - new_h) % 32
    left = int(round(pad_w / 2 - 0.1))
    right = int(round(pad_w / 2 + 0.1))
    top = int(round(pad_h / 2 - 0.1))
    bottom = int(round(pad_h / 2 + 0.1))
    resized = cv2.resize(bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)
    boxed = cv2.copyMakeBorder(
        resized,
        top,
        bottom,
        left,
        right,
        cv2.BORDER_CONSTANT,
        value=(114, 114, 114),
    )
    rgb = boxed[:, :, ::-1].transpose(2, 0, 1)
    blob = np.ascontiguousarray(rgb, dtype=np.float32)[None] / 255.0
    return blob, top, bottom, left, right


def _nearest(row: np.ndarray, center: float) -> tuple[float, float] | None:
    """Ближайшие линии слева и справа от середины."""
    xs = np.flatnonzero(row)
    left = xs[xs < center]
    right = xs[xs > center]
    if left.size == 0 or right.size == 0:
        return None
    return float(left[-1]), float(right[0])


def _color_mask(road: np.ndarray, lane: np.ndarray, width: int, height: int) -> np.ndarray:
    """Дебаг-маска: асфальт зелёный, разметка красная."""
    mask = np.zeros((road.shape[0], road.shape[1], 4), dtype=np.uint8)
    mask[road] = (60, 170, 60, 110)
    mask[lane] = (60, 60, 230, 160)
    return cv2.resize(mask, (width, height), interpolation=cv2.INTER_NEAREST)


def _fit(left: np.ndarray, right: np.ndarray, min_width: float) -> tuple[np.ndarray, np.ndarray]:
    """Сглаживаем края: середина дугой, ширина к капоту по прямой."""
    if left.size < 4:
        return left, right
    t = np.linspace(0.0, 1.0, left.size)
    center = np.polyval(np.polyfit(t, (left + right) / 2, 2), t)
    width = np.maximum(np.polyval(np.polyfit(t, right - left, 1), t), min_width)
    return center - width / 2, center + width / 2


def _keep_perspective(left: np.ndarray, right: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Верхние углы не разъезжаются оба относительно нижних.

    Поворот выпускает одну сторону: вторая тогда внутри капота, это нормально.
    Обе наружу: вдаль шире, чем у капота, перспектива сломана. Меньший вылет
    снимаем с обеих сторон, одна становится вровень с низом.
    """
    if left.size < 2:
        return left, right
    left = left.astype(float, copy=True)
    right = right.astype(float, copy=True)
    near_l = float(left[-1])
    near_r = float(right[-1])
    for i in range(left.size - 1):
        out_l = near_l - float(left[i])
        out_r = float(right[i]) - near_r
        if out_l > 0 and out_r > 0:
            pull = min(out_l, out_r)
            left[i] += pull
            right[i] -= pull
    return left, right


def _edges_at(lane: Lane, ys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    src = np.linspace(lane.top, lane.bottom, len(lane.left))
    return np.interp(ys, src, lane.left), np.interp(ys, src, lane.right)


def stable(current: Lane | None, found: Lane) -> bool:
    """True, если замер на том же месте. Скачок середины, ширины, капота или дальнего края отбрасываем."""
    if current is None or len(current.left) < 2 or len(found.left) < 2:
        return True
    jump = cfg.get("lane.jump")
    if abs(found.top - current.top) > jump:
        return False
    top = max(current.top, found.top)
    bottom = min(current.bottom, found.bottom)
    if bottom - top < 0.05:
        return False
    ys = np.linspace(top, bottom, 8)
    c_l, c_r = _edges_at(current, ys)
    f_l, f_r = _edges_at(found, ys)
    center = np.abs((f_l + f_r) - (c_l + c_r)) / 2
    width = np.abs((f_r - f_l) - (c_r - c_l))
    # У капота сравниваем край напрямую: перцентиль по высоте не видит сдвиг только внизу.
    if float(center[-1]) > jump or float(width[-1]) > jump:
        return False
    return float(np.percentile(center, 75)) <= jump and float(np.percentile(width, 75)) <= jump


# Новое место принимаем, если оно продержалось столько секунд.
_HOLD_S = 0.6


def follow(
    current: Lane | None,
    held: Lane | None,
    found: Lane,
    since: float = 0.0,
    now: float | None = None,
) -> tuple[Lane, Lane | None, float]:
    """Обычный замер сразу становится областью.

    Скачок берём, только если то же место продержалось.
    До этого на экране остаётся прежняя область.
    """
    if now is None:
        now = time.monotonic()
    if stable(current, found):
        return found, None, 0.0
    if held is not None and stable(held, found):
        started = since or now
        if now - started >= _HOLD_S:
            return found, None, 0.0
        return (found if current is None else current), found, started
    return (found if current is None else current), found, now


def _to_hood(
    ys: np.ndarray, left_x: np.ndarray, right_x: np.ndarray, height: int, width: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Доводим ленту до низа кадра. Маска часто кончается выше капота, а капот всегда там."""
    near = float(height - 1)
    if float(ys[-1]) >= near - 0.5:
        return ys, left_x, right_x
    n = min(len(ys), max(4, len(ys) // 3))
    y0, y1 = float(ys[-n]), float(ys[-1])
    span = y1 - y0
    if span < 1:
        lo, hi = float(left_x[-1]), float(right_x[-1])
    else:
        t = (near - y0) / span
        lo = float(left_x[-n]) + (float(left_x[-1]) - float(left_x[-n])) * t
        hi = float(right_x[-n]) + (float(right_x[-1]) - float(right_x[-n])) * t
    if hi - lo < 1:
        lo, hi = float(left_x[-1]), float(right_x[-1])
    lo = min(max(lo, 0.0), float(width - 1))
    hi = min(max(hi, lo + 1.0), float(width - 1))
    return (
        np.concatenate([ys, [near]]),
        np.concatenate([left_x, [lo]]),
        np.concatenate([right_x, [hi]]),
    )


def _lane_from(
    ys: np.ndarray, left_x: np.ndarray, right_x: np.ndarray, height: int, width: int
) -> Lane:
    ys, left_x, right_x = _to_hood(ys, left_x, right_x, height, width)
    grid = np.linspace(float(ys[0]), float(ys[-1]), _GRID)
    edge_l = np.interp(grid, ys, left_x)
    edge_r = np.interp(grid, ys, right_x)
    edge_l, edge_r = _fit(edge_l, edge_r, width * 0.04)
    edge_l, edge_r = _keep_perspective(edge_l, edge_r)
    return Lane(
        top=float(grid[0] / height),
        bottom=float(grid[-1] / height),
        left=[float(x / width) for x in edge_l],
        right=[float(x / width) for x in edge_r],
    )


def _scale_cars(
    cars: tuple[tuple[float, float, float, float], ...] | list[tuple[float, float, float, float]],
    frame_shape: tuple[int, ...],
    mask_shape: tuple[int, ...],
) -> list[tuple[float, float, float, float]]:
    """Рамки из пикселей кадра в координаты маски."""
    if not cars:
        return []
    frame_h, frame_w = frame_shape[:2]
    mask_h, mask_w = mask_shape[:2]
    if frame_w <= 0 or frame_h <= 0:
        return []
    sx, sy = mask_w / frame_w, mask_h / frame_h
    return [(x1 * sx, y1 * sy, x2 * sx, y2 * sy) for x1, y1, x2, y2 in cars]


def _cars_as_road(
    road: np.ndarray,
    cars: tuple[tuple[float, float, float, float], ...] | list[tuple[float, float, float, float]],
) -> np.ndarray:
    """Машина, которая закрывает середину кадра, это дорога. Боковая машина дорогу не дорисовывает."""
    if not cars:
        return road
    height, width = road.shape
    center = width / 2
    painted = None
    for x1, y1, x2, y2 in cars:
        left = int(np.clip(round(min(x1, x2)), 0, width - 1))
        right = int(np.clip(round(max(x1, x2)), 0, width - 1))
        top = int(np.clip(round(min(y1, y2)), 0, height - 1))
        bottom = int(np.clip(round(max(y1, y2)), 0, height - 1))
        if right <= left or bottom <= top or not left <= center <= right:
            continue
        if painted is None:
            painted = road.copy()
        painted[top : bottom + 1, left : right + 1] = True
    return road if painted is None else painted


def _road_between(road: np.ndarray, y: int, lo: float, hi: float) -> bool:
    width = road.shape[1]
    a = int(np.clip(lo, 0, width - 1))
    b = int(np.clip(hi, 0, width - 1))
    return b > a and float(road[y, a : b + 1].mean()) >= cfg.get("lane.road_fraction")


def _green_end(
    road: np.ndarray, ys: np.ndarray, left: np.ndarray, right: np.ndarray
) -> tuple[float, float, float]:
    """Где между линиями кончается зелёное.

    Короткий провал проскакиваем и идём дальше по тем же краям.
    Останавливаемся, если зелёное так и не продолжилось.
    """
    height, width = road.shape
    n = max(4, len(ys) // 3)
    center = np.polyfit(ys[:n], (left[:n] + right[:n]) / 2, 1)
    gap = np.polyfit(ys[:n], right[:n] - left[:n], 1)
    min_gap, max_gap = width * 0.04, width * 0.7
    bridge = max(3, int(round(height * cfg.get("lane.bridge"))))
    end, tip_l, tip_r = float(ys[0]), float(left[0]), float(right[0])
    missed = 0
    for y in range(int(ys[0]) - 1, -1, -1):
        mid = float(np.polyval(center, y))
        wide = float(np.polyval(gap, y))
        if not min_gap <= wide <= max_gap:
            break
        lo, hi = mid - wide / 2, mid + wide / 2
        if hi < 0 or lo > width - 1:
            break
        if _road_between(road, y, lo, hi):
            end, tip_l, tip_r = float(y), lo, hi
            missed = 0
            continue
        missed += 1
        if missed > bridge:
            break
    return end, tip_l, tip_r


def _road_around_car(
    road: np.ndarray,
    cars: tuple[tuple[float, float, float, float], ...] | list[tuple[float, float, float, float]],
) -> np.ndarray:
    """Дыру от машины на уже видимом полу закрашиваем. Машина без пола вокруг полосой не становится."""
    if not cars:
        return road
    height, width = road.shape
    center = width / 2
    cleaned = None
    for x1, y1, x2, y2 in cars:
        left = int(np.clip(round(min(x1, x2)), 0, width - 1))
        right = int(np.clip(round(max(x1, x2)), 0, width - 1))
        top = int(np.clip(round(min(y1, y2)), 0, height - 1))
        bottom = int(np.clip(round(max(y1, y2)), 0, height - 1))
        if right <= left or bottom <= top or not left <= center <= right:
            continue
        if cleaned is None:
            cleaned = road.copy()
        for y in range(top, bottom + 1):
            outside = bool(road[y, :left].any() or road[y, right + 1 :].any())
            cleaned[y, left : right + 1] = outside
    return road if cleaned is None else cleaned


def _ribbon(
    lane: np.ndarray,
    road: np.ndarray,
    cars: tuple[tuple[float, float, float, float], ...]
    | list[tuple[float, float, float, float]] = (),
) -> Lane | None:
    """Лента по двум линиям. Одной линии или ни одной: трапеция по полу, не по машине."""
    found = _marked(lane, _cars_as_road(road, cars))
    return found if found is not None else _unmarked(_road_around_car(road, cars))


def _line_at(row: np.ndarray, x: float, slack: int) -> bool:
    i = int(round(x))
    return bool(row[max(0, i - slack) : min(row.size, i + slack + 1)].any())


def _marked(lane: np.ndarray, road: np.ndarray) -> Lane | None:
    """Асфальт между двумя линиями своей полосы.

    Идём от капота вверх, середина едет за парой линий, поворот не привязан к центру кадра.
    Стоп-линия дорогу не обрывает, дальний край ставим по концу зелёного.
    Оборвалась одна боковая линия: дальше область не рисуем.
    """
    height, width = lane.shape
    thick = cv2.dilate(lane.astype(np.uint8), np.ones((21, 1), np.uint8)).astype(bool)
    left = np.full(height, np.nan)
    right = np.full(height, np.nan)
    center = width / 2
    prev_gap: float | None = None
    anchor_l = anchor_r = center
    missed = 0
    one_side = False
    slack = max(2, int(width * 0.04))
    bridge = max(3, int(round(height * cfg.get("lane.bridge"))))
    for y in range(height - 1, int(height * 0.4), -1):
        pair = _nearest(thick[y], center)
        gap_ok = False
        if pair is not None:
            lo, hi = pair
            gap = hi - lo
            if prev_gap is None:
                gap_ok = width * 0.15 <= gap <= width * 0.55
            else:
                gap_ok = gap >= width * 0.04 and prev_gap * 0.55 <= gap <= prev_gap * 1.45
        if gap_ok:
            left[y], right[y] = lo, hi
            center = (lo + hi) / 2
            anchor_l, anchor_r = lo, hi
            prev_gap = gap
            missed = 0
            continue
        if prev_gap is None:
            continue
        left_on = _line_at(thick[y], anchor_l, slack)
        right_on = _line_at(thick[y], anchor_r, slack)
        if left_on != right_on:
            missed += 1
            if missed > bridge:
                one_side = True
                break
            continue
        if left_on:
            continue
        missed += 1
        if missed > bridge:
            break
    rows = np.flatnonzero(~np.isnan(left))
    if rows.size < 8:
        return None
    span = np.arange(int(rows[0]), int(rows[-1]) + 1)
    edge_l = np.interp(span, rows, left[rows])
    edge_r = np.interp(span, rows, right[rows])
    kept_y: list[float] = []
    kept_l: list[float] = []
    kept_r: list[float] = []
    for y, lo, hi in zip(span, edge_l, edge_r):
        if not _road_between(road, int(y), float(lo), float(hi)):
            continue
        kept_y.append(float(y))
        kept_l.append(float(lo))
        kept_r.append(float(hi))
    if len(kept_y) < 8 or kept_y[-1] - kept_y[0] < height * 0.045 or kept_y[-1] < height * 0.6:
        return None
    ys = np.array(kept_y)
    left_x = np.array(kept_l)
    right_x = np.array(kept_r)
    if not one_side:
        far, tip_l, tip_r = _green_end(road, ys, left_x, right_x)
        if far < ys[0]:
            ys = np.concatenate(([far], ys))
            left_x = np.concatenate(([tip_l], left_x))
            right_x = np.concatenate(([tip_r], right_x))
    return _lane_from(ys, left_x, right_x, height, width)


def _hood_road(road: np.ndarray) -> bool:
    """У капота по центру есть дорога. Боковой кусок зелёного своей полосой не становится."""
    height, width = road.shape
    half = max(1, int(width * cfg.get("lane.seed")))
    x = width // 2
    window = road[int(height * 0.6) :, max(0, x - half) : min(width, x + half + 1)]
    return window.size > 0 and float(window.mean()) >= 0.25


def _run_at(row: np.ndarray, x: int) -> tuple[float, float] | None:
    if not row[x]:
        return None
    left = np.flatnonzero(~row[:x])
    right = np.flatnonzero(~row[x + 1 :])
    lo = int(left[-1]) + 1 if left.size else 0
    hi = x + int(right[0]) if right.size else row.size - 1
    return float(lo), float(hi)


def _run_near(row: np.ndarray, x: float, slack: float) -> tuple[float, float] | None:
    i = int(np.clip(round(x), 0, row.size - 1))
    if row[i]:
        return _run_at(row, i)
    xs = np.flatnonzero(row)
    if xs.size == 0:
        return None
    j = int(xs[np.argmin(np.abs(xs.astype(float) - i))])
    if abs(j - i) > slack:
        return None
    return _run_at(row, j)


def _green_axis(road: np.ndarray) -> list[tuple[float, float, float]]:
    """Строки зелёного от капота вверх: высота, середина, ширина. Выше зелёного не идём."""
    height, width = road.shape
    step = max(2.0, width * 0.03)
    seed = width * float(cfg.get("lane.seed"))
    bridge = max(3, int(round(height * cfg.get("lane.bridge"))))
    far_limit = int(height * float(cfg.get("lane.floor_far")))
    center = width / 2
    max_jump = width * float(cfg.get("lane.max_width"))
    samples: list[tuple[float, float, float]] = []
    missed = 0
    for y in range(height - 1, far_limit - 1, -1):
        run = _run_near(road[y], center, seed if not samples else step)
        if run is None:
            if not samples:
                continue
            missed += 1
            if missed > bridge:
                break
            continue
        lo, hi = run
        new_c = (lo + hi) / 2
        if samples and abs(new_c - center) > max_jump:
            missed += 1
            if missed > bridge:
                break
            continue
        center = new_c
        samples.append((float(y), center, hi - lo))
        missed = 0
    return samples


def _unmarked(road: np.ndarray) -> Lane | None:
    """Нет двух линий: прямая трапеция по зелёному перед капотом.

    Середина и ширина берутся у капота и у дальнего края зелёного, бока прямые.
    Кривой контур по строкам не обводим. Выше зелёного трапецию не тянем.
    """
    height, width = road.shape
    if width < 2 or not _hood_road(road):
        return None
    samples = _green_axis(road)
    if len(samples) < 8 or samples[0][0] - samples[-1][0] < height * 0.045:
        return None
    quarter = max(3, len(samples) // 4)
    near, far = samples[:quarter], samples[-quarter:]
    near_c = float(np.median([item[1] for item in near]))
    far_c = float(np.median([item[1] for item in far]))
    near_g = float(np.median([item[2] for item in near]))
    far_g = float(np.median([item[2] for item in far]))
    near_w = min(near_g, width * float(cfg.get("lane.max_width")))
    far_cap = width * float(cfg.get("lane.far_width"))
    far_w = min(far_g, far_cap, near_w) if near_g > near_w else min(far_g, near_w)
    if near_w < width * 0.04 or far_w < width * 0.04:
        return None
    left, right = _keep_perspective(
        np.array([(far_c - far_w / 2) / width, (near_c - near_w / 2) / width]),
        np.array([(far_c + far_w / 2) / width, (near_c + near_w / 2) / width]),
    )
    return Lane(
        top=samples[-1][0] / height,
        bottom=samples[0][0] / height,
        left=[float(x) for x in left],
        right=[float(x) for x in right],
    )
