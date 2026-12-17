# Лента полосы: линии, зелёный пол, дальний край.
# Запуск: PYTHONPATH=detector:. python detector/tests/test_lane.py

import unittest

import numpy as np

from contracts.corridor import Lane
from services.corridor_calib import _GRID, _fit, _keep_perspective, _ribbon, follow


def _band(shift: float = 0.0, top: float = 0.4, bottom: float = 1.0) -> Lane:
    return Lane(top=top, bottom=bottom, left=[0.4 + shift] * 2, right=[0.6 + shift] * 2)


class FollowTest(unittest.TestCase):
    def test_measurement_replaces_the_region(self) -> None:
        lane, held, times = follow(_band(), None, _band(0.04))
        self.assertEqual(lane.left, [0.44, 0.44])
        self.assertIsNone(held)
        self.assertEqual(times, 0)

    def test_one_jump_is_kept_aside(self) -> None:
        lane, held, since = follow(_band(), None, _band(0.25), now=1.0)
        self.assertEqual(lane.left, [0.4, 0.4])
        self.assertEqual(held.left, [0.65, 0.65])
        self.assertEqual(since, 1.0)

    def test_repeated_jump_is_accepted_whole(self) -> None:
        lane, held, since = _band(), None, 0.0
        for step in range(4):
            lane, held, since = follow(lane, held, _band(0.25), since, now=1.0 + step * 0.2)
        self.assertEqual(lane.left, [0.65, 0.65])
        self.assertIsNone(held)

    def test_two_different_jumps_do_not_land(self) -> None:
        lane, held, since = follow(_band(), None, _band(0.25), now=1.0)
        lane, held, since = follow(lane, held, _band(-0.25), since, now=1.2)
        self.assertEqual(lane.left, [0.4, 0.4])
        self.assertAlmostEqual(held.left[0], 0.15)
        self.assertEqual(since, 1.2)

    def test_width_jump_is_kept_aside(self) -> None:
        wide = Lane(top=0.4, bottom=1.0, left=[0.2, 0.2], right=[0.8, 0.8])
        lane, _held, _times = follow(_band(), None, wide)
        self.assertEqual(lane.left, [0.4, 0.4])

    def test_small_top_move_is_applied(self) -> None:
        lane, held, _since = follow(_band(), None, _band(top=0.36), now=1.0)
        self.assertAlmostEqual(lane.top, 0.36)
        self.assertIsNone(held)

    def test_top_jump_is_kept_aside(self) -> None:
        lane, held, since = follow(_band(), None, _band(top=0.2), now=1.0)
        self.assertAlmostEqual(lane.top, 0.4)
        self.assertIsNotNone(held)
        self.assertEqual(since, 1.0)

    def test_hood_shift_is_kept_aside(self) -> None:
        bent = Lane(top=0.4, bottom=1.0, left=[0.4, 0.2], right=[0.6, 0.4])
        lane, held, _since = follow(_band(), None, bent, now=1.0)
        self.assertEqual(lane.left, [0.4, 0.4])
        self.assertIsNotNone(held)


