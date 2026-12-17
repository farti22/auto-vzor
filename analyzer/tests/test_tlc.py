# TLC по боковому зазору в долях ширины полосы. Без детектора.
# Запуск: PYTHONPATH=analyzer:. python analyzer/tests/test_tlc.py

import unittest

from services.tlc import lane_tlc


class LaneTlcTest(unittest.TestCase):
    def test_closing_gap_is_the_time_left(self) -> None:
        samples = [(0.0, 0.45), (0.1, 0.30), (0.2, 0.20), (0.3, 0.10)]
        self.assertAlmostEqual(lane_tlc(samples), 0.1)

    def test_steady_gap_is_silent(self) -> None:
        samples = [(0.0, 0.3), (0.1, 0.3), (0.2, 0.3), (0.3, 0.3)]
        self.assertIsNone(lane_tlc(samples))

    def test_slow_closing_beyond_two_seconds_is_silent(self) -> None:
        samples = [(0.0, 0.50), (0.15, 0.495), (0.3, 0.49)]
        self.assertIsNone(lane_tlc(samples))


if __name__ == "__main__":
    unittest.main()
