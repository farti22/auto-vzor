# Рамки и подписи на JPEG перед отправкой в HLS.

from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from contracts.schemas import DetectionResult, Event

COLORS = {
    "person": (50, 210, 50),
    "vehicle": (50, 160, 255),
    "obstacle": (230, 60, 60),
}
LABELS = {
    "person": "Человек",
    "vehicle": "Машина",
    "obstacle": "Препятствие",
}
EVENT_TEXT = {
    "sudden_appearance": "Резко появился объект",
    "attention": "Объект в зоне внимания",
    "approaching": "Объект приближается",
    "collision_risk": "Риск столкновения!",
}

@lru_cache
def _font(size: int = 15) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default()


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> tuple[int, int]:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]


def compose(preview: bytes, result: DetectionResult, events: list[Event]) -> bytes:
    image = Image.open(BytesIO(preview)).convert("RGB")
    draw = ImageDraw.Draw(image)
    label_font = _font(15)
    event_font = _font(17)

    for detection in result.detections:
        color = COLORS.get(detection.cls, (200, 200, 200))
        box = (detection.bbox.x1, detection.bbox.y1, detection.bbox.x2, detection.bbox.y2)
        draw.rectangle(box, outline=color, width=3)
        caption = f"{LABELS.get(detection.cls, detection.cls)} #{detection.track_id}"
        tw, th = _text_size(draw, caption, label_font)
        pad = 4
        label_top = max(0, box[1] - th - pad * 2)
        draw.rectangle(
            (box[0], label_top, box[0] + tw + pad * 2, label_top + th + pad * 2),
            fill=color,
        )
        draw.text((box[0] + pad, label_top + pad), caption, fill=(0, 0, 0), font=label_font)

    top = 8
    for event in events[-2:]:
        text = EVENT_TEXT.get(event.type, event.message)
        tw, th = _text_size(draw, text, event_font)
        pad = 8
        bar_h = th + pad * 2
        draw.rectangle((8, top, image.width - 8, top + bar_h), fill=(198, 40, 40))
        draw.text((16, top + pad), text, fill=(255, 255, 255), font=event_font)
        top += bar_h + 6

    output = BytesIO()
    image.save(output, format="JPEG", quality=75)
    return output.getvalue()
