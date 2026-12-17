# BoT-SORT: id живёт через сдвиг и пропуск, пустой трек наружу не выходит.
# Запуск в образе детектора: python tests/test_tracker.py

import unittest

import numpy as np

from services.tracker import BotSort


def _frame() -> np.ndarray:
    return np.zeros((200, 200, 3), dtype=np.uint8)


def _box(x: float, y: float, conf: float = 0.9):
    return ("vehicle", conf, (x, y, x + 40, y + 40))


class BotSortTest(unittest.TestCase):
    def test_shift_keeps_id_and_network_box(self) -> None:
        tracker = BotSort()
        item = _box(10, 10)
        first = tracker.update(_frame(), [item])
        moved = _box(16, 12)
        second = tracker.update(_frame(), [moved])
        self.assertEqual(first[0][0], second[0][0])
        self.assertEqual(second[0][1:], moved)

    def test_a_new_box_waits_for_the_second_sight(self) -> None:
        tracker = BotSort()
        tracker.update(_frame(), [_box(10, 10)])
        second = tracker.update(_frame(), [_box(12, 12), _box(120, 120)])
        self.assertEqual(len(second), 1)
        third = tracker.update(_frame(), [_box(14, 14), _box(122, 122)])
        self.assertEqual(len({row[0] for row in third}), 2)

    def test_a_short_gap_keeps_id(self) -> None:
        tracker = BotSort()
        track_id = tracker.update(_frame(), [_box(10, 10)])[0][0]
        tracker.update(_frame(), [])
        tracker.update(_frame(), [])
        back = tracker.update(_frame(), [_box(18, 14)])
        self.assertEqual(back[0][0], track_id)

    def test_a_lost_track_is_not_published(self) -> None:
        tracker = BotSort()
        tracker.update(_frame(), [_box(10, 10)])
        self.assertEqual(tracker.update(_frame(), []), [])

    def test_a_weak_box_keeps_the_id(self) -> None:
        tracker = BotSort()
        track_id = tracker.update(_frame(), [_box(10, 10)])[0][0]
        weak = tracker.update(_frame(), [_box(14, 12, conf=0.15)])
        self.assertEqual(weak[0][0], track_id)
        self.assertAlmostEqual(weak[0][2], 0.15)

    def test_sessions_start_ids_over(self) -> None:
        one = BotSort().update(_frame(), [_box(10, 10)])[0][0]
        two = BotSort().update(_frame(), [_box(10, 10)])[0][0]
        self.assertEqual(one, two)


if __name__ == "__main__":
    unittest.main()
