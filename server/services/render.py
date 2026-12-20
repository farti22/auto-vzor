# Рамки и подписи на JPEG перед отправкой в HLS.
# У клиента на кадре только уведомления. Дебаг рисуется на демо.

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from contracts.corridor import AHEAD, SIDE, Lane, edges_at, in_lane
from contracts.schemas import CLASS_LABEL, BBox, DetectionResult, Event

ICON_DIR = Path(__file__).resolve().parent.parent / "assets" / "icons"

COLORS = {
    "person": (50, 210, 50),
    "vehicle": (50, 160, 255),
    "obstacle": (230, 60, 60),
}
# Рамка объекта, по которому есть событие. Цвет не от класса.
ALERT = (255, 140, 0)
# Баннер тёмный, уровень показывает цвет значка.
BAR_COLOR = (30, 30, 30)
BAR_ALPHA = 70  # из 255, ~27% непрозрачности


@lru_cache
def _font(size: int = 15, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/{name}", size)
    except OSError:
        return ImageFont.load_default()


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> tuple[int, int]:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]


def _span(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> tuple[int, int]:
    """Ширина текста и отступ до нижней границы букв."""
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3]


def _tagged(cls: str, conf: float, track_id: int) -> tuple[str, str]:
    name = CLASS_LABEL.get(cls, str(cls))
    return f"{conf:.0%}", f" | {name} #{track_id}"


