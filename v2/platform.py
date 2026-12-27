"""Private instance, one serialized controller, no native configuration writers."""
from copy import deepcopy
import getpass
import warnings
import time
from trimlight_edge import (ActivationError, BeforeDispatch, TransportFailure, stage,
                            state_hash, clean_effect, playback, bounded, check)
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
        if self.guard is not None and (not manual_state(data) or settings(data) != self.guard):
            raise EdgeError("Controller ownership changed")
        return data


def settings(data):
    return lib.revision([data.get(k) for k in ("daily","calendar","effects","ports","colorOrder","ic","state","combinedEffect","overlayEffects","fwVersionName")])


class ModeUnconfirmed(ActivationError):
    """Only stale/unavailable reads. No evidence of competing playback, no effect sent."""


class Physical(Controller):
    def __init__(self, api, writable=False, *, simulated=False):
        super().__init__(api, set())
        self.pi_scheduler = False
        self.writable = writable
        self.automation_allowed = simulated is True and not isinstance(api, EdgeAPI)

    @property
    def manual_only(self):
        return not self.automation_allowed

    def bind(self, s, save):
        self.pins = {s["pin"]} if s["pin"] else set()

    def transition(self, device, data, target, activate, log):
        """One update. Poll only old, unchanged playback or unavailable reads."""
        mode=target["mode"]
        before=state_hash(data)
        guard=settings(data)
        expected=state_hash(dict(data,switchState=mode))
        try:
            sent=time.monotonic()
            self.api.mode(device,mode)
            # EdgeAPI only returns after HTTP 200 and an integer API code of 0.
            log(f"ACT-02 mode {mode} · API accepted · {int((time.monotonic()-sent)*1000)} ms · playback unverified")
        except Exception as exc:
            rejected=isinstance(exc,EdgeError) and str(exc).startswith(("Cloud rejected request (code ","Authentication failed."))
            why=("Request rejected" if rejected else "Request not dispatched" if isinstance(exc,BeforeDispatch)
                 else "Delivery uncertain")
            raise ActivationError("ACT-02 mode switch",exc,why+". No effect sent.",not isinstance(exc,BeforeDispatch)) from None
        deadline=time.monotonic()+20
        last="verification deadline"
        for attempt,delay in enumerate((2,1,1,2,2,2),1):
            self.pause(delay)
            if time.monotonic()>=deadline:
                break
            try:
                current=self.api.read(device)
            except Exception as exc:
                if isinstance(exc,BeforeDispatch):
                    reason="read preparation failed"
                elif isinstance(exc,OSError) or (isinstance(exc,TransportFailure) and
                        exc.kind in ("TimeoutError","ConnectionError","OSError","HTTPException")):
                    reason="transport or response unavailable"
                elif isinstance(exc,EdgeError) and str(exc)=="Cloud service unavailable or request refused.":
                    reason="cloud read unavailable"
                elif isinstance(exc,EdgeError) and str(exc).startswith(("Authentication failed.","Cloud rejected request (code ")):
                    reason="read rejected"
                elif isinstance(exc,EdgeError) and str(exc)=="Controller ownership changed":
                    reason="configuration or native rules changed"
                elif isinstance(exc,EdgeError) and str(exc)=="Controller identity mismatch.":
                    reason="identity mismatch"
                else:
                    reason="invalid controller response"
                log(f"ACT-03 read {attempt} · {reason}")
                if reason in ("transport or response unavailable","cloud read unavailable"):
                    last=reason
                    continue
                raise ActivationError("ACT-03 mode readback",exc,reason+". No effect sent.",True) from None
            with stage("ACT-03 mode readback","Unexpected mode or changed configuration. No effect sent.",attempted=True):
                if not manual_state(current):
                    log(f"ACT-03 read {attempt} · incomplete mode or native data")
                elif settings(current)!=guard:
                    log(f"ACT-03 read {attempt} · configuration changed")
                elif current["switchState"]!=mode and state_hash(current)!=before:
                    log(f'ACT-03 read {attempt} · competing playback in mode {current["switchState"]}')
                check(manual_state(current) and settings(current)==guard,"Configuration changed")
                if current["switchState"]!=mode:
                    check(state_hash(current)==before,"Conflicting playback")
                    last="unchanged prior mode"
                    log(f"ACT-03 read {attempt} · {last}")
                    continue
                if mode==1 and not activate:
                    playback(current)
            if activate:
                with stage("ACT-04 P4-1 playback","Manual confirmed but playback changed. No effect sent.",attempted=True):
                    check(state_hash(current)==expected,"Playback conflict")
            if time.monotonic()>=deadline:
                last="late response"
                break
            log(f"ACT-03 read {attempt} · verified mode {mode}")
            return current
        raise ModeUnconfirmed("ACT-03 mode readback",EdgeError(),
                              "Verification expired · "+last+". No effect sent.",True)

    def apply(self, row, data, target, native, *, scheduled=False, isolated=False,
              log=lambda message:None, fresh=lambda:True):
        if scheduled and (not self.pi_scheduler or not (manual_state(data) if isolated else safe(data)) or target["mode"] not in (0,1)):
            raise EdgeError("Unsafe scheduled transition")
        if not scheduled and not self.pi_scheduler and self.manual_only and target["mode"] == 1 and target["effect"] != "resume" and data["switchState"] != 1:
            raise EdgeError("Explicit Manual transition required")
        if not self.writable or not (manual_state(data) if self.manual_only else safe(data)):
            raise EdgeError("Observation only or native timer active")
        self.api.guard = settings(data)
        try:
            switching=data["switchState"]!=target["mode"]
            activate=target["mode"]==1 and target["effect"]!="resume"
            if switching:
                with stage("ACT-01 initial validation"):
                    bounded(target["mode"],2)
                    if activate:
                        clean_effect(data["currentEffect"])
                        if native is None:
                            clean_effect(target["effect"])
                        else:
                            bounded(native,255)
                    check(fresh(),"Event expired")
                data=self.transition(row["id"],data,target,activate,log)
                if not activate:
                    return data
            try:
                with stage("ACT-05 freshness","Event expired. No effect sent.",attempted=switching):
                    check(fresh(),"Event expired")
                return super().apply(row, data, target, native)
            except ActivationError as exc:
                if switching:
                    exc.attempted=True
                raise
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
        store = WinVaultKeyring()
        if store.get_password("Trimlight V2", "edge") is not None:
            if input("Replace this Windows user's existing V2 credential? Type REPLACE: ") != "REPLACE":
                raise SystemExit("Enrollment cancelled. Credential unchanged.")
        store.set_password("Trimlight V2", "edge", raw)
    else:
        dest = Path("/etc/credstore.encrypted/trimlight-v2")
        dest.parent.mkdir(mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as work:
            tmp = Path(work) / "edge"
            subprocess.run(["systemd-creds","encrypt","--with-key=host","--name=edge","-",str(tmp)],
                           input=raw.encode(), check=True)
            os.replace(tmp, dest)


def open_engine(root, mode, *, pi_scheduler=False):
    if mode == "practice":
        return Engine(root / "practice", Simulator())
    require_live()
    if mode not in ("observe", "control") or os.environ.get("SSLKEYLOGFILE"):
        raise ValueError("Invalid environment")
    os.environ["TRIMLIGHT_LIVE"] = "1"
    device = Physical(GuardedAPI(keys=vault), mode == "control")
    device.pi_scheduler = pi_scheduler and mode == "control"
    engine = Engine(root / "edge", device)
    with engine.session() as state:
        if (device.pi_scheduler and state["authority"] and state.get("isolation")
                and not state.get("trial") and not state.get("automatic")):
            state["automatic"]=True
            engine.save(state)
        if not state["authority"] and state["review"] and not (device.pi_scheduler and state.get("hostApproval")):
            state.update(authority=False, review=None, playback=None, conflict=True,
                         held="Review the live controller before any command.")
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


def manual_state(data):
    """Manual access accepts known native rules without taking ownership."""
    rows = data.get("daily")
    return (type(rows) is list and len(rows)==2 and
            all(type(r) is dict and type(r.get("id")) is int and
                type(r.get("enable")) is bool for r in rows) and
            {r["id"] for r in rows} == {0,1} and
            type(data.get("calendar")) is list and
            all(type(r) is dict for r in data["calendar"]) and
            type(data.get("effects")) is list and
            type(data.get("switchState")) is int and data["switchState"] in (0,1,2))


def wiring(s, data):
    zones = lib.zones(s["record"]["document"]["zones"])
    ports = data.get("ports")
    if (not isinstance(ports,list) or not ports or
            not all(type(p) is dict and all(type(p.get(k)) is int for k in ("id","start","end"))
                    and 1 <= p["start"] <= p["end"] for p in ports)
            or len({p["id"] for p in ports}) != len(ports)
            or not any(p["start"]==1 and p["end"]>=zones[-1]["End"] for p in ports)):
        return None
    return lib.revision([s["pin"],zones,ports,data.get("ic"),data.get("colorOrder")])


def prepare_live(root, archive):
    """Offline one-way copy from a trusted practice backup. Never open the vault."""
    from .archives import read_archive, restore, validate_state
    import secrets
    saved = read_archive(archive, True)
    lib.require(saved["record"] and not saved["pending"] and
                any(u["admin"] and not u.get("disabled") for u in saved["users"].values()),
                "Resolve pending practice commands and check administrator access first.")
    saved.update(simulated=None, pin=None, review=None, playback=None, manual=None,
                 pending=None, activeIdentity=None, playbackOwner=None, devices=[],
                 native=[], nativeRaw=[], conflict=True, cursor=0, baseline=None,
                 authority=False, approvedWiring=None)
    for u in saved["users"].values():
        u.pop("liveAccess",None)
        u["token"] = secrets.token_hex(16)
    validate_state(saved)
    dest = root / "edge"
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    engine = Engine(dest, Physical(None))
    with engine.session() as state:
        restore(engine, state, saved)
