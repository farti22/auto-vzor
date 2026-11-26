# Реестр настроек: дефолты, валидация, слияние сохранённых пар.
# Запуск: PYTHONPATH=. python contracts/tests/test_settings.py

import unittest
from unittest.mock import patch

from contracts.settings import DEFAULTS, SettingsView, merge, validate_update


class ValidateTest(unittest.TestCase):
    def test_unknown_key_rejected(self) -> None:
        with self.assertRaises(ValueError):
            validate_update({"no.such.key": 1})

    def test_out_of_range_rejected(self) -> None:
        with self.assertRaises(ValueError):
            validate_update({"detector.yolo_conf": 0.99})

    def test_string_value_coerced(self) -> None:
        values = validate_update({"analyzer.persist_k": "4"})
        self.assertEqual(values["analyzer.persist_k"], 4)

    def test_int_accepted_for_float(self) -> None:
        values = validate_update({"analyzer.ttc.max_ttc": 10})
        self.assertEqual(values["analyzer.ttc.max_ttc"], 10.0)

    def test_bool_rejected_for_number(self) -> None:
        with self.assertRaises(ValueError):
            validate_update({"detector.yolo_imgsz": True})

    def test_bool_param(self) -> None:
        values = validate_update(
            {
                "debug.lane": True,
                "debug.boxes": False,
                "debug.twinlite": 1,
                "debug.risk": "false",
                "debug.perf": True,
            }
        )
        self.assertIs(values["debug.lane"], True)
        self.assertIs(values["debug.boxes"], False)
        self.assertIs(values["debug.twinlite"], True)
        self.assertIs(values["debug.risk"], False)
        self.assertIs(values["debug.perf"], True)

    def test_bool_param_garbage_rejected(self) -> None:
        with self.assertRaises(ValueError):
            validate_update({"debug.lane": "yes"})


class MergeTest(unittest.TestCase):
    def test_empty_rows_are_defaults(self) -> None:
        self.assertEqual(merge([]), DEFAULTS)

    def test_rows_override_defaults(self) -> None:
        values = merge(
            [
                ("analyzer.persist_k", "7"),
                ("debug.lane", "True"),
                ("broken.key", "junk"),
                ("analyzer.ttc.max_ttc", "nope"),
            ]
        )
        self.assertEqual(set(values), set(DEFAULTS))
        self.assertEqual(values["analyzer.persist_k"], 7)
        self.assertIs(values["debug.lane"], True)
        self.assertEqual(values["analyzer.ttc.max_ttc"], DEFAULTS["analyzer.ttc.max_ttc"])
        self.assertIs(values["debug.twinlite"], DEFAULTS["debug.twinlite"])


class ViewTest(unittest.TestCase):
    def test_rereads_after_ttl(self) -> None:
        loaded = iter(
            [
                merge([("analyzer.persist_k", "7")]),
                merge([("analyzer.persist_k", "2")]),
            ]
        )
        clock = iter([0.0, 5.0])
        with (
            patch("contracts.settings.read_values", side_effect=lambda _url: next(loaded)),
            patch("contracts.settings.time.monotonic", side_effect=lambda: next(clock)),
        ):
            view = SettingsView("postgresql://unused", ttl=1)
            self.assertEqual(view.get("analyzer.persist_k"), 7)
            self.assertEqual(view.get("analyzer.persist_k"), 2)


if __name__ == "__main__":
    unittest.main()
