"""Versioned offline lighting definitions. No device IDs, API clients or live paths."""
from copy import deepcopy
import trimlight_storage as storage
import hashlib
from uuid import uuid4
from itertools import accumulate
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from trimlight_simulator import BULBS, ZONE_COUNTS, pattern

def data_root():
    configured = os.environ.get("TRIMLIGHT_HOME_DATA")
    if configured is None:
        return Path(__file__).resolve().parent
    folder = Path(configured)
    if not configured or not folder.is_absolute() or folder.resolve() != folder or not folder.is_dir():
        raise ValueError("Use an existing absolute private household data folder.")
    LibraryStore(folder).check()
    return folder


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
MAX_SEGMENTS = 30
MAX_BULBS = MAX_SEGMENTS * 60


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
    require(isinstance(rows, list) and 1 <= len(rows) <= MAX_SEGMENTS, "Use 1 to 30 physical runs.")
    result = []
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"Zone","Name","Start","End","Count"},
                "Each zone needs Zone, Name, Start, End and Count.")
        result.append(dict(Name=label(row["Name"]), **{
            k: number(row[k], 1, MAX_BULBS) for k in ("Zone", "Start", "End", "Count")}))
    result.sort(key=lambda z: z["Zone"])
    start = 1
    for i, row in enumerate(result, 1):
        require(row["Zone"] == i and row["Start"] == start and row["End"] == start + row["Count"] - 1,
                "Zone numbers and bulb ranges must be contiguous, with matching counts.")
        start = row["End"] + 1
    require(sum((z["Count"]+59)//60 for z in result) <= MAX_SEGMENTS,
            "Wiring requires more than 30 physical segments.")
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
    # Long physical runs span multiple controller segments.
    effect = pattern([])
    for rgb, zone in zip(colors, layout):
        for offset in range(0, zone["Count"], 60):
            effect["pixels"].append(dict(index=len(effect["pixels"]), color=rgb,
                                         count=min(zone["Count"]-offset, 60), disable=False))
    return effect


def zone_map(values, maximum=MAX_SEGMENTS):
    """Index a rendering copy by physical zone, preserving the imported document."""
    require(isinstance(values, dict), "Expected a zone map.")
    result = {}
    for key, value in values.items():
        canonical = str(number(key, 1, maximum))
        require(canonical not in result, "Duplicate physical zone in preset.")
        result[canonical] = value
    return result


def bulbs_in(ranges, total):
    require(isinstance(ranges, list) and 1 <= len(ranges) <= total, "Provide one or more bulb ranges.")
    bulbs = set()
    for pair in ranges:
        require(isinstance(pair, list) and len(pair) == 2 and all(type(n) is int for n in pair)
                and 1 <= pair[0] <= pair[1] <= total, "Invalid or out-of-bounds bulb range.")
        span = range(pair[0], pair[1]+1)
        require(bulbs.isdisjoint(span), "Overlapping bulb ranges.")
        bulbs.update(span)
    return bulbs


def initial_groups(layout):
    return [dict(name=z["Name"], description="", ranges=[[z["Start"], z["End"]]], points=[])
            for z in layout]


def validate_groups(groups, total):
    require(isinstance(groups, list) and 1 <= len(groups) <= total, "Provide logical zones.")
    names, covered = set(), set()
    for group in groups:
        require(isinstance(group, dict) and set(group) == {"name","description","ranges","points"},
                "Invalid logical zone.")
        key = label(group["name"]).casefold()
        require(key not in names, "Duplicate logical zone name.")
        names.add(key)
        if group["description"] != "":
            label(group["description"], 512)
        points = group["points"]
        require(isinstance(points, list) and len(points) <= 128 and all(
            isinstance(pt, list) and len(pt) == 2 and all(type(x) is int and 0 <= x <= 10000 for x in pt)
            for pt in points), "Invalid photo path.")
        bulbs = bulbs_in(group["ranges"], total)
        require(covered.isdisjoint(bulbs), "Zones overlap. Assign each bulb once.")
        covered.update(bulbs)
    require(len(covered) == total, "Uncovered bulbs. Complete the map before saving.")


def compile_preset(raw, layout):
    """Translate the source definition into a simulator-only playback snapshot."""
    fields = {"Colors", "Brightness", "Speed", "Mode", "BulbsPerColor"}
    require(isinstance(raw, dict), "Expected a preset.")
    if raw.get("Type") == "Builtin":
        fields = {"Brightness","Speed","Mode","PixelLen","Reverse"}
        require(not raw.keys() & {"Zones","ZoneEffects","Targets","Segments","Sections"}, "Built-ins are whole-house effects.")
    require(raw.keys() <= fields | {"Segments","Sections","Type","Description","Zones","ZoneEffects","Targets","Favorite","Category","Tags"},
            "Unsupported preset fields. Import lighting settings only.")
    require(type(raw.get("Favorite", False)) is bool, "Invalid favorite.")
    if "Category" in raw:
        label(raw["Category"])
    tags = raw.get("Tags", [])
    require(isinstance(tags, list) and len(tags) <= 20 and
            len({label(tag).casefold() for tag in tags}) == len(tags), "Use distinct tags.")
    kind = raw.get("Type", "Zones" if "Zones" in raw else "Pattern")
    require(kind in ("Zones", "Zone", "Pattern", "Builtin"), "Unsupported preset type.")
    if raw.get("Description", "") != "":
        label(raw["Description"], 512)
    if kind == "Builtin":
        require(type(raw.get("Reverse")) is bool, "Choose an animation direction.")
        return dict(category=0, mode=number(raw.get("Mode"),0,179),
                    speed=number(raw.get("Speed")), brightness=number(raw.get("Brightness")),
                    pixelLen=number(raw.get("PixelLen"),1,90), reverse=raw["Reverse"])
    if "Colors" in raw:
        base_effect(raw)
    if kind == "Pattern":
        require("Zones" not in raw, "A pattern cannot contain a legacy zone map.")
        effect = base_effect(raw)
    else:
        values = zone_map(raw.get("Zones"), len(layout))
        require(len(values) == len(layout), "Provide colors for all physical runs.")
        effect = base_effect(dict(raw, Colors=[values[str(i)] for i in range(1, len(layout)+1)]))
        effect["pixels"] = zone_pattern([p["color"] for p in effect["pixels"]], layout)["pixels"]
    if "Segments" in raw:
        segments = raw["Segments"]
        require(kind == "Pattern" and "BulbsPerColor" not in raw and
                isinstance(segments,list) and len(segments) == len(effect["pixels"]),
                "Supply one segment per color instead of uniform spacing.")
        for pixel, item in zip(effect["pixels"],segments):
            require(isinstance(item,list) and len(item)==2 and type(item[0]) is int and
                    0 <= item[0] <= 60 and type(item[1]) is bool, "Invalid segment length or disable flag.")
            pixel.update(count=item[0],disable=item[1])
        require(segments[-1][0] and any(n and not off for n,off in segments),
                "Use an active segment and remove trailing empty segments.")
    if "Targets" in raw:
        bulbs_in(raw["Targets"], layout[-1]["End"])
        effect["targets"] = deepcopy(raw["Targets"])
    overrides = zone_map(raw.get("ZoneEffects", {}), len(layout))
    for key, settings in overrides.items():
        require(isinstance(settings, dict) and settings.keys() <= fields, "Invalid zone effect.")
        zone = layout[int(key)-1]
        effect.setdefault("overrides", []).append(dict(
            start=zone["Start"]-1, count=zone["Count"], effect=base_effect(settings)))
    sections = raw.get("Sections", [])
    require(isinstance(sections,list) and len(sections)<=128,"Invalid logical zone effects.")
    assigned=set()
    for section in sections:
        require(isinstance(section,dict) and set(section)=={"ranges","effect"} and
                isinstance(section["effect"],dict) and section["effect"].keys()<=fields,
                "Invalid logical zone effect.")
        bulbs=bulbs_in(section["ranges"],layout[-1]["End"])
        require(not bulbs & assigned,"Logical effects overlap. Remove the previous assignment first.")
        assigned.update(bulbs)
        if "Targets" in raw:
            require(bulbs<=bulbs_in(raw["Targets"],layout[-1]["End"]),"Include each effect in the target zones.")
        settings=base_effect(section["effect"])
        for start,end in section["ranges"]:
            effect.setdefault("overrides",[]).append(dict(start=start-1,count=end-start+1,effect=settings))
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
    require(isinstance(document, dict) and type(document.get("version")) is int
            and document["version"] in (1, 2), "Expected library version 1 or 2.")
    extended = document["version"] == 2
    fields = {"version","presets","zones","ids"}
    if extended and "originalMap" in document:
        fields.add("originalMap")
    require(set(document) == (fields | {"groups", "motions"} if extended else fields), "Invalid library fields.")
    layout = zones(document["zones"])
    if extended:
        validate_groups(document["groups"], layout[-1]["End"])
        if "originalMap" in document:
            validate_groups(document["originalMap"],layout[-1]["End"])
        motions = document["motions"]
        require(isinstance(motions, dict) and len(motions) <= 128, "Invalid motion library.")
        for name, motion in motions.items():
            label(name)
            require(isinstance(motion, dict) and set(motion) == {"Mode","Speed"}, "Invalid motion.")
            number(motion["Mode"], 0, 16)
            number(motion["Speed"])
    else:
        require(len(layout) == len(ZONE_COUNTS) and layout[-1]["End"] == BULBS,
                "Use a version 2 document for different wiring.")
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
        require(extended or not definition.keys() & {"Favorite","Category","Tags","Targets","PixelLen","Segments","Sections"},
                "Use version 2 for metadata, targets or built-in effects.")
    require(len(set(ids.values())) == len(ids), "Duplicate preset ID.")
    require(len(encode(document)) <= LIMIT, "Library exceeds 48 KiB.")
    return document


def change(current, operation, data):
    """Pure local edits. Stable simulator IDs are never remote controller identifiers."""
    doc = deepcopy(current)
    defs, ids = doc["presets"], doc["ids"]
    if operation == "project":
        if doc.get("groups") != data["groups"] and any(g["points"] for g in doc.get("groups",[])):
            doc.setdefault("originalMap",doc["groups"])
        doc.update(version=2, groups=data["groups"], motions=data["motions"])
    elif operation == "merge":
        incoming = validate(data["document"])
        require(zones(incoming["zones"]) == zones(doc["zones"]), "Wiring differs. Review before importing.")
        for name, raw in incoming["presets"].items():
            if name in defs:
                require(raw == defs[name], "Name conflict. Rename the existing preset first.")
                continue
            ids[name] = next((i for i in range(3, 256) if i not in ids.values()), None)
            defs[name] = raw
        if incoming["version"] == 2:
            if current["version"] == 1:
                doc.update(version=2, groups=incoming["groups"], motions={})
            require(incoming["groups"] == doc["groups"], "Logical map conflict. Review both exports.")
            if "originalMap" in incoming:
                require(doc.setdefault("originalMap",incoming["originalMap"]) == incoming["originalMap"],
                        "Original photo maps conflict. Keep both exports.")
            for key, value in incoming["motions"].items():
                require(doc["motions"].get(key, value) == value, "Animation name conflict.")
                doc["motions"][key] = value
    elif operation == "import":
        doc = data["document"]
    elif operation == "house":
        require(isinstance(data["presets"], dict) and bool(data["presets"]),
                "Include at least one named preset.")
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
    if operation in ("create","edit") and isinstance(data["preset"], dict) and (
            data["preset"].keys() & {"Favorite","Category","Tags","Targets","PixelLen","Segments","Sections"}) and doc["version"] == 1:
        doc.update(version=2, groups=initial_groups(zones(doc["zones"])), motions={})
    return validate(doc)


def snapshot(document, previous=None, operation=None):
    """Keep local identities outside the portable v1 document."""
    validate(document)
    old = previous["identities"] if previous else {}
    identities = {}
    seed = revision(document) if previous is None else None
    old_names = {v: k for k, v in previous["document"]["ids"].items()} if previous else {}
    for name, number in document["ids"].items():
        if previous is None:
            # Stable bootstrap for samples and legacy files before their first save.
            identity = revision([seed, name])[:32]
        elif operation == "edit":
            identity = old[old_names[number]]
        elif operation == "import":
            identity = uuid4().hex
        else:
            identity = old.get(name) or uuid4().hex
        identities[name] = identity
    return dict(document=document, identities=identities,
                generation=uuid4().hex if previous else "0"*32)


def validate_snapshot(record):
    require(isinstance(record, dict) and set(record) == {"document", "identities", "generation"},
            "Invalid library snapshot.")
    doc = validate(record["document"])
    ids = record["identities"]
    require(isinstance(ids, dict) and ids.keys() == doc["ids"].keys()
            and all(isinstance(v, str) and re.fullmatch("[0-9a-f]{32}", v)
                    for v in [record["generation"], *ids.values()])
            and len(set(ids.values())) == len(ids), "Invalid local identities.")
    return record


def unique_object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON field.")
    return result


class RecoveryRequired(LibraryError):
    pass


class LibraryStore:
    """The manifest replacement commits both pointers together."""
    def __init__(self, directory=None):
        self.directory = data_root() / ".simulator-data" if directory is None else Path(directory)

    def check(self):
        root = self.directory
        if root.is_symlink() or root.resolve() != root:
            raise LibraryError("Unsafe library directory.")
        if root.exists():
            info = root.lstat()
            require(stat.S_ISDIR(info.st_mode) and storage.safe_entry(info),
                    "Library directory must be private to the simulator account.")

    def _load(self, filename, limit):
        path = self.directory / filename
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit
                and storage.safe_entry(info), "Unsafe library file.")
        with os.fdopen(storage.open_read(path), "rb") as stream:
            return json.loads(stream.read().decode("utf-8"), object_pairs_hook=unique_object)

    def _record(self, backup):
        manifest = self.directory / "manifest.json"
        if manifest.exists() or manifest.is_symlink():
            refs = self._load("manifest.json", 256)
            require(isinstance(refs, dict) and set(refs) == {"current", "previous"} and
                    all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in refs.values()),
                    "Invalid library manifest.")
            key = refs["previous" if backup else "current"]
            record = validate_snapshot(self._load(key + ".json", 96*1024))
            require(revision(record) == key, "Library checksum mismatch.")
            return record
        require(not any((self.directory / name).exists() for name in ("library.legacy", "previous.legacy")),
                "Missing library manifest.")
        return snapshot(self._load("previous.json" if backup else "library.json", LIMIT))

    def read(self, backup=False):
        self.check()
        if not backup and (not self.directory.exists() or not any(self.directory.iterdir())):
            return snapshot(samples())
        try:
            return self._record(backup)
        except (ValueError, FileNotFoundError, RecursionError) as exc:
            if backup:
                raise LibraryError("No valid backup available.") from exc
            self.read(backup=True)
            raise RecoveryRequired("Restore the validated backup before editing.") from exc

    def _write(self, filename, data):
        stream = tempfile.NamedTemporaryFile(dir=self.directory, delete=False)
        temp = Path(stream.name)
        try:
            with stream:
                stream.write(encode(data))
                stream.flush()
                os.fsync(stream.fileno())
            # Native Windows requires the writer to close before a rename.
            storage.publish(temp, self.directory / filename)
        finally:
            temp.unlink(missing_ok=True)

    def _publish(self, old, new):
        refs = {"current": revision(new), "previous": revision(old)}
        for record in (old, new):
            name = revision(record) + ".json"
            if not (self.directory / name).exists():
                self._write(name, record)
            require(self._load(name, 96*1024) == record, "Snapshot verification failed.")
        self._write("manifest.json", refs)
        # Retire the old simulator files only after a durable migration. They
        # must never become authoritative again if the manifest disappears.
        for filename in ("library.json", "previous.json"):
            path = self.directory / filename
            if path.exists() and not path.is_symlink():
                storage.publish(path, path.with_suffix(".legacy"))
        # Only prune unreferenced generations after the new manifest is durable.
        for path in self.directory.iterdir():
            if re.fullmatch(r"[0-9a-f]{64}\.json", path.name) and path.stem not in refs.values():
                try:
                    path.unlink()
                except OSError:
                    # A later successful save can retry garbage collection.
                    continue

    def verify(self, record):
        require(self.read() == record, "Library changed on disk. Restart before editing.")

    def check_references(self, removed):
        # Avoid importing the live service into the offline process. Both
        # launchers use the library lock when updating a weekly plan.
        plans = self.directory.parent / ".companion-plans"
        if not plans.exists() and not plans.is_symlink():
            return
        LibraryStore(plans).check()
        for path in plans.iterdir():
            if not re.fullmatch("[a-f0-9]{64}", path.name):
                continue
            store = LibraryStore(path)
            store.check()
            file = path / "manifest.json"
            if file.exists() or file.is_symlink():
                plan = store._load("manifest.json", 32768)
                require(not any(rule["identity"] in removed for rule in plan["rules"]),
                        "A weekly schedule uses this preset. Reassign or remove its rule first.")

    def commit(self, old, new, *, recover=False):
        validate_snapshot(new)
        self.check()
        with storage.exclusive(self.directory):
            try:
                current = self.read()
            except RecoveryRequired:
                if not recover:
                    raise
                current = self.read(backup=True)
            else:
                require(not recover, "Storage changed. Restart and review.")
            require(current == old, "Library changed on disk. Restart before editing.")
            removed = set(old["identities"].values()) - set(new["identities"].values())
            if removed and not recover:
                self.check_references(removed)
            if not self.directory.exists() or not any(self.directory.iterdir()):
                # Never expose a half-initialized store on a failed first save.
                with tempfile.TemporaryDirectory(dir=self.directory.parent, prefix=".library-") as tmp:
                    staged = LibraryStore(tmp)
                    staged._publish(old, new)
                    storage.publish(staged.directory, self.directory, initial=True)
            else:
                self._publish(old, new)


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