class RibbonTest(unittest.TestCase):
    def test_vertical_pair_becomes_edges(self) -> None:
        height, width = 100, 100
        lane = np.zeros((height, width), dtype=bool)
        road = np.zeros((height, width), dtype=bool)
        for y in range(40, 100):
            lane[y, 30] = True
            lane[y, 70] = True
            road[y, 31:70] = True
        found = _ribbon(lane, road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertAlmostEqual(found.top, 0.40, delta=0.02)
        self.assertAlmostEqual(found.bottom, 0.99, delta=0.02)
        self.assertTrue(all(0.25 < x < 0.35 for x in found.left))
        self.assertTrue(all(0.65 < x < 0.75 for x in found.right))
        self.assertEqual(len(found.left), _GRID)

    def test_near_edge_stays_on_the_hood(self) -> None:
        height, width = 100, 100
        lane = np.zeros((height, width), dtype=bool)
        road = np.zeros((height, width), dtype=bool)
        for y in range(55, 85):
            lane[y, 30] = True
            lane[y, 70] = True
            road[y, 31:70] = True
        found = _ribbon(lane, road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertAlmostEqual(found.bottom, 0.99, delta=0.02)
        self.assertTrue(all(0.25 < x < 0.35 for x in found.left))
        self.assertTrue(all(0.65 < x < 0.75 for x in found.right))

    def test_both_top_corners_cannot_flare(self) -> None:
        left = np.array([10.0, 30.0])
        right = np.array([90.0, 70.0])
        got_l, got_r = _keep_perspective(left, right)
        self.assertAlmostEqual(got_l[0], 30.0)
        self.assertAlmostEqual(got_r[0], 70.0)

    def test_a_turn_may_open_one_side(self) -> None:
        left = np.array([10.0, 30.0])
        right = np.array([50.0, 70.0])
        got_l, got_r = _keep_perspective(left, right)
        self.assertAlmostEqual(got_l[0], 10.0)
        self.assertAlmostEqual(got_r[0], 50.0)

    def test_the_smaller_flare_is_removed_from_both_sides(self) -> None:
        left = np.array([20.0, 30.0])
        right = np.array([85.0, 70.0])
        got_l, got_r = _keep_perspective(left, right)
        self.assertAlmostEqual(got_l[0], 30.0)
        self.assertAlmostEqual(got_r[0], 75.0)

    def test_kink_does_not_survive_the_fit(self) -> None:
        left = np.full(24, 30.0)
        right = np.full(24, 70.0)
        left[10:14] = 48
        got_l, got_r = _fit(left, right, 4)
        self.assertLess(float(got_l.max() - got_l.min()), 8)
        self.assertTrue(np.all(got_l < 42))
        self.assertTrue(np.all(got_r > 55))

    def test_no_road_gives_no_lane(self) -> None:
        blank = np.zeros((100, 100), dtype=bool)
        self.assertIsNone(_ribbon(blank, blank))

    def test_lines_win_over_a_wide_green(self) -> None:
        height, width = 100, 100
        lane = np.zeros((height, width), dtype=bool)
        road = np.ones((height, width), dtype=bool)
        for y in range(40, 100):
            lane[y, 30] = True
            lane[y, 70] = True
        found = _ribbon(lane, road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertTrue(all(0.25 < x < 0.35 for x in found.left))
        self.assertTrue(all(0.65 < x < 0.75 for x in found.right))

    def test_narrow_green_is_a_centered_trapezoid(self) -> None:
        road = np.zeros((100, 100), dtype=bool)
        road[30:100, 40:60] = True
        found = _ribbon(np.zeros_like(road), road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(len(found.left), 2)
        self.assertAlmostEqual(found.top, 0.45, delta=0.02)
        self.assertTrue(all(0.36 < x < 0.44 for x in found.left))
        self.assertTrue(all(0.56 < x < 0.64 for x in found.right))

    def test_trapezoid_stops_at_the_green(self) -> None:
        road = np.zeros((100, 100), dtype=bool)
        road[70:100, 30:70] = True
        found = _ribbon(np.zeros_like(road), road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertAlmostEqual(found.top, 0.70, delta=0.03)
        self.assertGreater(found.top, 0.45)
        self.assertTrue(all(0.26 < x < 0.74 for x in (*found.left, *found.right)))

    def test_one_line_is_a_trapezoid(self) -> None:
        lane = np.zeros((100, 100), dtype=bool)
        road = np.ones((100, 100), dtype=bool)
        lane[40:100, 30] = True
        found = _ribbon(lane, road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(len(found.left), 2)
        self.assertAlmostEqual((found.left[-1] + found.right[-1]) / 2, 0.5, delta=0.02)

    def test_crooked_green_stays_a_trapezoid(self) -> None:
        road = np.zeros((100, 100), dtype=bool)
        for y in range(60, 100):
            shift = (y - 60) // 2
            road[y, 20 + shift : 55 + shift] = True
        found = _ribbon(np.zeros_like(road), road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(len(found.left), 2)
        self.assertAlmostEqual(found.top, 0.60, delta=0.03)
        far = (found.left[0] + found.right[0]) / 2
        near = (found.left[-1] + found.right[-1]) / 2
        self.assertLess(far, near)
        self.assertGreater(far, 0.30)
        self.assertLess(near, 0.65)

    def test_wide_green_stays_a_short_wedge(self) -> None:
        found = _ribbon(np.zeros((100, 100), dtype=bool), np.ones((100, 100), dtype=bool))
        self.assertIsNotNone(found)
        assert found is not None
        near = found.right[-1] - found.left[-1]
        far = found.right[0] - found.left[0]
        self.assertGreater(found.top, 0.40)
        self.assertLess(near, 0.62)
        self.assertLess(far, near)
        self.assertLess(far, 0.25)
        self.assertGreater(found.left[-1], 0.15)
        self.assertLess(found.right[-1], 0.85)
        self.assertLess(abs((found.left[-1] + found.right[-1]) / 2 - 0.5), 0.08)

    def test_green_aside_is_not_ours(self) -> None:
        road = np.zeros((100, 100), dtype=bool)
        road[:, 80:] = True
        self.assertIsNone(_ribbon(np.zeros_like(road), road))

    def test_green_far_from_the_hood_is_ignored(self) -> None:
        road = np.zeros((100, 100), dtype=bool)
        road[:50, 40:60] = True
        self.assertIsNone(_ribbon(np.zeros_like(road), road))

    def test_top_is_the_open_green_end_past_the_lines(self) -> None:
        height, width = 100, 100
        lane = np.zeros((height, width), dtype=bool)
        road = np.zeros((height, width), dtype=bool)
        for y in range(55, 100):
            lane[y, 30] = True
            lane[y, 70] = True
        road[30:100, 31:70] = True
        found = _ribbon(lane, road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertAlmostEqual(found.top, 0.30, delta=0.02)
        self.assertTrue(all(0.25 < x < 0.35 for x in found.left))
        self.assertTrue(all(0.65 < x < 0.75 for x in found.right))

    def test_cross_stripe_does_not_end_the_road(self) -> None:
        height, width = 100, 100
        lane = np.zeros((height, width), dtype=bool)
        road = np.zeros((height, width), dtype=bool)
        for y in range(60, 100):
            lane[y, 30] = True
            lane[y, 70] = True
        lane[51, 20:80] = True
        road[30:100, 31:70] = True
        road[48:53, 31:70] = False
        found = _ribbon(lane, road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertAlmostEqual(found.top, 0.30, delta=0.02)

    def test_gap_in_one_line_ends_the_region(self) -> None:
        lane = np.zeros((100, 100), dtype=bool)
        road = np.zeros((100, 100), dtype=bool)
        for y in range(40, 100):
            lane[y, 70] = True
            road[y, 31:70] = True
        for y in list(range(40, 50)) + list(range(80, 100)):
            lane[y, 30] = True
        found = _ribbon(lane, road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertGreater(found.top, 0.65)

    def test_red_past_green_does_not_extend_the_top(self) -> None:
        height, width = 100, 100
        lane = np.zeros((height, width), dtype=bool)
        road = np.zeros((height, width), dtype=bool)
        for y in range(30, 100):
            lane[y, 30] = True
            lane[y, 70] = True
        road[50:100, 31:70] = True
        found = _ribbon(lane, road)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertAlmostEqual(found.top, 0.50, delta=0.02)


    def test_car_without_a_road_is_not_the_lane(self) -> None:
        blank = np.zeros((100, 100), dtype=bool)
        self.assertIsNone(_ribbon(blank, blank, [(34, 40, 70, 98)]))

    def test_floor_around_the_car_stays_wider_than_the_car(self) -> None:
        road = np.ones((100, 100), dtype=bool)
        road[50:95, 30:70] = False
        found = _ribbon(np.zeros_like(road), road, [(30, 50, 70, 95)])
        self.assertIsNotNone(found)
        assert found is not None
        self.assertGreater(found.right[-1] - found.left[-1], 0.45)

    def test_car_in_front_does_not_erase_the_lane(self) -> None:
        lane = np.zeros((100, 100), dtype=bool)
        road = np.zeros((100, 100), dtype=bool)
        for y in range(40, 100):
            lane[y, 30] = True
            lane[y, 70] = True
        self.assertIsNone(_ribbon(lane, road))
        found = _ribbon(lane, road, [(34, 50, 66, 98)])
        self.assertIsNotNone(found)
        assert found is not None
        self.assertTrue(all(0.25 < x < 0.35 for x in found.left))
        self.assertTrue(all(0.65 < x < 0.75 for x in found.right))


if __name__ == "__main__":
    unittest.main()
