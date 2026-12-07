# Сценарии машины уровней и ситуаций. Без YOLO и сети.
# Запуск: PYTHONPATH=analyzer:. python analyzer/tests/test_engine.py

import unittest

from contracts.corridor import Lane, PointRisk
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


def _outside(hits: bool) -> Detection:
    det = _det(1, "vehicle", 80, 850, 100)
    det.risk = PointRisk(
        dx=-0.04, dy=0.0, degrees=90 if hits else 0, risk=1 if hits else 0, hits=hits
    )
    return det


def _frame(
    session: str, frame_id: int, timestamp: float, detections: list[Detection]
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
        lane=LANE,
    )


class TtcGateTest(unittest.TestCase):
    def setUp(self) -> None:
        engine._sessions.clear()

    def test_only_vector_into_lane_keeps_sizes(self) -> None:
        for index in range(4):
            engine.analyze(_frame("side", index, index * 0.1, [_outside(True)]))
            engine.analyze(_frame("pass", index, index * 0.1, [_outside(False)]))
        self.assertGreater(len(engine._sessions["side"].tracks[1].sizes), 0)
        self.assertEqual(len(engine._sessions["pass"].tracks[1].sizes), 0)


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
            _frame("out", persist_k, 1.0 + (persist_k - 1) * 0.1, [_det(1, "vehicle", 80, 850, 100)])
        )
        self.assertEqual(track.level, 1)
        self.assertEqual(len(track.sizes), 0)


class SituationTest(unittest.TestCase):
    def setUp(self) -> None:
        engine._sessions.clear()

    def _feed(self, session: str, samples: list[tuple[float, str, float, float, float]]) -> list:
        events = []
        for index, (timestamp, cls, cx, y2, height) in enumerate(samples):
            events.extend(
                engine.analyze(_frame(session, index, timestamp, [_det(1, cls, cx, y2, height)]))
            )
        return events

    def test_person_appearing_close(self) -> None:
        events = self._feed(
            "person", [(0.0, "person", 500, 800, 180), (0.1, "person", 500, 810, 190)]
        )
        self.assertEqual([event.type for event in events], ["sudden_appearance"])
        self.assertEqual(events[0].message, "Человек на дороге")

    def test_lead_vehicle_is_not_a_cut_in(self) -> None:
        events = self._feed(
            "lead", [(0.0, "vehicle", 500, 800, 120), (0.1, "vehicle", 500, 810, 130)]
        )
        self.assertEqual(events, [])

    def test_person_approaching_from_far_is_not_sudden(self) -> None:
        samples = [(i * 0.1, "person", 500, 550, 40) for i in range(3)]
        samples += [(0.4, "person", 500, 800, 160), (0.5, "person", 500, 820, 180)]
        events = self._feed("far", samples)
        self.assertFalse(any(event.type == "sudden_appearance" for event in events))

    def test_vehicle_cut_in(self) -> None:
        samples = [(i * 0.1, "vehicle", 80, 850, 100) for i in range(3)]
        samples += [(0.4, "vehicle", 450, 850, 110), (0.5, "vehicle", 470, 860, 120)]
        events = self._feed("cut", samples)
        kinds = [event.type for event in events]
        self.assertIn("sudden_appearance", kinds)
        self.assertNotIn("drift", kinds)
        sudden = next(event for event in events if event.type == "sudden_appearance")
        self.assertEqual(sudden.message, "Машина вклинилась в полосу")

    def test_drift_toward_roadside_vehicle(self) -> None:
        samples = [(i * 0.1, "vehicle", 160, 850, 100) for i in range(3)]
        samples += [(0.4, "vehicle", 230, 860, 112), (0.5, "vehicle", 250, 870, 124)]
        events = self._feed("drift", samples)
        self.assertEqual([event.type for event in events], ["drift"])
        self.assertEqual(events[0].message, "Съезд к препятствию")

    def test_lead_vehicle_closing_is_not_a_drift(self) -> None:
        samples = [(i * 0.1, "vehicle", 500, 420, 80) for i in range(4)]
        samples += [(0.5, "vehicle", 500, 780, 140), (0.6, "vehicle", 490, 820, 180)]
        events = self._feed("front", samples)
        self.assertFalse(any(event.type == "drift" for event in events))

    def test_vehicle_closing_from_the_lane_edge(self) -> None:
        events = self._feed(
            "edge",
            [(0.0, "vehicle", 700, 850, 100), (0.1, "vehicle", 710, 870, 130)],
        )
        kinds = [event.type for event in events]
        self.assertEqual(kinds, ["sudden_appearance"])
        self.assertEqual(events[0].message, "Машина вклинилась в полосу")

    def test_vehicle_closing_in_the_middle_is_not_a_cut_in(self) -> None:
        events = self._feed(
            "middle",
            [(0.0, "vehicle", 500, 850, 100), (0.1, "vehicle", 500, 870, 130)],
        )
        self.assertFalse(any(event.type == "sudden_appearance" for event in events))

    def test_growth_at_the_edge_is_not_a_hard_brake(self) -> None:
        heights = [100, 100, 100, 100, 140, 170, 200, 240]
        samples = [
            (i * 0.1, "vehicle", 700, 700 + height, height) for i, height in enumerate(heights)
        ]
        events = self._feed("edge-brake", samples)
        kinds = [event.type for event in events]
        self.assertIn("sudden_appearance", kinds)
        self.assertNotIn("hard_brake", kinds)

    def test_hard_brake(self) -> None:
        heights = [100, 100, 100, 100, 140, 170, 200, 240]
        samples = [
            (i * 0.1, "vehicle", 500, 700 + height, height) for i, height in enumerate(heights)
        ]
        events = self._feed("brake", samples)
        brakes = [event for event in events if event.type == "hard_brake"]
        self.assertEqual(len(brakes), 1)
        self.assertIn("резко тормозит", brakes[0].message)

    def test_missing_track_is_forgotten(self) -> None:
        session = engine._sessions.setdefault("gone", engine._Session())
        session.tracks[7] = engine._Track()
        for index in range(engine._TRACK_MISS_MAX + 1):
            engine.analyze(_frame("gone", index, index * 0.1, []))
        self.assertNotIn(7, session.tracks)


if __name__ == "__main__":
    unittest.main()
