# Корзины времени: граница и перцентиль из накопленных счётчиков.
# Запуск: PYTHONPATH=. python contracts/tests/test_metrics.py

import unittest

from contracts.metrics import bucket_index, quantile


class BucketTest(unittest.TestCase):
    def test_edges_and_tail(self) -> None:
        self.assertEqual(bucket_index(5), 0)
        self.assertEqual(bucket_index(6), 1)
        self.assertEqual(bucket_index(2500), 8)
        self.assertEqual(bucket_index(2501), 9)

    def test_quantile_is_the_bucket_edge(self) -> None:
        counts = [0, 0, 0, 0, 10, 0, 0, 0, 0, 0]
        self.assertEqual(quantile(counts, 0.50), 100)
        self.assertEqual(quantile(counts, 0.95), 100)

    def test_empty_quantile_is_zero(self) -> None:
        self.assertEqual(quantile([0, 0, 0], 0.95), 0.0)


if __name__ == "__main__":
    unittest.main()
