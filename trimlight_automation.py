"""Local weekly plans only. No native controller schedule mutation."""
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import trimlight_library as lib
import trimlight_storage as storage
from trimlight_edge import check
from trimlight_simulator import bounded


def minutes(value):
    check(isinstance(value, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value, re.ASCII),
          "Use 24-hour HH:MM times.")
    return int(value[:2]) * 60 + int(value[3:])


def timezone(name):
    # Limit lookups to IANA names. Never allow relative paths or arbitrary files.
    check(isinstance(name, str) and len(name) <= 64 and re.fullmatch(r"[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*", name),
          "Invalid IANA time zone.")
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        raise lib.LibraryError("Unknown time zone. Install tzdata or correct the IANA name.") from None


def occurrences(rule):
    start, end = minutes(rule["start"]), minutes(rule["end"])
    length = (end-start) % 1440
    check(length > 0, "Start and end must differ.")
    for day in rule["days"]:
        yield bounded(day, 6)*1440 + start, length


def validate(plan):
    check(isinstance(plan, dict) and set(plan) == {"zone","owner","rules"}, "Invalid plan.")
    check(plan["owner"] in ("native","dashboard"), "Select a schedule owner.")
    timezone(plan["zone"])
    rules = plan["rules"]
    check(isinstance(rules, list) and len(rules) <= 32, "Use up to 32 weekly rules.")
    occupied = set()
    for rule in rules:
        check(isinstance(rule, dict) and set(rule) == {"days","start","end","identity","enabled"}
              and type(rule["enabled"]) is bool and isinstance(rule["identity"], str)
              and re.fullmatch("[0-9a-f]{32}", rule["identity"]), "Invalid weekly rule.")
        days = rule["days"]
        check(isinstance(days, list) and 1 <= len(days) <= 7 and all(type(d) is int for d in days)
              and len(set(days)) == len(days), "Choose distinct weekdays.")
        for start, length in occurrences(rule):
            if rule["enabled"]:
                for minute in range(start, start+length):
                    key = minute % 10080
                    check(key not in occupied, "Enabled schedule windows overlap.")
                    occupied.add(key)
    return plan


def active(plan, now):
    local = now.astimezone(timezone(plan["zone"]))
    minute = local.weekday()*1440 + local.hour*60 + local.minute
    for i, rule in enumerate(plan["rules"]):
        if rule["enabled"]:
            for start, length in occurrences(rule):
                elapsed = (minute-start) % 10080
                if elapsed < length:
                    return i, (local - timedelta(minutes=elapsed)).date().isoformat()
    return None


def next_change(plan, now):
    """Walk actual UTC minutes so gaps and repeated wall times follow active()."""
    if not any(rule["enabled"] for rule in plan["rules"]):
        return None
    zone = timezone(plan["zone"])
    slots = [None] * 10080
    for index, rule in enumerate(plan["rules"]):
        if rule["enabled"]:
            for start, length in occurrences(rule):
                for offset in range(length):
                    slots[(start+offset) % 10080] = index
    cursor = now.replace(second=0, microsecond=0)
    for step in range(8*1440+1):
        local = cursor.astimezone(zone)
        index = slots[local.weekday()*1440 + local.hour*60 + local.minute]
        if step and index != previous:
            return dict(time=local.isoformat(timespec="minutes"),
                        identity=plan["rules"][index]["identity"] if index is not None else None)
        previous = index
        cursor += timedelta(minutes=1)


class Plans:
    """One validated document per controller. The caller holds the storage lock."""
    def __init__(self, path=Path(__file__).resolve().parent / ".companion-plans"):
        self.path = path

    def directory(self, key):
        check(re.fullmatch("[a-f0-9]{64}", key), "Invalid controller selection.")
        lib.LibraryStore(self.path).check()
        directory = self.path / key
        lib.LibraryStore(directory).check()
        return directory

    def read(self, key):
        directory = self.directory(key)
        file = directory / "manifest.json"
        if not file.exists() and not file.is_symlink():
            return dict(owner="native", zone="America/Chicago", rules=[])
        info = file.lstat()
        check(stat.S_ISREG(info.st_mode) and storage.safe_entry(info), "Unsafe plan file.")
        with os.fdopen(storage.open_read(file), "rb") as stream:
            info = os.fstat(stream.fileno())
            check(info.st_size <= 32768 and info.st_nlink == 1, "Unsafe plan file.")
            try:
                return validate(json.load(stream, object_pairs_hook=lib.unique_object))
            except RecursionError:
                raise lib.LibraryError("Invalid local schedule.") from None

    def save(self, key, plan, expected):
        validate(plan)
        check(lib.revision(self.read(key)) == expected, "Schedule changed. Refresh and review.")
        directory = self.directory(key)
        for folder in (self.path, directory):
            if not folder.exists():
                folder.mkdir(mode=0o700)
                if os.name == "posix":
                    fd = os.open(folder.parent, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
                    try:
                        os.fsync(fd)
                    finally:
                        os.close(fd)
        file = tempfile.NamedTemporaryFile(dir=directory, delete=False)
        temp = Path(file.name)
        try:
            with file:
                file.write(lib.encode(plan))
                file.flush()
                os.fsync(file.fileno())
            storage.publish(temp, directory / "manifest.json")
        finally:
            temp.unlink(missing_ok=True)
