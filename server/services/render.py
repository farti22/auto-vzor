# Рамки и подписи на JPEG перед отправкой в HLS.
# Что рисовать, решают настройки debug.* (см. contracts/settings.py).

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from contracts.corridor import boundary_point, in_lane
from contracts.schemas import BBox, CLASS_LABEL, DetectionResult, Event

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


def _corridor_outline(
    draw: ImageDraw.ImageDraw,
    image: Image.Image,
    result: DetectionResult,
) -> None:
    lane = result.lane
    if lane is None or len(lane.left) < 2:
        return
    span = lane.bottom - lane.top
    count = len(lane.left)
    ys = [lane.top + span * i / (count - 1) for i in range(count)]
    polygon = [(lane.left[i] * image.width, ys[i] * image.height) for i in range(count)]
    polygon += [
        (lane.right[i] * image.width, ys[i] * image.height) for i in range(count - 1, -1, -1)
    ]
    draw.line([*polygon, polygon[0]], fill=(255, 210, 0, 230), width=2)


def _foot_points(draw: ImageDraw.ImageDraw, image: Image.Image, result: DetectionResult) -> None:
    """Точка, по которой решается in_lane: низ рамки по центру."""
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


def _risk_color(risk: float) -> tuple[int, int, int, int]:
    """0 вдоль полосы (зелёный), 1 в нашу сторону (красный)."""
    t = min(1.0, max(0.0, risk))
    return (
        int(80 + (230 - 80) * t),
        int(200 + (50 - 200) * t),
        int(80 + (50 - 80) * t),
        255,
    )


def _risk_lines(
    draw: ImageDraw.ImageDraw,
    image: Image.Image,
    result: DetectionResult,
    font: ImageFont.ImageFont,
) -> None:
    """Отрезок от низа рамки до границы полосы. Цвет показывает, сближается точка или нет."""
    lane = result.lane
    if lane is None or image.width <= 0 or image.height <= 0:
        return
    for detection in result.detections:
        x = (detection.bbox.x1 + detection.bbox.x2) / 2
        y = detection.bbox.y2
        end = boundary_point(lane, x / image.width, y / image.height)
        if end is None:
            continue
        x2, y2 = end[0] * image.width, end[1] * image.height
        if abs(x2 - x) + abs(y2 - y) < 2:
            continue
        level = detection.risk.risk if detection.risk is not None else 0.0
        color = _risk_color(level)
        draw.line((x, y, x2, y2), fill=color, width=3)
        radius = 4
        draw.ellipse((x2 - radius, y2 - radius, x2 + radius, y2 + radius), fill=color)
        if detection.risk is None:
            continue
        label = f"{detection.risk.degrees:.0f}°"
        label_x = x2 + 6 if x2 >= x else x2 - 28
        draw.text(
            (min(max(2, label_x), image.width - 36), max(2, y2 - 8)), label, fill=color, font=font
        )


def _blend_twinlite(image: Image.Image, payload: bytes) -> Image.Image:
    """Сырая маска TwinLiteNet+ (BGRA PNG) поверх кадра, полупрозрачная."""
    mask = Image.open(BytesIO(payload)).convert("RGBA")
    if mask.size != image.size:
        mask = mask.resize(image.size, Image.BILINEAR)
    return Image.alpha_composite(image, mask)


def _perf_lines(perf: dict) -> list[str]:
    """Строки поверх кадра: FPS, лаг от источника, этапы в мс."""
    return [
        (
            f"{perf.get('fps', 0):.1f} FPS  "
            f"lag {perf.get('lag_ms', 0):.0f}  "
            f"tracks {int(perf.get('tracks', 0))}"
        ),
        (
            f"yolo {perf.get('yolo_ms', 0):.0f}  "
            f"net {perf.get('net_ms', 0):.0f}  "
            f"an {perf.get('analyzer_ms', 0):.0f}  "
            f"draw {perf.get('draw_ms', 0):.0f}"
        ),
    ]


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
    show_risk: bool = False,
    show_perf: bool = False,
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
    debug_font = _font(12)
    perf_font = _font(22)
    event_font, event_debug_font, debug_bold, icon_h, banner_pad = _banner_style(image.width)
    top = 12
    if show_perf and perf:
        image, top = _draw_perf(image, perf_font, _perf_lines(perf))
        top += 8
        draw = ImageDraw.Draw(image)
    if show_lane:
        _corridor_outline(draw, image, result)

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
    if show_risk:
        _risk_lines(draw, image, result, debug_font)

    # Уведомления сверху по центру: полупрозрачный баннер, значок + текст + debug-строка.
    # Свежее ближе к верхнему краю.
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    y = top
    layout = []
    for event in reversed(events[-2:]):
        text = event.message or event.type
        det = next((d for d in result.detections if d.track_id == event.track_id), None)
        if det is None:
            percent, rest = "", f"#{event.track_id} ?"
        else:
            percent, rest = _tagged(det.cls, det.conf, event.track_id)
        glyph = _icon(event.type)
        tw, text_bottom = _span(draw, text, event_font)
        pw = _span(draw, percent, debug_bold)[0] if percent else 0
        dw, debug_bottom = _span(draw, rest, event_debug_font)
        dw += pw
        gap = max(8, banner_pad // 2)
        icon_w = glyph.width * icon_h // glyph.height if glyph is not None else 0
        bar_h = banner_pad + text_bottom + gap + debug_bottom + banner_pad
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
        line_y = y + banner_pad + th + gap
        cursor = text_x
        if percent:
            draw.text((cursor, line_y), percent, fill=(255, 255, 255), font=debug_bold)
            cursor += _span(draw, percent, debug_bold)[0]
        draw.text((cursor, line_y), rest, fill=(210, 210, 210), font=event_debug_font)

    output = BytesIO()
    image.convert("RGB").save(output, format="JPEG", quality=75)
    return output.getvalue()
