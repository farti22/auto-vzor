# Полоса по маске TwinLite. Две линии дают ленту между ними.
# Если линий нет, берём клин по зелёному перед капотом.
# Ближний край всегда низ кадра: капот от него не отрывается.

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

WEIGHTS = MODELS_DIR / "twinlitenetplus_large.pth"
_IMG = 640
# Сколько строк у левого и правого края.
_GRID = 24


class _Cfg:
    config = "large"


class LaneNet:
    def __init__(self) -> None:
        self._model: torch.nn.Module | None = None
        self._failed = False
        self._device = os.environ.get("YOLO_DEVICE", "cpu")

    def region(
        self, bgr: np.ndarray, want_mask: bool = False
    ) -> tuple[Lane | None, np.ndarray | None]:
        """Края полосы. Если нужна маска, она тоже в ответе (BGRA)."""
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
        return _ribbon(lane_m, road_m), mask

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
            "TwinLiteNet+ large на %s, потоков torch %s", self._device, torch.get_num_threads()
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
    return Lane(
        top=float(grid[0] / height),
        bottom=float(grid[-1] / height),
        left=[float(x / width) for x in edge_l],
        right=[float(x / width) for x in edge_r],
    )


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


def _ribbon(lane: np.ndarray, road: np.ndarray) -> Lane | None:
    """Лента по линиям. Если обеих нет, клин по зелёному."""
    found = _marked(lane, road)
    return found if found is not None else _unmarked(road)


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


def _run_at(row: np.ndarray, x: int) -> tuple[float, float] | None:
    if not row[x]:
        return None
    left = np.flatnonzero(~row[:x])
    right = np.flatnonzero(~row[x + 1 :])
    lo = int(left[-1]) + 1 if left.size else 0
    hi = x + int(right[0]) if right.size else row.size - 1
    return float(lo), float(hi)


def _run_near(row: np.ndarray, x: float, slack: float) -> tuple[float, float] | None:
    """Зелёный кусок вокруг x. Если x попал в короткий провал, берём ближайший."""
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


def _floor_cap(y: int, height: int, width: int, far_y: float, far_w: float, near_w: float) -> float:
    """Ширина клина: у капота одна полоса, к горизонту уже."""
    t = (y / height - far_y) / (1.0 - far_y)
    t = float(np.clip(t, 0.0, 1.0))
    return width * (far_w + (near_w - far_w) * t)


def _unmarked(road: np.ndarray) -> Lane | None:
    """Коридор по зелёному, когда линий нет.

    Узкое зелёное идём как края дороги.
    Шире одной полосы не растягиваем: клин перед капотом, к горизонту уже.
    """
    height, width = road.shape
    step = max(2.0, width * 0.03)
    center = width / 2
    far_y = cfg.get("lane.floor_far")
    near_w = cfg.get("lane.max_width")
    far_w = cfg.get("lane.far_width")
    seed = cfg.get("lane.seed")
    bridge = max(3, int(round(height * cfg.get("lane.bridge"))))
    floor_y = int(height * far_y)
    max_w = width * near_w
    ys: list[float] = []
    left_x: list[float] = []
    right_x: list[float] = []
    missed = 0
    for y in range(height - 1, -1, -1):
        run = _run_near(road[y], center, width * seed if not ys else step)
        if run is not None:
            lo, hi = run
            if hi - lo > max_w:
                if y < floor_y:
                    break
                cap = _floor_cap(y, height, width, far_y, far_w, near_w)
                mid = min(max(center, lo + cap / 2), hi - cap / 2)
                lo, hi = mid - cap / 2, mid + cap / 2
            if hi - lo >= width * 0.04:
                ys.append(float(y))
                left_x.append(lo)
                right_x.append(hi)
                center = (lo + hi) / 2
                missed = 0
                continue
        if not ys:
            continue
        missed += 1
        if missed > bridge:
            break
    if len(ys) < 8 or ys[0] - ys[-1] < height * 0.045 or ys[0] < height * 0.6:
        return None
    return _lane_from(
        np.array(ys[::-1]), np.array(left_x[::-1]), np.array(right_x[::-1]), height, width
    )
