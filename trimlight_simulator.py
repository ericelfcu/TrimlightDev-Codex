"""In-memory Edge test double. No transport, filesystem, or wall clock."""

from copy import deepcopy
from datetime import datetime, timedelta

ZONE_COUNTS = (20, 29, 16, 30, 44, 24, 29, 11, 13, 13, 11, 17, 51, 33, 13, 13, 10, 10)
BULBS = sum(ZONE_COUNTS)
CLOCK_MIN = datetime(2000, 1, 1)
CLOCK_MAX = datetime(2099, 12, 31, 23, 59)
DEVICE_ID = "offline-edge"


def bounded(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f"Expected integer in 0..{maximum}")
    return value


def pattern(colors, brightness=255, mode=0, speed=127):
    return dict(category=1, mode=mode, speed=speed, brightness=brightness,
                pixels=[dict(index=i, count=1, color=color, disable=False)
                        for i, color in enumerate(colors)])


def mapping(value):
    if not isinstance(value, dict):
        raise ValueError("Expected an object")
    return value


def validate_effect(effect):
    category = bounded(effect.get("category"), 1)
    bounded(effect.get("brightness"), 255)
    bounded(effect.get("speed"), 255)
    bounded(effect.get("mode"), 179 if category == 0 else 16)
    if category == 0:
        if not bounded(effect.get("pixelLen", 10), 90):
            raise ValueError("Invalid built-in pixel length")
        if type(effect.get("reverse", False)) is not bool:
            raise ValueError("Invalid reverse flag")
        return

    pixels = effect.get("pixels")
    if not isinstance(pixels, list) or not 1 <= len(pixels) <= 30:
        raise ValueError("Expected 1 to 30 segments")
    for index, pixel in enumerate(pixels):
        mapping(pixel)
        if bounded(pixel.get("index"), 29) != index:
            raise ValueError("Expected sequential indices")
        bounded(pixel.get("count"), 60)
        bounded(pixel.get("color"), 0xFFFFFF)
        if type(pixel.get("disable")) is not bool:
            raise ValueError("Invalid disable flag")


def expand(effect):
    if effect["category"] == 0:
        # Synthetic moving bands for built-ins, independent of firmware.
        length = effect.get("pixelLen", 10)
        palette = (0xff0000, 0x00ff00, 0x0000ff)
        return [palette[effect["mode"] % 3]] * length + [0] * length
    colors = []
    for pixel in effect["pixels"]:
        colors.extend([0 if pixel["disable"] else pixel["color"]] * pixel["count"])
    return colors or [0]


def minutes(value):
    return 60 * bounded(mapping(value).get("hours"), 23) + bounded(value.get("minutes"), 59)


def active(item, now, saved_date):
    start, end = minutes(item.get("startTime")), minutes(item.get("endTime"))
    current = now.hour * 60 + now.minute
    if not item.get("enable") or (current - start) % 1440 >= (end - start) % 1440:
        return False
    day = now.date() - timedelta(days=int(current < start))
    return (day == saved_date, True, day.weekday() < 5, day.weekday() >= 5)[item.get("repetition")]


