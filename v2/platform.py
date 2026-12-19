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
    automation_allowed = True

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
    def __init__(self, api, writable=False, *, simulated=False):
        super().__init__(api, set())
        self.writable = writable
        self.automation_allowed = simulated is True and not isinstance(api, EdgeAPI)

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
    from .archives import import_v1
    archive = center_backup.read(file)
    with engine.session() as s:
        import_v1(engine, s, archive, key)


def backup(engine, file):
    """Private, exclusive local archive. No vault credentials or application sessions."""
    from .archives import write_archive
    with engine.session() as s:
        write_archive(file, s, isinstance(engine.controller, Simulator))


def restore_household(engine, file):
    """Never modify a nonempty household or restore scheduling authority."""
    from .archives import read_archive, restore
    saved = read_archive(file, isinstance(engine.controller, Simulator))
    with engine.session() as s:
        restore(engine, s, saved)
