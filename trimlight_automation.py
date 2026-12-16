"""Local weekly plans only. No native controller schedule mutation."""
import json
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import stat
import tempfile

import trimlight_library as lib
import trimlight_storage as storage
from trimlight_edge import check
from trimlight_week import active, next_change, validate as validate_week


def validate(plan):
    try:
        return validate_week(plan)
    except lib.LibraryError as error:
        check(False, str(error))


class Plans:
    """One validated document per controller. The caller holds the storage lock."""
    def __init__(self, path=None):
        self.path = lib.data_root() / ".companion-plans" if path is None else path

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
        self.publish(directory,"manifest.json",plan)

    def recent(self,key):
        directory = self.directory(key)
        try:
            events = lib.LibraryStore(directory)._load("execution.json",16384)
        except FileNotFoundError:
            return []
        check(type(events) is list and len(events)<=32 and all(
            type(e) is dict and e.keys()=={"time","message"} and
            all(type(v) is str and len(v)<=160 for v in e.values()) for e in events),
            "Review schedule history storage.")
        return events

    def log(self,key,result):
        event = dict(time=datetime.now(timezone.utc).isoformat(timespec="seconds"),message=result)
        self.publish(self.directory(key),"execution.json",[event]+self.recent(key)[:31])

    @staticmethod
    def publish(directory,name,plan):
        file = tempfile.NamedTemporaryFile(dir=directory, delete=False)
        temp = Path(file.name)
        try:
            with file:
                file.write(lib.encode(plan))
                file.flush()
                os.fsync(file.fileno())
            storage.publish(temp, directory / name)
        finally:
            temp.unlink(missing_ok=True)
