# Ход точки относительно полосы.
# Запуск: PYTHONPATH=. python contracts/tests/test_corridor.py

import unittest

from contracts.corridor import Lane, in_front, in_lane, in_outer_half, lane_pose, pose_risk

LANE = Lane(top=0.5, bottom=1.0, left=[0.28, 0.15], right=[0.72, 0.85])


class RiskVectorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lane = Lane(top=0.4, bottom=1.0, left=[0.4, 0.4], right=[0.6, 0.6])

    def _risk(self, x0: float, y0: float, x1: float, y1: float, lane: Lane | None = None):
        lane = self.lane if lane is None else lane
        before = lane_pose(lane, x0, y0)
        after = lane_pose(lane, x1, y1)
        assert before is not None and after is not None
        return pose_risk(lane, x1, y1, after[0] - before[0], after[1] - before[1])

    def test_pass_along_the_edge_points_along_it(self) -> None:
        risk = self._risk(0.2, 0.6, 0.2, 0.9)
        assert risk is not None
        self.assertGreater(risk.dy, 0)
        self.assertAlmostEqual(risk.dx, 0, places=3)
        self.assertLess(risk.degrees, 15)
        self.assertFalse(risk.hits)

    def test_drift_into_the_lane_points_inward(self) -> None:
        risk = self._risk(0.15, 0.8, 0.3, 0.8)
        assert risk is not None
        self.assertGreater(risk.dx, 0)
        self.assertGreater(risk.degrees, 70)
        self.assertTrue(risk.hits)

    def test_drift_away_points_outward(self) -> None:
        risk = self._risk(0.3, 0.8, 0.15, 0.8)
        assert risk is not None
        self.assertLess(risk.dx, 0)
        self.assertLess(risk.degrees, 15)
        self.assertFalse(risk.hits)

    def test_front_approach_points_down_into_the_lane(self) -> None:
        risk = self._risk(0.5, 0.15, 0.5, 0.32)
        assert risk is not None
        self.assertGreater(risk.dy, 0)
        self.assertGreater(risk.degrees, 70)
        self.assertTrue(risk.hits)

    def test_ahead_and_wider_than_the_lane_is_still_the_front(self) -> None:
        risk = self._risk(0.15, 0.15, 0.15, 0.32)
        assert risk is not None
        self.assertGreater(risk.degrees, 70)
        self.assertTrue(risk.hits)

    def test_front_keeps_the_foot_motion_when_the_edge_slides(self) -> None:
        risk = pose_risk(self.lane, 0.5, 0.3, 0.0, 0.0, 0.08)
        assert risk is not None
        self.assertGreater(risk.degrees, 70)
        self.assertTrue(risk.hits)

    def test_just_under_the_far_edge_is_still_ahead(self) -> None:
        risk = pose_risk(self.lane, 0.5, 0.44, 0.0, 0.0, 0.03)
        assert risk is not None
        self.assertGreater(risk.degrees, 70)
        self.assertTrue(risk.hits)
        self.assertTrue(in_front((400, 300, 600, 440), 1000, 1000, self.lane))
        self.assertFalse(in_front((400, 600, 600, 800), 1000, 1000, self.lane))

    def test_still_point_means_same_speed(self) -> None:
        risk = self._risk(0.2, 0.8, 0.2, 0.8)
        assert risk is not None
        self.assertEqual((risk.dx, risk.dy), (0.0, 0.0))
        self.assertEqual(risk.risk, 0)
        self.assertFalse(risk.hits)

    def test_point_rising_along_the_edge_overtakes_us(self) -> None:
        risk = self._risk(0.2, 0.9, 0.2, 0.6)
        assert risk is not None
        self.assertLess(risk.dy, 0)
        self.assertAlmostEqual(risk.dx, 0, places=3)
        self.assertLess(risk.degrees, 15)
        self.assertFalse(risk.hits)

    def test_slanted_edge_keeps_parallel_motion_green(self) -> None:
        lane = Lane(top=0.4, bottom=1.0, left=[0.5, 0.3], right=[0.7, 0.9])

        def x_at(y: float) -> float:
            left = 0.5 + (0.3 - 0.5) * (y - 0.4) / 0.6
            return left - 0.15

        risk = self._risk(x_at(0.55), 0.55, x_at(0.85), 0.85, lane)
        assert risk is not None
        self.assertLess(risk.dx, 0)
        self.assertGreater(risk.dy, 0)
        self.assertLess(risk.degrees, 15)
        self.assertFalse(risk.hits)

    def test_inside_along_the_lane_is_not_a_side_approach(self) -> None:
        risk = self._risk(0.5, 0.55, 0.5, 0.8)
        assert risk is not None
        self.assertGreater(risk.dy, 0)
        self.assertLess(risk.degrees, 15)
        self.assertTrue(risk.hits)

    def test_lane_shift_with_the_point_is_not_sideways(self) -> None:
        moved = Lane(top=0.4, bottom=1.0, left=[0.48, 0.48], right=[0.68, 0.68])
        before = lane_pose(self.lane, 0.2, 0.8)
        after = lane_pose(moved, 0.28, 0.8)
        assert before is not None and after is not None
        self.assertAlmostEqual(before[0], after[0], places=3)
        risk = pose_risk(moved, 0.28, 0.8, after[0] - before[0], after[1] - before[1])
        assert risk is not None
        self.assertAlmostEqual(risk.dx, 0, places=3)
        self.assertFalse(risk.hits)


class CorridorTest(unittest.TestCase):
    def test_foot_in_lane(self) -> None:
        self.assertTrue(in_lane((460, 700, 540, 900), 1000, 1000, LANE))
        self.assertFalse(in_lane((40, 750, 120, 850), 1000, 1000, LANE))
        self.assertFalse(in_lane((460, 200, 540, 400), 1000, 1000, LANE))

    def test_outer_half_is_the_side_of_the_lane(self) -> None:
        self.assertFalse(in_outer_half((460, 700, 540, 800), 1000, 1000, LANE))
        self.assertTrue(in_outer_half((660, 700, 740, 800), 1000, 1000, LANE))
        self.assertFalse(in_outer_half((40, 700, 120, 800), 1000, 1000, LANE))


if __name__ == "__main__":
    unittest.main()