class Controller:
    def __init__(self, now=datetime(2026, 1, 5, 12)):
        self._switch = 0
        self._activation = None
        self._scheduled = None
        self.now = now
        self._effects = {
            1: dict(pattern([0xFFFFFF]), id=1, name="White"),
            2: dict(pattern([0xFF0000, 0x0000FF], mode=1), id=2, name="Chase"),
        }
        self._manual = deepcopy(self._effects[1])
        self._daily = {}
        self._schedule_versions = [0, 0]
        self._saved_dates = {}
        for slot in range(2):
            self._save(dict(id=slot, enable=False, effectId=slot + 1, repetition=1,
                            startTime=dict(hours=18, minutes=0),
                            endTime=dict(hours=22, minutes=0)))

    @property
    def now(self):
        return self._now

    @now.setter
    def now(self, value):
        if (not isinstance(value, datetime) or value.tzinfo is not None
                or not CLOCK_MIN <= value <= CLOCK_MAX):
            raise ValueError("Expected local simulation time in 2000–2099")
        self._now = value
        self._update_timer()

    def _save(self, item):
        slot = bounded(item.get("id"), 1)
        self._preset(item.get("effectId"))
        bounded(item.get("repetition"), 3)
        if type(item.get("enable")) is not bool:
            raise ValueError("Invalid enable flag")
        if minutes(item.get("startTime")) == minutes(item.get("endTime")):
            raise ValueError("Invalid schedule")
        if self._daily.get(slot) != item:
            self._schedule_versions[slot] += 1
        self._daily[slot] = deepcopy(item)
        self._saved_dates[slot] = self.now.date()
        self._update_timer()

    def save_preset(self, number, name, effect):
        """Register a synthetic effect for manual use and timer slots."""
        bounded(number, 255)
        validate_effect(mapping(effect))
        self._effects[number] = dict(deepcopy(effect), id=number, name=name)

    def replace_library(self, effects):
        """Replace only local definitions. Active playback remains a snapshot."""
        updated = {i: self._effects[i] for i in (1, 2)}
        for number, name, effect in effects:
            validate_effect(effect)
            updated[number] = dict(deepcopy(effect), id=number, name=name)
        for slot in self._daily.values():
            if slot["effectId"] not in updated:
                raise ValueError("Schedule refers to a removed preset")
        self._effects = updated

    def _preset(self, number):
        if type(number) is not int or number not in self._effects:
            raise ValueError("Unknown preset")
        return self._effects[number]

    def _update_timer(self):
        """Latch a copy for each winning slot and occurrence, including overnight."""
        if self._switch == 2:
            for slot, item in self._daily.items():
                if active(item, self.now, self._saved_dates[slot]):
                    after_midnight = self.now.hour * 60 + self.now.minute < minutes(item["startTime"])
                    day = self.now.date() - timedelta(days=int(after_midnight))
                    # A restored slot may have been reassigned while previewing.
                    # Numeric IDs can be reused, but edits retain the same identity.
                    preset = self._preset(item["effectId"])
                    key = (slot, day, self._schedule_versions[slot], item["effectId"], preset.get("identity"))
                    if key != self._activation:
                        self._scheduled = deepcopy(preset)
                        self._activation = key
                    return
        self._activation = self._scheduled = None

    def capture_playback(self):
        """Exclude clock, schedule definitions and saved presets from restoration."""
        return deepcopy((self._switch, self._manual, self._activation, self._scheduled))

    def restore_playback(self, snapshot):
        """Return whether the saved manual overlays still have a valid base."""
        self._switch, self._manual, self._activation, self._scheduled = deepcopy(snapshot)
        identity = self._manual.get("identity")
        current = self._effects.get(self._manual.get("id"), {})
        valid = identity is None or current.get("identity") == identity
        if not valid:
            # Neither a deleted effect nor its numeric replacement was requested.
            self._manual = pattern([0])
            if self._switch == 1:
                self._switch = 0
        self._update_timer()
        return valid

    def _current(self):
        return self._manual if self._switch == 1 else self._scheduled

    def frame(self, tick=0, size=BULBS, *, catalog=False):
        """Return packed RGB values in wiring order at an explicit animation tick."""
        if type(tick) is not int or tick < 0:
            raise ValueError("Expected a nonnegative integer tick")
        effect = self._current()
        if not effect:
            return [0] * size
        frame = self._render(effect, tick, size, catalog)
        for region in effect.get("overrides", ()):
            start, count = region["start"], region["count"]
            frame[start:start+count] = self._render(region["effect"], tick, count, catalog)
        if "targets" in effect:
            selected = [0] * size
            for first, last in effect["targets"]:
                selected[first-1:last] = frame[first-1:last]
            return selected
        return frame

    @staticmethod
    def _render(effect, tick, size, catalog=False):
        colors = expand(effect)
        brightness = effect["brightness"]
        offset = 0
        if effect["category"] == 0 or effect["mode"]:
            phase = tick * (effect["speed"] + 1) // 128
            if effect["category"] == 0:
                offset = -phase if effect.get("reverse", False) else phase
            elif catalog:
                # Deterministic local illustrations keyed to the packaged
                # mode names. The device's timing curve is not known.
                mode = effect["mode"]
                if mode == 6:
                    brightness = brightness * abs(24 - phase % 48) // 24
                elif mode == 15:
                    brightness = brightness if phase % 4 < 2 else 0
                elif mode == 16:
                    first = (phase // 16) % len(colors)
                    a, b = colors[first], colors[(first+1) % len(colors)]
                    f = phase % 16
                    colors = [sum(((((a>>s)&255)*(16-f) + ((b>>s)&255)*f)//16)<<s for s in (0,8,16))]
                elif mode == 5:
                    colors = [colors[i % len(colors)] if ((i*37 + phase*17) % 31) < 8 else 0
                              for i in range(size)]
                else:
                    offset = -phase if mode in (2,8,12) else phase
                    if mode in (3,4,9,10,13,14):
                        direction = -1 if mode in (4,10,14) else 1
                        colors = [colors[(abs(i-size//2)-phase*direction) % len(colors)] for i in range(size)]
                        offset = 0
            elif effect["mode"] == 2:
                brightness = brightness * abs(phase % 510 - 255) // 255
            else:
                offset = phase

        def dim(color):
            return sum((((color >> shift) & 255) * brightness // 255) << shift
                       for shift in (16, 8, 0))

        scaled = [dim(color) for color in colors]
        return [scaled[(i - offset) % len(scaled)] for i in range(size)]

    def set_zone(self, zone, color):
        """Sample the visible zones and paint one one-based zone in manual mode."""
        if not bounded(zone, len(ZONE_COUNTS)):
            raise ValueError("Zones start at 1")
        color = bounded(color, 0xFFFFFF)
        frame = self.frame()
        # A static zone can hold one color. Sample its first bulb at tick zero.
        effect = pattern([])
        start = 0
        for index, count in enumerate(ZONE_COUNTS):
            rgb = color if index == zone - 1 else frame[start]
            effect["pixels"].append(dict(index=index, count=count, color=rgb, disable=False))
            start += count
        self._manual = effect
        self._switch = 1
        self._update_timer()

    def api_get(self, endpoint):
        if endpoint != "oauth/resources/devices":
            raise ValueError("Unsupported offline endpoint")
        return {"data": [dict(deviceId=DEVICE_ID, name="Offline Edge", connectivity=1,
                              fwVersionName="mock", switchState=self._switch)]}

    def api_post(self, endpoint, device_id, payload):
        if device_id != DEVICE_ID:
            raise ValueError("Unknown offline device")
        mapping(payload)
        result = {}
        if endpoint == "device/get":
            clock = self.now
            result = dict(switchState=self._switch, currentEffect=self._current(),
                          daily=list(self._daily.values()), effects=list(self._effects.values()),
                          currentDatetime=dict(year=clock.year, month=clock.month, day=clock.day,
                                               hours=clock.hour, minutes=clock.minute))
        elif endpoint == "device/update":
            self._switch = bounded(payload.get("switchState"), 2)
            self._update_timer()
        elif endpoint == "device/daily/save":
            self._save(payload)
        elif endpoint in ("device/effect/view", "device/effect/preview"):
            if self._switch != 1:
                raise ValueError("Manual mode required")
            effect = self._preset(payload.get("id")) if endpoint.endswith("/view") else payload
            validate_effect(effect)
            stored = deepcopy(effect)
            if stored["category"] == 0:
                stored.setdefault("pixelLen", 10)
                stored.setdefault("reverse", False)
            self._manual = stored
        else:
            raise ValueError("Unsupported offline endpoint")
        return {"code": 0, "payload": deepcopy(result)}
