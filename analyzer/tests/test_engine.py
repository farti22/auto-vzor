# Ближайшая машина в полосе и присутствие человека. Без YOLO и сети.
# Запуск: PYTHONPATH=analyzer:. python analyzer/tests/test_engine.py

import unittest

from contracts.corridor import Lane
from contracts.schemas import BBox, Detection, DetectionResult
from contracts.settings import DEFAULTS
from services import engine


def _det(track_id: int, cls: str, cx: float, y2: float, height: float) -> Detection:
    return Detection(
        track_id=track_id,
        cls=cls,
        conf=0.9,
        bbox=BBox(x1=cx - 40, y1=y2 - height, x2=cx + 40, y2=y2),
    )


LANE = Lane(top=0.5, bottom=1.0, left=[0.28, 0.15], right=[0.72, 0.85])
STRAIGHT = Lane(top=0.4, bottom=1.0, left=[0.4, 0.4], right=[0.6, 0.6])


def _frame(
    session: str,
    frame_id: int,
    timestamp: float,
    detections: list[Detection],
    lane: Lane = LANE,
) -> DetectionResult:
    return DetectionResult(
        session_id=session,
        frame_id=frame_id,
        timestamp=timestamp,
        model="test",
        frame_w=1000,
        frame_h=1000,
        detections=detections,
        corridor_ready=True,
        lane=lane,
    )


class TtcGateTest(unittest.TestCase):
    def setUp(self) -> None:
        engine._sessions.clear()

    def test_only_the_nearest_vehicle_keeps_sizes(self) -> None:
        for index in range(4):
            engine.analyze(
                _frame(
                    "pair",
                    index,
                    index * 0.1,
                    [
                        _det(1, "vehicle", 500, 800, 80),
                        _det(2, "vehicle", 500, 800, 160),
                        _det(3, "vehicle", 200, 800, 200),
                    ],
                    STRAIGHT,
                )
            )
        tracks = engine._sessions["pair"].tracks
        self.assertEqual(len(tracks[1].sizes), 0)
        self.assertGreater(len(tracks[2].sizes), 0)
        self.assertEqual(len(tracks[3].sizes), 0)

    def test_box_entering_from_the_right_is_in_the_lane(self) -> None:
        for index in range(4):
            engine.analyze(
                _frame("enter", index, index * 0.1, [_det(1, "vehicle", 620, 800, 100)], STRAIGHT)
            )
        self.assertGreater(len(engine._sessions["enter"].tracks[1].sizes), 0)

    def test_above_the_far_edge_is_not_a_target(self) -> None:
        engine.analyze(_frame("far", 0, 0.0, [_det(1, "vehicle", 500, 300, 40)], STRAIGHT))
        self.assertEqual(len(engine._sessions["far"].tracks[1].sizes), 0)


class LevelTest(unittest.TestCase):
    def setUp(self) -> None:
        engine._sessions.clear()

    def test_jump_to_the_level_tau_already_reached(self) -> None:
        track = engine._Track()
        track.sizes.extend((i * 0.1, 100) for i in range(5))
        result = _frame("jump", 1, 1.0, [])
        det = _det(1, "vehicle", 500, 800, 100)
        events = []
        for _ in range(DEFAULTS["analyzer.persist_k"]):
            event = engine._step(track, 1.0, result, det)
            if event:
                events.append(event)
        self.assertEqual(track.level, 3)
        self.assertEqual([event.type for event in events], ["collision_risk"])
        self.assertIn("Машина", events[0].message)

    def test_decay_drops_one_level(self) -> None:
        track = engine._Track()
        track.level = 2
        track.sizes.extend((i * 0.1, 100) for i in range(5))
        result = _frame("decay", 1, 1.0, [])
        det = _det(1, "vehicle", 500, 800, 100)
        for _ in range(DEFAULTS["analyzer.persist_k"] - 1):
            self.assertIsNone(engine._step(track, 10.0, result, det))
            self.assertEqual(track.level, 2)
        engine._step(track, 10.0, result, det)
        self.assertEqual(track.level, 1)

    def test_one_frame_outside_keeps_level(self) -> None:
        session = engine._sessions.setdefault("out", engine._Session())
        track = engine._Track()
        track.level = 2
        track.sizes.append((0.1, 100))
        session.tracks[1] = track
        persist_k = DEFAULTS["analyzer.persist_k"]
        for index in range(persist_k - 1):
            engine.analyze(
                _frame("out", index + 1, 1.0 + index * 0.1, [_det(1, "vehicle", 80, 850, 100)])
            )
            self.assertEqual(track.level, 2)
            self.assertEqual(len(track.sizes), 1)
        engine.analyze(
            _frame(
                "out", persist_k, 1.0 + (persist_k - 1) * 0.1, [_det(1, "vehicle", 80, 850, 100)]
            )
        )
        self.assertEqual(track.level, 1)
        self.assertEqual(len(track.sizes), 0)


