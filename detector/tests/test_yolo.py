# Классы кадра: фон дороги отбрасывается, животные считаются препятствием.
# Запуск: PYTHONPATH=detector:. python detector/tests/test_yolo.py

import unittest

from services.yolo import map_class


class MapClassTest(unittest.TestCase):
    def test_road_background_is_dropped(self) -> None:
        for name in (
            "stop sign",
            "Traffic sign",
            "traffic light",
            "Road",
            "Pedestrian crosswalk",
            "Manhole",
            "Building",
        ):
            self.assertIsNone(map_class(name), name)

    def test_person_and_vehicle_stay(self) -> None:
        self.assertEqual(map_class("person"), "person")
        for name in ("car", "bicycle", "Bike", "Motorcycle", "Truck", "Bus", "train"):
            self.assertEqual(map_class(name), "vehicle", name)

    def test_obstacles(self) -> None:
        for name in ("Dog", "cow", "bird", "Bicycle Rack", "Traffic Cone", "Teraffic Barrel"):
            self.assertEqual(map_class(name), "obstacle", name)


if __name__ == "__main__":
    unittest.main()
