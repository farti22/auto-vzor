# Классы кадра: знак и животное не человек и не препятствие.
# Запуск: PYTHONPATH=detector:. python detector/tests/test_yolo.py

import unittest

from services.yolo import map_class


class MapClassTest(unittest.TestCase):
    def test_sign_and_animal_are_dropped(self) -> None:
        self.assertIsNone(map_class("stop sign"))
        self.assertIsNone(map_class("parking meter"))
        self.assertIsNone(map_class("dog"))
        self.assertIsNone(map_class("cow"))
        self.assertIsNone(map_class("hot dog"))

    def test_person_and_vehicle_stay(self) -> None:
        self.assertEqual(map_class("person"), "person")
        self.assertEqual(map_class("car"), "vehicle")
        self.assertEqual(map_class("bicycle"), "vehicle")


if __name__ == "__main__":
    unittest.main()
