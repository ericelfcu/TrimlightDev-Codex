from contextlib import ExitStack
import hashlib
import json
import unittest
from unittest.mock import patch
from datetime import datetime
from test_trimlight_safety import isolated

with isolated():
    from trimlight_simulator import Controller, DEVICE_ID, pattern


class OfflineTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(isolated())
        self.edge = Controller()

    def post(self, endpoint, **data):
        return self.edge.api_post("device/" + endpoint, DEVICE_ID, data)["payload"]

    def test_zones(self):
        expected = [0] * 387
        start = 0
        for zone, count in enumerate((20, 29, 16, 30, 44, 24, 29, 11, 13, 13, 11, 17, 51, 33, 13, 13, 10, 10), 1):
            self.edge.set_zone(zone, zone)
            expected[start:start + count] = [zone] * count
            self.assertEqual(self.edge.frame(), expected)
            start += count
        self.assertEqual(start, 387)
        self.assertEqual(self.post("get")["switchState"], 1)

    def test_modes_and_presets(self):
        device = self.edge.api_get("oauth/resources/devices")["data"][0]
        self.assertEqual(device["deviceId"], DEVICE_ID)
        self.assertEqual(self.edge.frame(), [0] * 387)
        with self.assertRaises(ValueError):
            self.post("effect/view", id=2)
        self.post("update", switchState=1)
        self.post("effect/view", id=2)
        self.assertEqual(self.edge.frame()[:2], [0xff0000, 255])
        self.assertEqual(self.edge.frame(1)[:2], [255, 0xff0000])
        self.post("update", switchState=0)
        self.assertFalse(any(self.edge.frame()))

    def test_preview_and_isolation(self):
        self.post("update", switchState=1)
        effect = pattern([0xff0080, 255], brightness=128, mode=2)
        effect["pixels"][0]["count"] = 2
        effect["pixels"][1]["disable"] = True
        self.post("effect/preview", **effect)
        effect["pixels"].clear()
        self.post("get")["currentEffect"]["pixels"].clear()
        self.assertEqual(self.edge.frame()[:3], [0x800040, 0x800040, 0])
        self.assertFalse(any(self.edge.frame(255)))
        self.assertFalse(any(Controller().frame()))

    def test_overnight(self):
        self.post("update", switchState=2)
        item = self.post("get")["daily"][0]
        item.update(enable=True, endTime=dict(hours=1, minutes=0))
        for repeat, saturday, sunday in [(0, True, False), (1, True, True),
                                         (2, True, False), (3, False, True)]:
            self.edge.now = datetime(2026, 1, 9, 18)  # Friday
            self.post("daily/save", **dict(item, repetition=repeat))
            self.assertEqual(bool(self.edge.frame()[0]), saturday)
            for day, lit in [(10, saturday), (11, sunday)]:
                self.edge.now = datetime(2026, 1, day, 0, 59)
                self.assertEqual(bool(self.edge.frame()[0]), lit)
                self.edge.now = self.edge.now.replace(hour=1, minute=0)
                self.assertFalse(any(self.edge.frame()))

    def test_manual_override(self):
        item = self.post("get")["daily"][1]
        self.post("daily/save", **dict(item, enable=True))
        self.edge.now = self.edge.now.replace(hour=19)
        self.assertFalse(any(self.edge.frame()))
        self.post("update", switchState=2)
        self.assertEqual(self.edge.frame()[0], 0xff0000)
        self.edge.set_zone(1, 123)
        self.assertEqual(self.edge.frame()[0], 123)
        self.post("update", switchState=2)
        self.assertEqual(self.edge.frame()[0], 0xff0000)

    def test_rejections_preserve_state(self):
        self.post("update", switchState=1)
        before = self.post("get")
        for operation in [
            lambda: self.edge.api_get("unknown"),
            lambda: self.edge.api_post("device/get", "other", {}),
            lambda: self.post("unknown"),
            lambda: self.post("update", switchState=3),
            lambda: self.post("effect/view", id=99),
            lambda: self.post("effect/preview", **pattern([1], brightness=256)),
            lambda: self.edge.set_zone(0, 1),
            lambda: self.edge.set_zone(19, 1),
            lambda: self.edge.set_zone(1, -1),
            lambda: self.post("daily/save", **dict(before["daily"][0], repetition=4)),
        ]:
            with self.assertRaises(ValueError):
                operation()
            self.assertEqual(self.post("get"), before)

    def test_zone_effect_round_trip_and_disabled_zone(self):
        self.edge.set_zone(13, 0x112233)
        original = self.post("get")["currentEffect"]
        pixels = original["pixels"]
        self.assertEqual([p["index"] for p in pixels], list(range(18)))
        self.assertEqual([p["count"] for p in pixels],
                         [20, 29, 16, 30, 44, 24, 29, 11, 13, 13, 11, 17, 51, 33, 13, 13, 10, 10])
        self.assertEqual(self.edge.frame().count(0x112233), 51)
        animated = self.post("get")["currentEffect"]
        animated["mode"] = 1
        animated["pixels"][12]["disable"] = True
        self.post("effect/preview", **animated)
        self.assertFalse(any(self.edge.frame(10)))
        self.post("effect/preview", **original)
        self.assertEqual(self.post("get")["currentEffect"], original)
        self.assertEqual(self.edge.frame().count(0x112233), 51)

    def test_built_in_animation(self):
        self.post("update", switchState=1)
        data = dict(category=0, mode=179, brightness=255, speed=127, pixelLen=2)
        self.post("effect/preview", **data)
        self.assertEqual(self.edge.frame(1)[:4], [0, 255, 255, 0])
        self.post("effect/preview", **data, reverse=True)
        self.assertEqual(self.edge.frame(1)[:4], [255, 0, 0, 255])
        self.assertNotIn("pixels", self.post("get")["currentEffect"])
        self.post("effect/preview", category=0, mode=0, brightness=255, speed=0)
        self.assertEqual(len(self.edge.frame()), 387)

    def test_padding_and_limits(self):
        self.post("update", switchState=1)
        data = pattern([0xffffff] * 30, mode=16, speed=255)
        data["pixels"][0]["count"] = 60
        data["pixels"][1]["count"] = 0
        self.post("effect/preview", **data)
        self.assertEqual(self.post("get")["currentEffect"], data)
        self.assertEqual(self.edge.frame(), [0xffffff] * 387)
        for pixel in data["pixels"]:
            pixel["count"] = 0
        self.post("effect/preview", **data)
        self.assertEqual(self.edge.frame(), [0] * 387)

    def test_speed_and_brightness_extremes(self):
        self.post("update", switchState=1)
        for speed, offset in ((0, 0), (255, 2)):
            data = pattern([1, 2, 3], mode=1, speed=speed)
            self.post("effect/preview", **data)
            self.assertEqual(self.edge.frame(1)[0], [1, 2, 3][-offset])
        self.post("effect/preview", **pattern([0xffffff], brightness=0))
        self.assertFalse(any(self.edge.frame()))

    def test_invalid_effects_are_atomic(self):
        self.post("update", switchState=1)
        before = self.post("get")
        custom = pattern([1])
        builtin = dict(category=0, mode=0, speed=127, brightness=255)
        invalid = [{}, pattern([]), pattern([1] * 31), pattern([1], mode=17),
                   dict(custom, category=2), dict(custom, pixels=[None]),
                   dict(custom, speed=True), dict(builtin, mode=180),
                   dict(builtin, pixelLen=0), dict(builtin, pixelLen=91),
                   dict(builtin, reverse=1)]
        for changes in (dict(count=-1), dict(count=61), dict(index=1), dict(index=False),
                        dict(disable=0), dict(color=0x1000000)):
            invalid.append(dict(custom, pixels=[dict(custom["pixels"][0], **changes)]))
        for effect in invalid:
            with self.subTest(effect=effect), self.assertRaises(ValueError):
                self.post("effect/preview", **effect)
            self.assertEqual(self.post("get"), before)

    def test_schedule_overlap_and_snapshots(self):
        self.post("update", switchState=2)
        self.edge.now = self.edge.now.replace(hour=18)
        slots = self.post("get")["daily"]
        self.assertFalse(any(self.edge.frame()))
        for item in reversed(slots):
            self.post("daily/save", **dict(item, enable=True))
            item["startTime"]["hours"] = 21
        self.assertEqual(self.edge.frame()[0], 0xffffff)
        self.assertEqual(self.post("get")["daily"][0]["startTime"]["hours"], 18)
        self.edge.now = self.edge.now.replace(hour=22)
        self.assertFalse(any(self.edge.frame()))

    def test_bad_schedules_and_types(self):
        before = self.post("get")
        slot = before["daily"][0]
        for change in (dict(id=2), dict(enable=1), dict(effectId=99),
                       dict(startTime=None), dict(startTime=slot["endTime"]),
                       dict(endTime=dict(hours=24, minutes=0)),
                       dict(startTime=dict(hours=5, minutes=60))):
            with self.assertRaises(ValueError):
                self.post("daily/save", **dict(slot, **change))
        for action in (lambda: self.post("daily/save"), lambda: self.post("update"),
                       lambda: self.edge.api_post("device/get", DEVICE_ID, None),
                       lambda: self.edge.frame(-1), lambda: Controller("invalid")):
            with self.assertRaises(ValueError):
                action()
        self.assertEqual(self.post("get"), before)

    def test_builtin_capture_contract(self):
        self.post("update", switchState=1)
        base = dict(category=0, mode=17, brightness=180, speed=90)
        for options in ({}, {"pixelLen": 1}, {"reverse": True},
                        {"pixelLen": 90, "reverse": False}):
            with self.subTest(options=options):
                request = dict(base, **options)
                self.edge.api_post("device/effect/preview", DEVICE_ID, request)
                self.assertEqual(request, dict(base, **options))
                effect = self.post("get")["currentEffect"]
                expected = dict(base, pixelLen=10, reverse=False)
                expected.update(options)
                self.assertEqual(effect, expected)
                self.assertIs(effect["reverse"], expected["reverse"])
                # Manual capture must be usable as a subsequent preview.
                self.post("effect/view", id=1)
                self.post("effect/preview", **effect)
                self.assertEqual(self.post("get")["currentEffect"], expected)

    def test_builtin_fingerprint_contract(self):
        # Match the web app's category 0 field projection and canonical encoding.
        fields = ("category", "mode", "speed", "brightness", "pixelLen", "reverse")
        self.post("update", switchState=1)

        def fingerprint(**options):
            self.post("effect/preview", category=0, mode=17, brightness=180,
                      speed=90, **options)
            effect = self.post("get")["currentEffect"]
            captured = {field: effect[field] for field in fields}
            encoded = json.dumps(captured, sort_keys=True, separators=(",", ":"))
            return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

        default = fingerprint()
        self.assertEqual(default, fingerprint(pixelLen=10, reverse=False))
        self.assertNotEqual(default, fingerprint(pixelLen=11))
        self.assertNotEqual(default, fingerprint(reverse=True))

    def test_simulator_errors_never_try_live_operations(self):
        with patch("trimlight_safety.live_call") as dispatch, \
                patch("trimlight_safety.load_live_cli") as load, \
                patch("os.environ", {}):
            with self.assertRaises(ValueError):
                self.edge.api_get("unsupported")
            with self.assertRaises(ValueError):
                self.post("unknown")
            with patch.object(self.edge, "_current", side_effect=RuntimeError("mock failure")):
                with self.assertRaisesRegex(RuntimeError, "mock failure"):
                    self.post("get")
            dispatch.assert_not_called()
            load.assert_not_called()