def _banner_style(
    width: int,
) -> tuple[ImageFont.ImageFont, ImageFont.ImageFont, ImageFont.ImageFont, int, int]:
    """Шрифт уведомления, строка под ним, высота значка и отступ. От ширины кадра."""
    message = max(19, round(width * 0.023))
    debug = max(13, round(message * 0.55))
    return (
        _font(message),
        _font(debug),
        _font(debug, bold=True),
        round(message * 1.15),
        max(10, message // 5),
    )


@lru_cache
def _icon(event_type: str) -> Image.Image | None:
    """Готовый значок из assets (PNG из SVG). None, если файла нет."""
    path = ICON_DIR / f"{event_type}.png"
    if not path.is_file():
        return None
    return Image.open(path).convert("RGBA")


def _preview_result(result: DetectionResult, width: int, height: int) -> DetectionResult:
    """Рамки приходят в координатах исходного кадра, превью может быть меньше."""
    if result.frame_w <= 0 or result.frame_h <= 0 or width <= 0 or height <= 0:
        return result
    sx = width / result.frame_w
    sy = height / result.frame_h
    if abs(sx - 1) < 1e-3 and abs(sy - 1) < 1e-3:
        return result
    detections = []
    for det in result.detections:
        box = det.bbox
        detections.append(
            det.model_copy(
                update={
                    "bbox": BBox(
                        x1=box.x1 * sx,
                        y1=box.y1 * sy,
                        x2=box.x2 * sx,
                        y2=box.y2 * sy,
                    )
                }
            )
        )
    return result.model_copy(
        update={"detections": detections, "frame_w": float(width), "frame_h": float(height)}
    )


# Половинки TLC. Своя полоса остаётся жёлтым контуром поверх.
_SIDE_COLOR = (70, 180, 230, 90)
# Короткий кусок перед дальним краем: машины, которые лента ещё не захватила.
_AHEAD_COLOR = (190, 90, 230, 100)


def _rows(lane: Lane) -> list[tuple[float, float, float]]:
    span = lane.bottom - lane.top
    count = len(lane.left)
    return [(lane.top + span * i / (count - 1), lane.left[i], lane.right[i]) for i in range(count)]


def _half_polygon(
    rows: list[tuple[float, float, float]], width: int, height: int, side: str
) -> list[tuple[float, float]]:
    outer: list[tuple[float, float]] = []
    inner: list[tuple[float, float]] = []
    for y, left, right in rows:
        band = (right - left) * SIDE
        if side == "left":
            outer.append((max(0.0, left - band) * width, y * height))
            inner.append((left * width, y * height))
        else:
            inner.append((right * width, y * height))
            outer.append((min(1.0, right + band) * width, y * height))
    return outer + inner[::-1]


def _ahead_polygon(lane: Lane, width: int, height: int) -> list[tuple[float, float]] | None:
    y = max(0.0, lane.top - AHEAD)
    if y >= lane.top:
        return None
    left, right = edges_at(lane, y)
    if right - left < 0.02:
        return None
    return [
        (left * width, y * height),
        (right * width, y * height),
        (lane.right[0] * width, lane.top * height),
        (lane.left[0] * width, lane.top * height),
    ]


def _corridor_outline(image: Image.Image, result: DetectionResult) -> Image.Image:
    lane = result.lane
    if lane is None or len(lane.left) < 2 or len(lane.left) != len(lane.right):
        return image
    rows = _rows(lane)
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    for side in ("left", "right"):
        odraw.polygon(_half_polygon(rows, image.width, image.height, side), fill=_SIDE_COLOR)
    ahead = _ahead_polygon(lane, image.width, image.height)
    if ahead is not None:
        odraw.polygon(ahead, fill=_AHEAD_COLOR)
    image = Image.alpha_composite(image, overlay)
    draw = ImageDraw.Draw(image)
    polygon = [(left * image.width, y * image.height) for y, left, _right in rows]
    polygon += [(right * image.width, y * image.height) for y, _left, right in reversed(rows)]
    draw.line([*polygon, polygon[0]], fill=(255, 210, 0, 230), width=2)
    return image


def _foot_points(draw: ImageDraw.ImageDraw, image: Image.Image, result: DetectionResult) -> None:
    """Цвет точки: низ рамки входит в полосу. Сама точка рисуется по центру низа."""
    for detection in result.detections:
        box = (detection.bbox.x1, detection.bbox.y1, detection.bbox.x2, detection.bbox.y2)
        cx = (box[0] + box[2]) / 2
        foot = box[3]
        color = (
            (80, 220, 80, 255)
            if in_lane(box, image.width, image.height, result.lane)
            else (230, 50, 50, 255)
        )
        radius = 5
        draw.ellipse((cx - radius, foot - radius, cx + radius, foot + radius), fill=color)


def _blend_twinlite(image: Image.Image, payload: bytes) -> Image.Image:
    """Сырая маска TwinLiteNet+ (BGRA PNG) поверх кадра, полупрозрачная."""
    mask = Image.open(BytesIO(payload)).convert("RGBA")
    if mask.size != image.size:
        mask = mask.resize(image.size, Image.BILINEAR)
    return Image.alpha_composite(image, mask)


def _perf_lines(perf: dict) -> list[str]:
    """Строка поверх кадра: FPS. Время этапов смотрят в метриках."""
    return [f"{perf.get('fps', 0):.1f} FPS"]


def _draw_perf(
    image: Image.Image,
    font: ImageFont.ImageFont,
    lines: list[str],
) -> tuple[Image.Image, int]:
    """Полупрозрачная плашка сверху слева. Возвращает кадр и нижний край блока."""
    pad = 12
    gap = 4
    margin = 10
    probe = ImageDraw.Draw(image)
    sizes = [_text_size(probe, line, font) for line in lines]
    text_h = sum(h for _, h in sizes) + gap * (len(lines) - 1)
    bar_w = max(w for w, _ in sizes) + pad * 2
    bar_h = text_h + pad * 2
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.rectangle(
        (margin, margin, margin + bar_w, margin + bar_h),
        fill=(*BAR_COLOR, BAR_ALPHA + 40),
    )
    image = Image.alpha_composite(image, overlay)
    draw = ImageDraw.Draw(image)
    y = margin + pad
    for line, (_, h) in zip(lines, sizes):
        draw.text((margin + pad, y), line, fill=(240, 240, 240), font=font)
        y += h + gap
    return image, margin + bar_h


def compose(
    preview: bytes,
    result: DetectionResult,
    events: list[Event],
    *,
    show_boxes: bool = True,
    show_lane: bool = False,
    show_twinlite: bool = False,
    show_perf: bool = False,
    show_meta: bool = True,
    perf: dict | None = None,
    twinlite_img: bytes | None = None,
) -> bytes:
    image = Image.open(BytesIO(preview)).convert("RGBA")
    result = _preview_result(result, image.width, image.height)
    if show_twinlite and twinlite_img:
        image = _blend_twinlite(image, twinlite_img)
    draw = ImageDraw.Draw(image)
    label_font = _font(15)
    label_bold = _font(15, bold=True)
    perf_font = _font(22)
    event_font, event_debug_font, debug_bold, icon_h, banner_pad = _banner_style(image.width)
    top = 12
    if show_perf and perf:
        image, top = _draw_perf(image, perf_font, _perf_lines(perf))
        top += 8
        draw = ImageDraw.Draw(image)
    if show_lane:
        image = _corridor_outline(image, result)
        draw = ImageDraw.Draw(image)

    alert_tracks = {event.track_id for event in events}
    if show_boxes:
        for detection in result.detections:
            alert = detection.track_id in alert_tracks
            color = ALERT if alert else COLORS.get(detection.cls, (200, 200, 200))
            box = (detection.bbox.x1, detection.bbox.y1, detection.bbox.x2, detection.bbox.y2)
            draw.rectangle(box, outline=color, width=3 if alert else 2)
            percent, rest = _tagged(detection.cls, detection.conf, detection.track_id)
            pw, ph = _text_size(draw, percent, label_bold)
            rw, rh = _text_size(draw, rest, label_font)
            pad = 4
            label_top = max(0, box[1] - max(ph, rh) - pad * 2)
            draw.rectangle(
                (box[0], label_top, box[0] + pw + rw + pad * 2, label_top + max(ph, rh) + pad * 2),
                fill=color,
            )
            draw.text((box[0] + pad, label_top + pad), percent, fill=(0, 0, 0), font=label_bold)
            draw.text((box[0] + pad + pw, label_top + pad), rest, fill=(0, 0, 0), font=label_font)

    if show_lane:
        _foot_points(draw, image, result)

    # Уведомления сверху по центру: полупрозрачный баннер, значок и текст.
    # На демо под текстом ещё уверенность, класс и номер трека.
    # Свежее ближе к верхнему краю.
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    y = top
    layout = []
    for event in reversed(events[-2:]):
        text = event.message or event.type
        percent, rest = "", ""
        if show_meta:
            det = next((d for d in result.detections if d.track_id == event.track_id), None)
            if det is None:
                rest = f"#{event.track_id} ?"
            else:
                percent, rest = _tagged(det.cls, det.conf, event.track_id)
        glyph = _icon(event.type)
        tw, text_bottom = _span(draw, text, event_font)
        pw = _span(draw, percent, debug_bold)[0] if percent else 0
        dw, debug_bottom = _span(draw, rest, event_debug_font) if rest else (0, 0)
        dw += pw
        gap = max(8, banner_pad // 2)
        icon_w = glyph.width * icon_h // glyph.height if glyph is not None else 0
        bar_h = banner_pad + text_bottom + banner_pad
        if show_meta:
            bar_h += gap + debug_bottom
        bar_w = icon_w + gap + max(tw, dw) + banner_pad * 4
        x1 = (image.width - bar_w) / 2
        odraw.rectangle((x1, y, x1 + bar_w, y + bar_h), fill=(*BAR_COLOR, BAR_ALPHA))
        layout.append((glyph, icon_w, icon_h, x1, y, bar_h, text, percent, rest, text_bottom))
        y += bar_h + 6
    image = Image.alpha_composite(image, overlay)
    draw = ImageDraw.Draw(image)

    for glyph, icon_w, icon_h, x1, y, bar_h, text, percent, rest, th in layout:
        text_x = x1 + banner_pad * 2
        if glyph is not None:
            small = glyph.resize((icon_w, icon_h), Image.LANCZOS)
            image.paste(small, (round(text_x), round(y + (bar_h - icon_h) / 2)), small)
            text_x += icon_w + gap
        draw.text((text_x, y + banner_pad), text, fill=(255, 255, 255), font=event_font)
        if not show_meta:
            continue
        line_y = y + banner_pad + th + gap
        cursor = text_x
        if percent:
            draw.text((cursor, line_y), percent, fill=(255, 255, 255), font=debug_bold)
            cursor += _span(draw, percent, debug_bold)[0]
        draw.text((cursor, line_y), rest, fill=(210, 210, 210), font=event_debug_font)

    output = BytesIO()
    image.convert("RGB").save(output, format="JPEG", quality=75)
    return output.getvalue()
