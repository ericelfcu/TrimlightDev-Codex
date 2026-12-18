"""Private, versioned cold backup and restore to a new directory only."""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import tempfile

import trimlight_library as lib
import trimlight_storage as storage
from trimlight_automation import Plans, validate as validate_plan

MAXIMUM = 4 * 1024 * 1024


def validate(payload):
    lib.require(isinstance(payload, dict) and set(payload) == {"version","current","previous","plans"}
                and type(payload["version"]) is int and payload["version"] == 1, "Invalid backup.")
    lib.validate_snapshot(payload["current"])
    lib.validate_snapshot(payload["previous"])
    lib.require(isinstance(payload["plans"], dict), "Invalid schedules.")
    for key, plan in payload["plans"].items():
        lib.require(re.fullmatch("[a-f0-9]{64}", key), "Invalid plan reference.")
        validate_plan(plan)
    return payload


def collect(root):
    store = lib.LibraryStore(root / ".simulator-data")
    store.check()
    plans = Plans(root / ".companion-plans")
    lib.LibraryStore(plans.path).check()
    with storage.exclusive(store.directory):
        current = store.read()
        has_previous = any((store.directory / f).exists() for f in ("manifest.json","previous.json"))
        previous = store.read(True) if has_previous else current
        saved = {}
        if plans.path.is_dir():
            for folder in plans.path.iterdir():
                if re.fullmatch("[a-f0-9]{64}", folder.name):
                    saved[folder.name] = plans.read(folder.name)
        if not store.directory.is_dir() or not any(store.directory.iterdir()):
            # A user can schedule the bundled examples before ever editing them.
            known = set(current["identities"].values())
            lib.require(saved and all(rule["identity"] in known or rule["identity"] == "off" or
                                      rule["identity"].startswith("native:") for plan in saved.values()
                                      for rule in plan["rules"]), "No matching library for backup.")
        return validate(dict(version=1, current=current, previous=previous, plans=saved))


def backup(root, file):
    payload = collect(root)
    raw = lib.encode(dict(payload=payload, checksum=lib.revision(payload)))
    lib.require(len(raw) <= MAXIMUM, "Backup exceeds size limit.")
    with os.fdopen(os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600), "wb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    lib.require(read(file) == payload, "Backup verification failed.")


def read(file):
    with os.fdopen(storage.open_read(file), "rb") as f:
        info = os.fstat(f.fileno())
        lib.require(stat.S_ISREG(info.st_mode) and storage.safe_entry(info) and info.st_nlink == 1
                    and info.st_size <= MAXIMUM, "Invalid backup file or permissions.")
        data = json.loads(f.read(MAXIMUM+1).decode(), object_pairs_hook=lib.unique_object)
    lib.require(set(data) == {"payload","checksum"} and lib.revision(data["payload"]) == data["checksum"],
                "Backup checksum mismatch.")
    return validate(data["payload"])


def restore(file, target):
    payload = read(file)
    lib.require(not target.exists() and not target.is_symlink() and target.parent.resolve() == target.parent,
                "Choose an unused private destination.")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "verified"
        stage.mkdir(mode=0o700)
        store = lib.LibraryStore(stage / ".simulator-data")
        store.directory.mkdir(mode=0o700)
        store._publish(payload["previous"], payload["current"])
        plans = Plans(stage / ".companion-plans")
        for key, plan in payload["plans"].items():
            plans.save(key, plan, lib.revision(plans.read(key)))
        lib.require(collect(stage) == payload, "Restore verification failed.")
        storage.publish(stage, target, initial=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("backup", "verify", "restore"))
    parser.add_argument("file", type=Path)
    parser.add_argument("--into", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "backup":
            backup(lib.data_root(), args.file)
        elif args.action == "restore":
            restore(args.file, args.into.absolute())
        else:
            read(args.file)
        print("Validated", args.action)
    except Exception:
        raise SystemExit("Operation blocked. Check file permissions, integrity and destination.") from None
