# Своя полоса: низ рамки пересекает края. Половинка слева и справа даёт зазор.
# Запуск: PYTHONPATH=. python contracts/tests/test_corridor.py

import unittest

from contracts.corridor import Lane, in_lane, side_gap

LANE = Lane(top=0.5, bottom=1.0, left=[0.28, 0.15], right=[0.72, 0.85])
STRAIGHT = Lane(top=0.4, bottom=1.0, left=[0.4, 0.4], right=[0.6, 0.6])


class InLaneTest(unittest.TestCase):
    def test_foot_between_the_edges(self) -> None:
        self.assertTrue(in_lane((460, 700, 540, 900), 1000, 1000, LANE))
        self.assertFalse(in_lane((40, 750, 120, 850), 1000, 1000, LANE))

    def test_above_the_far_edge_is_outside(self) -> None:
        self.assertFalse(in_lane((460, 200, 540, 400), 1000, 1000, LANE))

    def test_buffer_in_front_still_counts(self) -> None:
        self.assertTrue(in_lane((460, 200, 540, 460), 1000, 1000, LANE))
        self.assertIsNone(side_gap((200, 200, 280, 460), 1000, 1000, LANE))

    def test_slanted_edges_follow_the_height(self) -> None:
        self.assertTrue(in_lane((200, 700, 280, 900), 1000, 1000, LANE))
        self.assertFalse(in_lane((40, 400, 120, 550), 1000, 1000, LANE))

    def test_box_enters_before_its_center(self) -> None:
        self.assertTrue(in_lane((560, 600, 700, 900), 1000, 1000, STRAIGHT))
        self.assertFalse(in_lane((640, 600, 760, 900), 1000, 1000, STRAIGHT))

    def test_side_lane_has_a_gap_until_the_box_enters(self) -> None:
        # Центр на 0.70, ширина полосы 0.2: зазор 0.5. Ближний край был бы 0.2.
        self.assertAlmostEqual(side_gap((640, 600, 760, 900), 1000, 1000, STRAIGHT), 0.5)
        grown = side_gap((680, 600, 720, 900), 1000, 1000, STRAIGHT)
        self.assertAlmostEqual(side_gap((640, 600, 760, 900), 1000, 1000, STRAIGHT), grown)
        self.assertIsNone(side_gap((560, 600, 700, 900), 1000, 1000, STRAIGHT))
        self.assertIsNone(side_gap((750, 600, 830, 900), 1000, 1000, STRAIGHT))


if __name__ == "__main__":
    unittest.main()
