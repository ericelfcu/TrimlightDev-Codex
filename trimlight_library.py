"""Versioned offline lighting definitions. No device IDs, API clients or live paths."""
from copy import deepcopy
import hashlib
from itertools import accumulate
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from trimlight_simulator import BULBS, ZONE_COUNTS, pattern

DIRECTORY = Path(__file__).resolve().parent / ".simulator-data"
LIMIT = 48 * 1024  # Leave room for the request envelope under the dashboard's 64 KiB cap.
RGB = dict(Red=0xff0000, Green=0x00ff00, Blue=255, White=0xffffff, Yellow=0xffff00,
           Orange=0xffa500, Purple=0x800080, Off=0)
SAMPLES = {
    "Everyday": ["Orange", "White"],
    "Nebraska": ["Red", "White"],
    "Christmas": ["Red", "Green", "White"],
    "Halloween": ["Orange", "Purple"],
    "CandyCane": ["White", "Red"],
    "ChristmasMagic": ["Green", "White", "Red", "White"],
}
ZONE_KEYS = {str(i) for i in range(1, 19)}


class LibraryError(ValueError):
    """Safe, fixed diagnostics for the dashboard."""


def require(condition, message):
    if not condition:
        raise LibraryError(message)


def number(value, low=0, high=255):
    # Legacy exports can contain decimal strings. Only convert the rendering copy.
    if isinstance(value, str) and re.fullmatch("[0-9]{1,4}", value):
        value = int(value)
    require(type(value) is int and low <= value <= high, f"Expected a number from {low} to {high}.")
    return value


def label(value, limit=64):
    require(isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()
            and value.isprintable() and not any(c in value for c in "<>"),
            "Use a nonempty, printable name without angle brackets.")
    return value


def zones(rows):
    require(isinstance(rows, list) and len(rows) == 18, "Exactly 18 zones required.")
    result = []
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"Zone","Name","Start","End","Count"},
                "Each zone needs Zone, Name, Start, End and Count.")
        result.append(dict(Name=label(row["Name"]), **{
            k: number(row[k], 1, BULBS) for k in ("Zone", "Start", "End", "Count")}))
    result.sort(key=lambda z: z["Zone"])
    start = 1
    for i, row in enumerate(result, 1):
        require(row["Zone"] == i and row["Start"] == start and row["End"] == start + row["Count"] - 1,
                "Zone numbers and bulb ranges must be contiguous, with matching counts.")
        start = row["End"] + 1
    require(start == BULBS + 1, "Zones must cover bulbs 1 through 387.")
    return result


def color(value):
    require(isinstance(value, str), "Expected a color name or #RRGGBB.")
    if value in RGB:
        return RGB[value]
    require(re.fullmatch("#[0-9a-fA-F]{6}", value), "Unknown color. Use a named color or #RRGGBB.")
    return int(value[1:], 16)


def base_effect(definition):
    colors = definition.get("Colors", [])
    require(isinstance(colors, list) and 1 <= len(colors) <= 30, "Use 1 to 30 pattern colors.")
    effect = pattern([color(c) for c in colors], number(definition.get("Brightness", 255)),
                     number(definition.get("Mode", 0), 0, 16), number(definition.get("Speed", 127)))
    for pixel in effect["pixels"]:
        pixel["count"] = number(definition.get("BulbsPerColor", 1), 1, 60)
    return effect


def zone_pattern(colors, layout):
    # Split long runs at the simulator segment limit. 18 zones and 387 bulbs
    # require at most 24 segments, even with a highly uneven layout.
    effect = pattern([])
    for rgb, zone in zip(colors, layout):
        for offset in range(0, zone["Count"], 60):
            effect["pixels"].append(dict(index=len(effect["pixels"]), color=rgb,
                                         count=min(zone["Count"]-offset, 60), disable=False))
    return effect


def compile_preset(raw, layout):
    """Translate the source definition into a simulator-only playback snapshot."""
    fields = {"Colors", "Brightness", "Speed", "Mode", "BulbsPerColor"}
    require(isinstance(raw, dict) and raw.keys() <= fields | {"Type","Description","Zones","ZoneEffects"},
            "Unsupported preset fields. Import lighting settings only.")
    kind = raw.get("Type", "Zones" if "Zones" in raw else "Pattern")
    require(kind in ("Zones", "Zone", "Pattern"), "Unsupported preset type.")
    if raw.get("Description", "") != "":
        label(raw["Description"], 512)
    if "Colors" in raw:
        base_effect(raw)
    if kind == "Pattern":
        require("Zones" not in raw, "A pattern cannot contain a legacy zone map.")
        effect = base_effect(raw)
    else:
        values = raw.get("Zones")
        require(isinstance(values, dict) and values.keys() == ZONE_KEYS, "Provide colors for all 18 zones.")
        effect = base_effect(dict(raw, Colors=[values[str(i)] for i in range(1, 19)]))
        effect["pixels"] = zone_pattern([p["color"] for p in effect["pixels"]], layout)["pixels"]
    overrides = raw.get("ZoneEffects", {})
    require(isinstance(overrides, dict) and overrides.keys() <= ZONE_KEYS, "Invalid override zone.")
    for key, settings in overrides.items():
        require(isinstance(settings, dict) and settings.keys() <= fields, "Invalid zone effect.")
        zone = layout[int(key)-1]
        effect.setdefault("overrides", []).append(dict(
            start=zone["Start"]-1, count=zone["Count"], effect=base_effect(settings)))
    return effect


