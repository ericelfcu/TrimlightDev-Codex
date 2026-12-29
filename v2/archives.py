"""Versioned private household archives. No browser-supplied paths or controller calls."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
import secrets
import stat
import tempfile

from flask import abort

import center_backup
import trimlight_library as lib
import trimlight_storage as storage

SCHEMA = 3
LIMIT = 80 * 1024 * 1024
NAME = re.compile(r"(?:before-schema-3|household|native-rules|before-native|before-automation)-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{16}\.json")


def require(ok, reason="Invalid household archive. Use the verified original."):
    if not ok:
        raise lib.LibraryError(reason)


def private_directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    require(path.resolve() == path and stat.S_ISDIR(info.st_mode) and storage.safe_entry(info),
            "Check access to the private backup directory.")
    return path


def filename(prefix):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{prefix}-{stamp}-{secrets.token_hex(8)}.json"


def parse(raw):
    def reject(_):
        raise lib.LibraryError("Invalid number")
    try:
        return json.loads(raw, object_pairs_hook=lib.unique_object, parse_constant=reject)
    except (RecursionError, ValueError):
        raise lib.LibraryError("Unreadable archive or duplicate keys.") from None


def validate_state(s):
    from .scheduling import validate
    from .engine import initial
    require(type(s) is dict and initial().keys() <= s.keys())
    require(type(s.get("schema", 2)) is int and s.get("schema", 2) in (2, SCHEMA),
            "Unrecognized household version. Keep this copy and use a matching build.")
    require(type(s["authority"]) is bool and type(s["revision"]) is int and s["revision"] >= 0)
    require(type(s["history"]) is list and type(s["owners"]) is dict and type(s["users"]) is dict)
    for name, u in s["users"].items():
        require(re.fullmatch("[a-z][a-z0-9_-]{2,31}", name) and type(u["admin"]) is bool)
        require(isinstance(u["token"], str) and isinstance(u["hash"], str) and u["hash"])
        require(type(u["favorites"]) is list and all(type(i) is str for i in u["favorites"]))
        require(type(u.get("disabled", False)) is bool)
        require(type(u.get("liveAccess",False)) is bool and type(u.get("scheduleAccess",False)) is bool)
        if "preferences" in u:
            from .settings import preferences
            require(type(u["preferences"]) is dict)
            preferences({}, u["preferences"])
    validate(s["plan"])
    if s["record"] is not None:
        lib.validate_snapshot(s["record"])
    ids = set(s["record"]["identities"].values()) if s["record"] else set()
    require(all(i in ids and owner in s["users"] for i,owner in s["owners"].items()))
    private = s.get("private", {})
    require(type(private) is dict and all(i in ids and type(flag) is bool and
            (not flag or i in s["owners"]) for i,flag in private.items()))
    require(all(all(i in ids and (not private.get(i) or s["owners"].get(i)==name)
                    for i in u["favorites"]) for name,u in s["users"].items()))
    require(not any(private.get(rule["identity"]) for rule in s["plan"]["rules"]))
    if "roofAnchors" in s:
        from .architecture import anchors
        require(bool(s["record"]))
        anchors(s["roofAnchors"],lib.zones(s["record"]["document"]["zones"])[-1]["End"])
    photos, shortcuts = s.get("photos", []), s.get("shortcuts", [])
    from .settings import PHOTO_LIMIT, valid_thumbnail
    require(type(photos) is list and len(photos)<=PHOTO_LIMIT and type(shortcuts) is list and len(shortcuts)<=32)
    if photos or shortcuts:
        from .settings import validate_photo, areas
        require(bool(s["record"]))
        doc = s["record"]["document"]
        for item in photos:
            validate_photo(item, doc)
        for item in shortcuts:
            lib.label(item["name"])
            members = item["groups"]
            require(type(members) is list and members and len(set(members)) == len(members) and
                    all(type(i) is int and 0<=i<len(areas(doc)) for i in members))
    thumbnails=s.get("thumbnails",{})
    require(type(thumbnails) is dict and len(thumbnails)<=PHOTO_LIMIT and
            all(re.fullmatch("[0-9a-f]{64}",k) and valid_thumbnail(v) for k,v in thumbnails.items()))
    designs, simulation = s.get("designs", {}), s.get("simulationOnly", {})
    require(type(designs) is dict and type(simulation) is dict and simulation.keys() <= designs.keys() <= ids)
    if designs:
        from .designer import compile_design
        for i, draft in designs.items():
            raw, report = compile_design(s["record"]["document"],draft,legacy=i in simulation)
            if "architecture" in draft:
                record=s["record"]
                name=next(n for n,k in record["identities"].items() if k==i)
                stored=record["document"]["presets"][name]
                require({k:v for k,v in stored.items() if k not in ("Description","Tags","Category","Favorite")} ==
                        {k:v for k,v in raw.items() if k!="Description"}, "Architectural preset differs from preview.")
            require((i in simulation) == (not report["compatible"]))
    if "archive" in s:
        center_backup.validate(s["archive"])
    return s


def read_archive(file, practice):
    info = file.lstat()
    require(stat.S_ISREG(info.st_mode) and storage.safe_entry(info))
    with os.fdopen(storage.open_read(file), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and storage.safe_entry(info) and
                info.st_nlink == 1 and info.st_size <= LIMIT)
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT)
    wrapped = parse(raw)
    require(type(wrapped) is dict and set(wrapped) == {"data","checksum"})
    data = wrapped["data"]
    require(type(data) is dict and set(data) == {"version","practice","state"})
    require(lib.revision(data) == wrapped["checksum"] and data["version"] == 2
            and data["practice"] is practice, "Checksum or environment mismatch.")
    return validate_state(data["state"])


def write_archive(file, s, practice):
    data = dict(version=2, practice=practice, state=validate_state(s))
    raw = lib.encode(dict(data=data, checksum=lib.revision(data)))
    require(len(raw) <= LIMIT, "Archive exceeds 80 MiB. Preserve the stopped household folder.")
    with os.fdopen(os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                           getattr(os, "O_BINARY", 0), 0o600), "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    require(lib.revision(read_archive(file, practice)) == lib.revision(s), "Backup verification failed.")


def snapshot(engine, s, prefix):
    from .platform import Simulator
    path = private_directory(engine.root / "backups")
    destination = path / filename(prefix)
    with tempfile.TemporaryDirectory(dir=path) as stage:
        source = Path(stage) / "verified"
        write_archive(source, s, isinstance(engine.controller, Simulator))
        require(not destination.exists() and not destination.is_symlink())
        storage.publish(source, destination)
        # Flush the containing directory before the database can move forward.
        # Windows storage.publish already uses MoveFileExW with WRITE_THROUGH.
        if os.name == "posix":
            for parent in (path, engine.root):
                fd = os.open(parent, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
    return destination.name


def upgrade(engine, s):
    """Caller owns the OS lock. Persist only after a verified pre-upgrade backup."""
    if s.get("schema") == SCHEMA and type(s["schema"]) is int:
        return
    if engine.db.execute("SELECT 1 FROM household WHERE id=1").fetchone() is None:
        s["schema"] = SCHEMA
        return
    validate_state(s)
    snapshot(engine, s, "before-schema-3")
    # Append-only schema. Omitted visibility keeps already shared designs shared.
    s.update(schema=SCHEMA)
    s.setdefault("private", {})
    s.setdefault("photos", [])
    engine.save(s)


def import_v1(engine, s, archive, key):
    from .platform import SIM, Simulator
    from .engine import digest
    require(not s["record"] and not s["authority"] and not s["pending"] and not s["pin"],
            "Household import requires an empty destination.")
    plans = archive["plans"]
    if not key and len(plans) == 1:
        key = next(iter(plans))
    require(key in plans if plans else not key, "Select the matching controller plan.")
    s.update(record=deepcopy(archive["current"]), archive=archive,
             plan=deepcopy(plans.get(key,s["plan"])), source=key, authority=False)
    if isinstance(engine.controller, Simulator):
        s.update(pin=SIM, review=digest(s["simulated"]))
    engine.note(s, "Migration copied. Review controller, wiring and schedules.")
    engine.save(s)


def restore(engine, s, saved):
    require(not (s["revision"] or s["users"] or s["record"] or s["authority"] or s["pending"] or s["pin"]),
            "Restore to an empty destination only.")
    s.update(deepcopy(saved))
    s.pop("matter", None)  # A copied household does not authorize a previous fabric.
    s.update(schema=SCHEMA, automatic=False, fallback=None, retryAt=None, recalculate=False, authority=False, hostApproval=None, piApproval=None, isolation=None, review=None, held="Restored paused. Review state and ownership.")
    engine.note(s, "Household copied from backup")
    engine.save(s)


def info(engine):
    path = engine.root / "backups"
    if not path.exists():
        return {"backups":[]}
    return {"backups":sorted((f.name for f in private_directory(path).iterdir()
                              if NAME.fullmatch(f.name) and stat.S_ISREG(f.lstat().st_mode)), reverse=True)}


def command(e, s, b, user, mode):
    from .platform import Simulator, Physical
    from .engine import Engine
    if s["users"][user]["admin"] is not True:
        abort(403)
    op = b["op"]
    if op == "import":
        raw = b["archive"]
        require(isinstance(raw, str) and len(raw.encode()) <= center_backup.MAXIMUM,
                "Select the original V1 archive, up to 4 MiB.")
        obj = parse(raw)
        require(type(obj) is dict and set(obj)=={"payload", "checksum"}
                and lib.revision(obj["payload"]) == obj["checksum"], "Invalid V1 checksum.")
        return import_v1(e, s, center_backup.validate(obj["payload"]), b.get("plan"))
    if op == "backup":
        return dict(id=snapshot(e,s,"household"),
                    message="Verified private backup saved on this host. Keep a separate protected copy.")
    name = b["id"]
    require(op in ("verify","recover") and isinstance(name,str) and NAME.fullmatch(name))
    practice = isinstance(e.controller, Simulator)
    saved = read_archive(private_directory(e.root / "backups") / name, practice)
    if op == "verify":
        return dict(id=name, message="Verified checksum, version, accounts, schedules and library.")
    require(b.get("confirm") is True, "Confirm separate recovery.")
    folder = e.root / ("recovery-" + secrets.token_hex(8))
    folder.mkdir(mode=0o700)
    # Recovery rehearsals never inherit a live API, listener, timer or scheduling authority.
    copy = Engine(folder / ("practice" if practice else "edge"),
                  Simulator() if practice else Physical(None))
    with copy.session() as state:
        restore(copy, state, saved)
    with copy.session() as state:
        require(not state["authority"] and state["review"] is None)
        for field in ("record","users","plan","photos","owners","private","simulated"):
            require(state.get(field) == saved.get(field))
    return dict(id=name, message=f"Recovered and checked a separate paused copy in {folder.name}. Original unchanged.")
