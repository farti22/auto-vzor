# Дебаг-слой не должен ронять рендер. Нужны Pillow и переменные server.
# Запуск: PYTHONPATH=server:. python server/tests/test_render.py

import os
import unittest
from io import BytesIO

os.environ.setdefault("DETECTOR_URL", "http://detector:8000")
os.environ.setdefault("ANALYZER_URL", "http://analyzer:8000")

from PIL import Image

from contracts.corridor import Lane
from contracts.schemas import BBox, Detection, DetectionResult, Event
from services.render import compose


def _jpeg(width: int, height: int) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), (20, 20, 20)).save(buf, format="JPEG")
    return buf.getvalue()


def _png_rgba(width: int, height: int, color: tuple[int, int, int, int]) -> bytes:
    buf = BytesIO()
    Image.new("RGBA", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _result() -> DetectionResult:
    return DetectionResult(
        session_id="s",
        frame_id=1,
        timestamp=1.0,
        model="test",
        frame_w=200,
        frame_h=200,
        detections=[
            Detection(
                track_id=1,
                cls="person",
                conf=0.9,
                bbox=BBox(x1=80, y1=120, x2=120, y2=180),
            )
        ],
        corridor_ready=True,
        lane=Lane(top=0.5, bottom=1.0, left=[0.28, 0.15], right=[0.72, 0.85]),
    )


def _pixel(raw: bytes, xy: tuple[int, int]) -> tuple[int, int, int]:
    return Image.open(BytesIO(raw)).convert("RGB").getpixel(xy)


class RenderDebugTest(unittest.TestCase):
    def test_boxes_follow_the_smaller_preview(self) -> None:
        result = _result()
        result.frame_w = 400
        result.frame_h = 400
        result.detections[0].bbox = BBox(x1=160, y1=240, x2=240, y2=360)
        raw = compose(_jpeg(200, 200), result, [])
        # Левый край рамки после масштаба 1/2: x=80, середина по высоте y=150.
        pixel = _pixel(raw, (80, 150))
        self.assertGreater(pixel[1], 150)
        self.assertEqual(_pixel(raw, (40, 150)), (20, 20, 20))

    def test_lane_outline_is_drawn_when_enabled(self) -> None:
        raw = compose(_jpeg(200, 200), _result(), [], show_lane=True)
        # Верхний левый угол трапеции: (w/2 - 0.22w, h/2) = (56, 100)
        pixel = _pixel(raw, (56, 100))
        self.assertGreater(pixel[0], 180)
        self.assertGreater(pixel[1], 150)
        # Половинка TLC слева от верхнего края: x=20 при крае x=56.
        side = _pixel(raw, (20, 100))
        self.assertGreater(side[2], side[0] + 20)
        # Буфер перед дальним краем, середина кадра чуть выше y=100.
        ahead = _pixel(raw, (100, 90))
        self.assertGreater(ahead[0], ahead[1] + 15)
        self.assertGreater(ahead[2], ahead[1] + 15)

    def test_twinlite_mask_is_blended_when_enabled(self) -> None:
        mask = _png_rgba(200, 200, (60, 170, 60, 110))
        raw = compose(_jpeg(200, 200), _result(), [], show_twinlite=True, twinlite_img=mask)
        pixel = _pixel(raw, (10, 10))
        self.assertGreater(pixel[1], pixel[0] + 20)
        self.assertGreater(pixel[1], pixel[2] + 20)

    def test_disabled_layers_leave_background(self) -> None:
        mask = _png_rgba(200, 200, (60, 170, 60, 110))
        plain = compose(_jpeg(200, 200), _result(), [], show_boxes=False, twinlite_img=mask)
        self.assertEqual(_pixel(plain, (56, 100)), (20, 20, 20))
        self.assertEqual(_pixel(plain, (80, 120)), (20, 20, 20))
        self.assertEqual(_pixel(plain, (10, 10)), (20, 20, 20))

    def test_perf_hud_darkens_top_left(self) -> None:
        perf = {"fps": 9.5}
        raw = compose(
            _jpeg(200, 200),
            _result(),
            [],
            show_boxes=False,
            show_perf=True,
            perf=perf,
        )
        pixel = _pixel(raw, (14, 14))
        self.assertNotEqual(pixel, (20, 20, 20))
        self.assertLess(max(pixel), 40)

    def test_event_turns_the_box_orange(self) -> None:
        event = Event(
            session_id="s",
            frame_id=1,
            timestamp=1.0,
            type="attention",
            track_id=1,
            message="В зоне внимания",
        )
        raw = compose(_jpeg(200, 200), _result(), [event])
        pixel = _pixel(raw, (80, 150))
        self.assertGreater(pixel[0], 180)
        self.assertGreater(pixel[0], pixel[1])

    def test_client_banner_has_no_debug_line(self) -> None:
        event = Event(
            session_id="s",
            frame_id=1,
            timestamp=1.0,
            type="attention",
            track_id=1,
            message="В зоне внимания",
        )
        demo = compose(_jpeg(320, 240), _result(), [event], show_boxes=False, show_meta=True)
        client = compose(_jpeg(320, 240), _result(), [event], show_boxes=False, show_meta=False)
        client_img = Image.open(BytesIO(client)).convert("RGB")
        bright = [
            client_img.getpixel((x, y))
            for y in range(10, 140)
            for x in range(client_img.width // 2 - 40, client_img.width // 2 + 40)
        ]
        self.assertNotEqual(demo, client)
        self.assertTrue(any(max(pixel) > 180 for pixel in bright))

    def test_event_banner_sits_at_the_top(self) -> None:
        event = Event(
            session_id="s",
            frame_id=1,
            timestamp=1.0,
            type="attention",
            track_id=1,
            message="В зоне внимания",
        )
        raw = compose(_jpeg(320, 240), _result(), [event], show_boxes=False)
        image = Image.open(BytesIO(raw)).convert("RGB")
        center = image.width // 2
        top = [image.getpixel((center, y)) for y in range(10, 140)]
        bottom = [image.getpixel((center, y)) for y in range(200, 230)]
        self.assertTrue(any(max(pixel) > 180 for pixel in top))
        self.assertTrue(all(pixel == (20, 20, 20) for pixel in bottom))

    def test_perf_off_leaves_corner(self) -> None:
        raw = compose(_jpeg(200, 200), _result(), [], show_boxes=False, show_perf=False)
        self.assertEqual(_pixel(raw, (12, 12)), (20, 20, 20))


if __name__ == "__main__":
    unittest.main()