def samples():
    rows = [dict(Zone=i, Name=f"Section {i}", Start=end-count+1, End=end, Count=count)
            for i, (count, end) in enumerate(zip(ZONE_COUNTS, accumulate(ZONE_COUNTS)), 1)]
    presets = {name: dict(Type="Zones", Mode=int(name == "ChristmasMagic"), Speed=127,
                          Brightness=255, Zones={str(i+1): colors[i % len(colors)] for i in range(18)})
               for name, colors in SAMPLES.items()}
    return dict(version=1, zones=rows, presets=presets,
                ids={name: i for i, name in enumerate(presets, 3)})


def encode(document):
    return json.dumps(document, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def revision(document):
    return hashlib.sha256(encode(document)).hexdigest()


def validate(document):
    require(isinstance(document, dict) and set(document) == {"version","presets","zones","ids"}
            and type(document["version"]) is int and document["version"] == 1, "Expected a version 1 library.")
    layout = zones(document["zones"])
    presets, ids = document["presets"], document["ids"]
    require(isinstance(presets, dict) and isinstance(ids, dict) and ids.keys() == presets.keys(),
            "Preset IDs do not match the library.")
    used = {"white", "chase", "__proto__", "constructor", "prototype"}
    for name, definition in presets.items():
        key = label(name).casefold()
        require(key not in used, "Duplicate or reserved preset name.")
        used.add(key)
        require(type(ids[name]) is int and 3 <= ids[name] <= 255, "Invalid preset ID.")
        compile_preset(definition, layout)
    require(len(set(ids.values())) == len(ids), "Duplicate preset ID.")
    require(len(encode(document)) <= LIMIT, "Library exceeds 48 KiB.")
    return document


def change(current, operation, data):
    """Pure local edits. Stable simulator IDs are never remote controller identifiers."""
    require(data["revision"] == revision(current), "Library changed. Reload before saving.")
    doc = deepcopy(current)
    defs, ids = doc["presets"], doc["ids"]
    if operation == "import":
        doc = data["document"]
    elif operation == "house":
        require(isinstance(data["presets"], dict) and set(data["presets"]) == set(SAMPLES),
                "The house import requires all six named presets.")
        doc["zones"] = data["zones"]
        for name, raw in data["presets"].items():
            if name not in ids:
                ids[name] = next((i for i in range(3,256) if i not in ids.values()), None)
            defs[name] = raw
    elif operation == "delete":
        name = data["name"]
        require(data["confirm"] == name and name in defs, "Confirm the exact preset to delete.")
        del defs[name], ids[name]
    elif operation == "zones":
        doc["zones"] = data["zones"]
    else:
        name = label(data["name"])
        source = data.get("source")
        if operation == "edit":
            require(source in defs and (name == source or name not in defs), "Unknown or duplicate preset.")
            ids[name] = ids.pop(source)
            del defs[source]
        else:
            require(name not in defs, "Preset already exists.")
            ids[name] = next((i for i in range(3,256) if i not in ids.values()), None)
        defs[name] = deepcopy(defs[source]) if operation == "duplicate" else data["preset"]
    return validate(doc)


class LibraryStore:
    """Single-process store. Only server-owned filenames under a private directory."""
    def __init__(self, directory=DIRECTORY):
        self.directory = Path(directory)

    def check(self):
        root = self.directory
        if root.is_symlink() or root.resolve() != root:
            raise LibraryError("Unsafe library directory.")
        if root.exists():
            info = root.stat()
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077,
                    "Library directory must be private to the simulator account.")

    def read(self, backup=False):
        self.check()
        path = self.directory / ("previous.json" if backup else "library.json")
        if path.is_symlink():
            raise LibraryError("Linked library files are not supported.")
        if not path.exists():
            require(not backup, "No backup yet.")
            return samples()
        info = path.stat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= LIMIT
                and info.st_uid == os.getuid() and not info.st_mode & 0o077, "Unsafe library file.")
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
            return validate(json.load(stream))

    def _write(self, filename, document):
        with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(encode(document))
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temp, self.directory / filename)
            finally:
                temp.unlink(missing_ok=True)

    def commit(self, old, new):
        validate(new)
        require(self.read() == old, "Library changed on disk. Restart before editing.")
        self.directory.mkdir(mode=0o700, exist_ok=True)
        self.check()
        self._write("previous.json", old)
        self._write("library.json", new)


def plan_changes(previous, current):
    """Read-only comparison for a future adapter. No transport or device operations.

    Only compare validated source records, never transient rendered frames or
    controller IDs. A geometry change can affect every compiled preset.
    """
    validate(previous)
    validate(current)
    before, after = previous["presets"], current["presets"]
    changed_layout = zones(previous["zones"]) != zones(current["zones"])
    return {
        "baseRevision": revision(previous),
        "revision": revision(current),
        "layoutChanged": changed_layout,
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "updated": sorted(name for name in after.keys() & before.keys()
                          if changed_layout or before[name] != after[name]),
    }