class PresenceTest(unittest.TestCase):
    def setUp(self) -> None:
        engine._sessions.clear()

    def _feed(self, session: str, samples: list[tuple[str, float, float, float]]) -> list:
        events = []
        for index, (cls, cx, y2, height) in enumerate(samples):
            events.extend(
                engine.analyze(
                    _frame(session, index, index * 0.1, [_det(1, cls, cx, y2, height)], STRAIGHT)
                )
            )
        return events

    def test_person_in_the_lane_warns_once(self) -> None:
        events = self._feed("person", [("person", 500, 800, 180)] * DEFAULTS["analyzer.persist_k"])
        self.assertEqual([event.type for event in events], ["sudden_appearance"])
        self.assertEqual(events[0].message, "Человек на дороге")

    def test_one_obstacle_frame_is_silent(self) -> None:
        events = self._feed("flash", [("obstacle", 500, 800, 80)])
        self.assertEqual(events, [])

    def test_obstacle_gap_does_not_add_up(self) -> None:
        events = [
            *engine.analyze(_frame("blink", 0, 0.0, [_det(1, "obstacle", 500, 800, 80)], STRAIGHT)),
            *engine.analyze(_frame("blink", 1, 0.1, [], STRAIGHT)),
        ]
        for index in range(DEFAULTS["analyzer.persist_k"] - 1):
            events.extend(
                engine.analyze(
                    _frame(
                        "blink",
                        index + 2,
                        0.2 + index * 0.1,
                        [_det(1, "obstacle", 500, 800, 80)],
                        STRAIGHT,
                    )
                )
            )
        self.assertEqual(events, [])

    def test_obstacle_in_the_lane_warns_once(self) -> None:
        events = self._feed("box", [("obstacle", 500, 800, 80)] * DEFAULTS["analyzer.persist_k"])
        self.assertEqual([event.type for event in events], ["sudden_appearance"])
        self.assertEqual(events[0].message, "Препятствие в полосе")

    def test_person_beside_the_lane_is_silent(self) -> None:
        events = self._feed("side", [("person", 200, 800, 180)] * 3)
        self.assertEqual(events, [])

    def _close(self, session: str, frames: int, start: int = 0, t0: float = 0.0) -> list:
        events = []
        for step in range(frames):
            index = start + step
            cx = 730 - index * 8
            events.extend(
                engine.analyze(
                    _frame(
                        session,
                        index,
                        t0 + index * 0.1,
                        [_det(1, "vehicle", cx, 800, 100)],
                        STRAIGHT,
                    )
                )
            )
        return events

    def test_short_cut_in_is_silent(self) -> None:
        self.assertEqual(self._close("short", 4), [])

    def test_cut_in_gap_does_not_add_up(self) -> None:
        events = self._close("blink-cut", 4)
        events.extend(engine.analyze(_frame("blink-cut", 4, 0.4, [], STRAIGHT)))
        events.extend(self._close("blink-cut", 4, start=5, t0=0.0))
        self.assertEqual(events, [])

    def test_car_closing_from_the_side_lane_warns_once(self) -> None:
        events = self._close("cut", 10)
        self.assertEqual([event.type for event in events], ["encroaching"])
        self.assertIn("TLC", events[0].message)
        again = engine.analyze(
            _frame("cut", 10, 1.0, [_det(1, "vehicle", 730 - 10 * 8, 800, 100)], STRAIGHT)
        )
        self.assertEqual(again, [])

    def test_passing_a_car_in_its_lane_is_silent(self) -> None:
        events = []
        for index, half in enumerate(range(30, 99, 7)):
            det = _det(1, "vehicle", 700, 800, 100)
            det.bbox.x1 = 700 - half
            det.bbox.x2 = 700 + half
            events.extend(engine.analyze(_frame("pass", index, index * 0.1, [det], STRAIGHT)))
        self.assertEqual(events, [])

    def test_car_holding_the_side_lane_is_silent(self) -> None:
        events = []
        for index in range(4):
            events.extend(
                engine.analyze(
                    _frame(
                        "hold", index, index * 0.1, [_det(1, "vehicle", 700, 800, 100)], STRAIGHT
                    )
                )
            )
        self.assertEqual(events, [])

    def test_missing_track_is_forgotten(self) -> None:
        session = engine._sessions.setdefault("gone", engine._Session())
        session.tracks[7] = engine._Track()
        for index in range(engine._TRACK_MISS_MAX + 1):
            engine.analyze(_frame("gone", index, index * 0.1, []))
        self.assertNotIn(7, session.tracks)


if __name__ == "__main__":
    unittest.main()
