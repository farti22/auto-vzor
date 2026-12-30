# Съём CPU и памяти своего процесса.
# Запуск: PYTHONPATH=. python contracts/tests/test_load.py

import os
import unittest

from contracts.load import _stat, cpu_percent, sample


class LoadTest(unittest.TestCase):
    def test_sample_sees_this_process(self) -> None:
        point = sample()
        self.assertGreater(point["ticks"], 0)
        self.assertGreater(point["rss_mb"], 1)

    def test_cpu_percent_one_core(self) -> None:
        clk = os.sysconf("SC_CLK_TCK")
        self.assertAlmostEqual(cpu_percent(0, clk, 1.0), 100.0)
        self.assertEqual(cpu_percent(10, 5, 1.0), 0.0)

    def test_stat_reads_parent(self) -> None:
        parsed = _stat(os.getpid())
        self.assertIsNotNone(parsed)
        ppid, ticks, rss_kb = parsed
        self.assertEqual(ppid, os.getppid())
        self.assertGreater(ticks, 0)
        self.assertGreater(rss_kb, 0)


if __name__ == "__main__":
    unittest.main()
