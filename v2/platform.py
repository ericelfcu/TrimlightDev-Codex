"""Private instance, one serialized controller, no native configuration writers."""
from copy import deepcopy
import getpass
import warnings
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import center_backup
import trimlight_library as lib
from trimlight_edge import Controller, EdgeAPI, fingerprint, EdgeError
from trimlight_safety import require_live
from trimlight_simulator import pattern
from .engine import Engine, safe

SIM = fingerprint("local-v2")


class Simulator:
    def bind(self, state, save):
        self.state, self.save = state, save
        if state["simulated"] is None:
            state["simulated"] = dict(switchState=0, currentEffect=pattern([0xffffff]), effects=[],
                                      daily=[dict(id=i, enable=False) for i in range(2)], calendar=[])

    def devices(self):
        return [dict(key=SIM, name="Practice lights", online=True)]

    def read(self):
        return {}, deepcopy(self.state["simulated"])

    def apply(self, row, data, target, native):
        data["switchState"] = target["mode"]
        if target["mode"] == 1:
            data["currentEffect"] = target["effect"]
        self.state["simulated"] = data
        self.save(self.state)
        return data


class GuardedAPI(EdgeAPI):
    """Also protect calendar and wiring during the existing multi-step ACT flow."""
    guard = None

    def read(self, device):
        data = super().read(device)
        if self.guard is not None and (not safe(data) or settings(data) != self.guard):
            raise EdgeError("Controller ownership changed")
        return data


def settings(data):
    return lib.revision([data.get(k) for k in ("daily","calendar","effects","ports","colorOrder","ic")])


class Physical(Controller):
    def __init__(self, api, writable=False):
        super().__init__(api, set())
        self.writable = writable

    def bind(self, s, save):
        self.pins = {s["pin"]} if s["pin"] else set()

    def apply(self, row, data, target, native):
        if not self.writable or not safe(data):
            raise EdgeError("Observation only or native timer active")
        self.api.guard = settings(data)
        try:
            return super().apply(row, data, target, native)
        finally:
            self.api.guard = None


def vault():
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring
        raw = WinVaultKeyring().get_password("Trimlight V2", "edge")
    else:
        raw = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "edge").read_bytes()
    client, secret = json.loads(raw)
    return client, secret


def enroll():
    require_live()
    if not sys.stdin.isatty():
        raise ValueError("Interactive enrollment required")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        client = getpass.getpass("Client ID: ")
        secret = getpass.getpass("Client secret: ")
    if not re.fullmatch(r"[!-~]{1,256}", client) or not 1 <= len(secret) <= 2048:
        raise ValueError("Invalid credentials")
    raw = json.dumps([client, secret])
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring
        WinVaultKeyring().set_password("Trimlight V2", "edge", raw)
    else:
        dest = Path("/etc/credstore.encrypted/trimlight-v2")
        dest.parent.mkdir(mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as work:
            tmp = Path(work) / "edge"
            subprocess.run(["systemd-creds","encrypt","--name=edge","-",str(tmp)],
                           input=raw.encode(), check=True)
            os.replace(tmp, dest)


def open_engine(root, mode):
    if mode == "practice":
        return Engine(root / "practice", Simulator())
    require_live()
    if mode not in ("observe", "control") or os.environ.get("SSLKEYLOGFILE"):
        raise ValueError("Invalid environment")
    os.environ["TRIMLIGHT_LIVE"] = "1"
    engine = Engine(root / "edge", Physical(GuardedAPI(keys=vault), mode == "control"))
    if mode == "observe":
        with engine.session() as state:
            if state["authority"]:
                state["authority"] = False
                engine.save(state)
    return engine


def migrate(engine, file, key):
    """Cold, one-way copy into a fresh household. Preserve all other plans for export."""
    if file.stat().st_size > center_backup.MAXIMUM:
        raise ValueError("Archive too large")
    archive = center_backup.read(file)
    with engine.session() as s:
        if s["record"] or s["authority"] or s["pending"] or s["pin"]:
            raise ValueError("Migration needs an empty destination")
        if archive["plans"] and key not in archive["plans"]:
            raise ValueError("Choose a plan from the archive")
        plan = archive["plans"].get(key, s["plan"])
        s.update(record=archive["current"], archive=archive, plan=plan, source=key)
        if isinstance(engine.controller, Simulator):
            s["pin"] = SIM
        engine.note(s, "Migration copied. Review controller, wiring and schedules.")
        engine.save(s)


def backup(engine, file):
    """Local administrator operation. Never mix system credentials into household archives."""
    with engine.session() as s:
        data = dict(version=2, practice=isinstance(engine.controller, Simulator), state=s)
        raw = lib.encode(dict(data=data, checksum=lib.revision(data)))
        with os.fdopen(os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                               getattr(os, "O_BINARY", 0), 0o600), "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())


def restore_household(engine, file):
    """Restore only a trusted V2 local backup, never controller configuration."""
    import trimlight_week as week
    import trimlight_storage as storage
    with os.fdopen(storage.open_read(file),"rb") as stream:
        info=os.fstat(stream.fileno())
        if not storage.safe_entry(info) or info.st_nlink!=1 or info.st_size>32*1024*1024:
            raise ValueError("Use a private archive")
        wrapped=json.load(stream,object_pairs_hook=lib.unique_object)
    data=wrapped["data"]
    if (lib.revision(data)!=wrapped["checksum"] or data["version"]!=2
            or data["practice"] is not isinstance(engine.controller,Simulator)):
        raise ValueError("Wrong archive or environment")
    saved=data["state"]
    week.validate(saved["plan"])
    if saved["record"]:
        lib.validate_snapshot(saved["record"])
    with engine.session() as s:
        if s["revision"] or s["users"] or s["record"]:
            raise ValueError("Restore to an empty destination only")
        s.update(saved)
        s.update(authority=False,review=None,held="Restored paused. Review state and ownership.")
        engine.note(s,"Household copied from backup")
        engine.save(s)
