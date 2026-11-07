# Рамки и подписи на JPEG перед отправкой в HLS.

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from contracts.corridor import corridor_polygon, in_path
from contracts.schemas import CLASS_LABEL, DetectionResult, Event
from core.config import DEBUG

ICON_DIR = Path(__file__).resolve().parent.parent / "assets" / "icons"

COLORS = {
    "person": (50, 210, 50),
    "vehicle": (50, 160, 255),
    "obstacle": (230, 60, 60),
}
# Баннер тёмный полупрозрачный, уровень тревоги кодирует цветной знак.
BAR_COLOR = (30, 30, 30)
BAR_ALPHA = 70  # из 255, ~27% непрозрачности
BOTTOM_MARGIN = 56


@lru_cache
def _font(size: int = 15) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default()


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> tuple[int, int]:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]


@lru_cache
def _icon(event_type: str) -> Image.Image | None:
    """Готовый значок из assets (PNG из SVG). None, если файла нет."""
    path = ICON_DIR / f"{event_type}.png"
    if not path.is_file():
        return None
    return Image.open(path).convert("RGBA")


def _corridor_outline(draw: ImageDraw.ImageDraw, image: Image.Image) -> None:
    polygon = corridor_polygon(image.width, image.height)
    draw.line([*polygon, polygon[0]], fill=(255, 210, 0, 230), width=2)


def _foot_points(draw: ImageDraw.ImageDraw, image: Image.Image, result: DetectionResult) -> None:
    """Точка, по которой решается in_path: низ рамки по центру."""
    for detection in result.detections:
        box = (detection.bbox.x1, detection.bbox.y1, detection.bbox.x2, detection.bbox.y2)
        cx = (box[0] + box[2]) / 2
        foot = box[3]
        color = (80, 220, 80, 255) if in_path(box, image.width, image.height) else (230, 50, 50, 255)
        radius = 5
        draw.ellipse((cx - radius, foot - radius, cx + radius, foot + radius), fill=color)


def compose(preview: bytes, result: DetectionResult, events: list[Event]) -> bytes:
    image = Image.open(BytesIO(preview)).convert("RGBA")
    draw = ImageDraw.Draw(image)
    label_font = _font(15)
    event_font = _font(17)
    debug_font = _font(12)
    if DEBUG:
        _corridor_outline(draw, image)

    for detection in result.detections:
        color = COLORS.get(detection.cls, (200, 200, 200))
        box = (detection.bbox.x1, detection.bbox.y1, detection.bbox.x2, detection.bbox.y2)
        draw.rectangle(box, outline=color, width=3)
        caption = f"{CLASS_LABEL.get(detection.cls, detection.cls)} #{detection.track_id}"
        tw, th = _text_size(draw, caption, label_font)
        pad = 4
        label_top = max(0, box[1] - th - pad * 2)
        draw.rectangle(
            (box[0], label_top, box[0] + tw + pad * 2, label_top + th + pad * 2),
            fill=color,
        )
        draw.text((box[0] + pad, label_top + pad), caption, fill=(0, 0, 0), font=label_font)

    if DEBUG:
        _foot_points(draw, image, result)

    # Уведомления снизу по центру: полупрозрачный баннер, значок + текст + debug-строка.
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    bottom = image.height - BOTTOM_MARGIN
    layout = []
    for event in reversed(events[-2:]):
        text = event.message or event.type
        det = next((d for d in result.detections if d.track_id == event.track_id), None)
        cls_name = CLASS_LABEL.get(det.cls, str(det.cls)) if det is not None else "?"
        debug = f"#{event.track_id} {cls_name}"
        glyph = _icon(event.type)
        tw, th = _text_size(draw, text, event_font)
        dw, dh = _text_size(draw, debug, debug_font)
        pad = 10
        icon_h = 24
        gap = 8
        icon_w = glyph.width * icon_h // glyph.height if glyph is not None else 0
        bar_h = th + dh + pad * 2 + 4
        bar_w = icon_w + gap + max(tw, dw) + pad * 4
        x1 = (image.width - bar_w) / 2
        bottom -= bar_h
        odraw.rectangle((x1, bottom, x1 + bar_w, bottom + bar_h), fill=(*BAR_COLOR, BAR_ALPHA))
        layout.append((glyph, icon_w, icon_h, x1, bottom, bar_h, text, debug, th))
        bottom -= 6
    image = Image.alpha_composite(image, overlay)
    draw = ImageDraw.Draw(image)

    for glyph, icon_w, icon_h, x1, bottom, bar_h, text, debug, th in layout:
        pad = 10
        gap = 8
        text_x = x1 + pad * 2
        if glyph is not None:
            small = glyph.resize((icon_w, icon_h), Image.LANCZOS)
            image.paste(small, (round(text_x), round(bottom + (bar_h - icon_h) / 2)), small)
            text_x += icon_w + gap
        draw.text((text_x, bottom + pad), text, fill=(255, 255, 255), font=event_font)
        draw.text((text_x, bottom + pad + th + 4), debug, fill=(210, 210, 210), font=debug_font)

    output = BytesIO()
    image.convert("RGB").save(output, format="JPEG", quality=75)
    return output.getvalue()
