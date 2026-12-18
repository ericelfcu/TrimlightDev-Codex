"""Opt-in dashboard integration. No credential reads, network or timers on import."""
from collections import deque
from datetime import datetime, timezone
import os
import re
import secrets
import threading

from flask import jsonify

import trimlight_automation as automation
import trimlight_library as lib
import trimlight_storage as storage
from trimlight_edge import (ActivationError, Controller, EdgeAPI, EdgeError, active_native,
                            check, clean_effect, native_hash, stage,
                            compile_live, enabled, paint, playback, state_hash)
from trimlight_offline import _dashboard, exact_fields, request_object
from trimlight_safety import offline
from trimlight_simulator import bounded


def manual(effect):
    return dict(mode=1, effect=effect)


def preset(record, identity):
    names = [n for n, value in record["identities"].items() if identity == value]
    check(len(names) == 1, "Preset no longer exists. Review the library and schedule.")
    doc = record["document"]
    return compile_live(doc["presets"][names[0]], lib.zones(doc["zones"]))


def native_effects(data):
    result = {}
    for effect in data.get("effects") or []:
        if not isinstance(effect, dict):
            continue
        i = effect.get("id")
        if type(i) is int and 0 <= i <= 255:
            check(i not in result, "Ambiguous native effect.")
            result[i] = effect
    return result


def scheduled_target(record, rule, data):
    identity = rule["identity"]
    if identity == "off":
        return dict(mode=0,effect=None), None
    if identity.startswith("native:"):
        _, number, digest = identity.split(":")
        number = int(number)
        saved = native_effects(data).get(number)
        check(saved and lib.revision(saved) == digest,
              "Controller preset changed. Select its reviewed definition again.")
        return manual(clean_effect(saved)), number
    effect = preset(record,identity)
    if "brightness" in rule:
        effect = clean_effect(dict(effect,brightness=rule["brightness"]))
    return manual(effect), None


def native_entry(number, saved, layout):
    """Project a reviewed device/get entry, without exposing arbitrary API fields."""
    name = saved.get("name")
    entry = dict(id=number, name=name if isinstance(name,str) else str(number),
                 playable=False, local=None)
    try:
        effect = clean_effect(saved)
    except (ValueError, EdgeError):
        missing = [k for k in ("category","mode","speed","brightness") if k not in saved]
        if saved.get("category")==0:
            missing.extend(k for k in ("pixelLen","reverse") if k not in saved)
        elif saved.get("category")==1 and not saved.get("pixels"):
            missing.append("pixels")
        entry["reason"] = ("Missing " + ", ".join(missing) if missing else
                           "Unsupported mode, animation settings or incomplete color segments")
        return entry
    entry["playable"] = True
    entry["scheduleID"] = f"native:{number}:{lib.revision(saved)}"
    # Unknown settings cannot be assumed to be metadata for an editable copy.
    if saved.keys() - effect.keys() - {"id", "name"}:
        return entry
    local = dict(Mode=effect["mode"], Speed=effect["speed"], Brightness=effect["brightness"])
    if effect["category"] == 0:
        local.update(Type="Builtin", PixelLen=effect["pixelLen"], Reverse=effect["reverse"])
    else:
        if any(p.keys() - {"index","color","count","disable"} for p in saved["pixels"]):
            return entry
        pixels = effect["pixels"]
        local.update(Type="Pattern", Colors=[f'#{p["color"]:06X}' for p in pixels])
        if all(p["count"] == pixels[0]["count"] and not p["disable"] for p in pixels):
            local["BulbsPerColor"] = pixels[0]["count"]
        else:
            local["Segments"] = [[p["count"],p["disable"]] for p in pixels]
    if compile_live(local, layout) == effect:
        entry["local"] = local
    return entry


FIELDS = {
    "validate": ("plan",),
    "info": (), "discover": (), "connect": ("key",), "disconnect": (), "status": (),
    "pause": (), "arm": (), "save": ("plan",), "restore": (), "forget": (), "resume": (),
    "mode": ("mode",), "preset": ("identity",), "native": ("id",),
    "brightness": ("brightness",), "zones": ("changes",),
    "builtin": ("mode","speed","brightness","pixelLen","reverse"),
}


class Companion:
    def __init__(self, controller, plans):
        self.edge = controller
        self.plans = plans
        self.manual_disconnect = False
        self.session = secrets.token_hex(16)
        self.armed = None
        self.backup = self.last = self.original_settings = None
        self.note = "Automation paused."
        self.disabled = False
        self.trusted = None
        self.generation = 0
        self.history = deque(maxlen=32)

    def available(self):
        if offline() or os.environ.get("TRIMLIGHT_LIVE") != "1":
            self.disabled = True
        return not self.disabled

    def register(self, app, store, lock, adapter):
        self.store, self.lock, self.adapter = store, lock, adapter

        @app.errorhandler(EdgeError)
        def rejected(error):
            return jsonify(error=str(error)), 409

        @app.get("/edge/changes")
        def changes():
            with lock:
                sim = adapter()
                return jsonify(generation=self.generation, revision=sim.revision if sim else None,
                               session=self.session)

        @app.post("/edge/api/<operation>")
        def operation(operation):
            data = request_object()
            fields = FIELDS[operation]
            if operation != "info":
                fields += ("session",)
            if operation not in ("info","discover","connect","disconnect","status","pause","validate"):
                fields += ("state","revision","planRevision","confirm")
            if operation == "disconnect" and self.shared:
                fields += ("generation",)
            exact_fields(data, fields)
            if "confirm" in fields:
                check(data["confirm"] is True, "Review and confirm the operation.")
            with lock:
                if self.mobile:
                    self.mobile.recheck()
                check(self.available(), "Live access disabled.")
                if operation != "info":
                    check(data["session"] == self.session, "Connection changed. Reload this page.")
                if operation == "disconnect":
                    if self.shared:
                        check(data["generation"] == self.generation, "State changed. Review before disconnecting.")
                    self.manual_disconnect = True
                    self.pause("Disconnected. No lighting change sent.")
                    self.edge.selected = None
                    self.session = secrets.token_hex(16)
                    self.backup = self.last = self.original_settings = None
                    return jsonify(session=self.session)
                if operation == "pause":
                    self.pause("Paused. Current lights left unchanged.")
                    return jsonify(message=self.note)
                sim = adapter()
                if operation == "info":
                    return jsonify(family=getattr(self,"family_url",None),session=self.session, key=self.edge.selected, armed=bool(self.armed),
                                   shared=self.shared, generation=self.generation, backup=self.backup is not None,
                                   recovery=sim is None, note=self.note)
                check(sim is not None, "Recover the local library first.")
                if operation == "discover":
                    return jsonify(devices=self.edge.devices(), layout=lib.revision(sim.zones))
                if operation == "connect":
                    check(self.edge.selected is None and data["key"] in self.edge.pins,
                          "Disconnect first and select a locally approved controller.")
                    self.edge.selected = data["key"]
                    try:
                        result = self.status(sim)
                    except Exception:
                        self.edge.selected = None
                        raise
                    self.session = secrets.token_hex(16)
                    return jsonify(**dict(result, session=self.session))
                if operation == "validate":
                    try:
                        automation.validate(data["plan"])
                    except EdgeError as error:
                        return jsonify(problem=str(error))
                    return jsonify(problem=None)
                if operation == "status":
                    return jsonify(**self.status(sim))
                with storage.exclusive(store.directory):
                    store.verify(sim.record)
                    try:
                        result = self.execute(sim, operation, data)
                    except ActivationError as error:
                        self.record(str(error))
                        raise
                    self.record(operation + " · " + result["message"])
                    return jsonify(**result)

    def record(self, message):
        self.history.appendleft(dict(time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                     message=message))

    def limits(self, sim):
        blocked = {}
        for name, raw in sim.document["presets"].items():
            try:
                compile_live(raw, sim.zones)
            except (EdgeError, ValueError):
                blocked[name] = "Preview only · motion with partial coverage or more than 30 segments"
        return blocked

    def remember(self, actual, data):
        if self.backup is None:
            self.backup = actual
            self.original_settings = native_hash(data)

    def can_resume(self, data):
        return (self.backup is not None and self.last != state_hash(data)
                and all(isinstance(data.get(k), list) for k in ("daily", "effects"))
                and native_hash(data) == self.original_settings)

    def review_token(self, data):
        # Include local changes even if playback returns to an identical value.
        return lib.revision([self.generation, state_hash(data)]) if self.shared else state_hash(data)

    def status(self, sim):
        row, data = self.edge.read()
        plan = self.plans.read(self.edge.selected)
        actual = playback(data)
        # Mirror ACT-01 without sending a mode switch. A separate authorized
        # Manual action can establish a readable baseline on some controllers.
        needs_manual = False
        if actual["mode"] != 1:
            try:
                clean_effect(data.get("currentEffect"))
                needs_manual = not all(isinstance(data.get(k), list) for k in ("daily", "effects"))
            except (ValueError, EdgeError):
                needs_manual = True
        native = native_effects(data)
        rows = data.get("effects")
        references = []
        for i, effect in enumerate(rows if isinstance(rows,list) else []):
            saved = effect if isinstance(effect,dict) else {}
            uid = saved.get("id")
            if type(uid) is int and uid in native:
                continue
            references.append(dict(name=saved.get("name") if isinstance(saved.get("name"),str)
                                   else f"Unnamed entry {i+1}",
                                   id=uid if type(uid) in (str,int) else None,
                                   playable=False,local=None,reference=True,
                                   reason="Missing ID or unsupported ID format or range"))

        matches = []
        if actual["mode"] == 1:
            for name, raw in sim.document["presets"].items():
                try:
                    if compile_live(raw, sim.zones) == actual["effect"]:
                        matches.append(name)
                except (EdgeError, ValueError):
                    pass
        upcoming = automation.next_change(plan, datetime.now(timezone.utc))
        try:
            executions = self.plans.recent(self.edge.selected)
        except (OSError,ValueError,EdgeError):
            executions = None
        return dict(matches=matches, needsManual=needs_manual, upcoming=upcoming, history=list(self.history), executions=executions,
                    session=self.session, key=self.edge.selected, name=row["name"], firmware=row["firmware"],
                    state=self.review_token(data), generation=self.generation, shared=self.shared, mode=actual["mode"], effect=actual["effect"],
                    native=[native_entry(i, e, sim.zones) for i,e in native.items()],
                    references=references, reported=len(rows) if isinstance(rows,list) else None,
                    daily=active_native(data), plan=plan, planRevision=lib.revision(plan), note=self.note,
                    revision=sim.revision, armed=bool(self.armed), backup=self.backup is not None,
                    canResume=self.can_resume(data),
                    originalMode=self.backup["mode"] if self.backup else None,
                    canRestore=self.backup is not None and self.last == state_hash(data),
                    layout=lib.revision(sim.zones), matched=self.edge.pins[self.edge.selected] == lib.revision(sim.zones))

    def pause(self, note):
        self.generation += 1
        self.armed = None
        self.note = note
        self.record(note)

    def execute(self, sim, op, body):
        check(not self.armed, "Pause dashboard schedules before a manual command.")
        check(sim.revision == body["revision"], "Library changed. Reload and review.")
        key = self.edge.selected
        check(key in self.edge.pins and self.edge.pins[key] == lib.revision(sim.zones),
              "Controller or layout not approved locally.")
        plan = self.plans.read(key)
        check(lib.revision(plan) == body["planRevision"], "Schedule changed. Reload and review.")
        with stage("ACT-01 initial state"):
            row, data = self.edge.read()
            check(self.review_token(data) == body["state"], "Controller changed. Refresh and review before sending.")
            actual = playback(data)
        # Consuming the review under the controller lock also invalidates
        # concurrent submissions when dispatch times out or changes nothing.
        self.generation += 1
        if op == "resume":
            # Explicit local handoff only. The fresh read above must match
            # the reviewed state. Invalidate commands from pre-handoff tabs.
            check(self.can_resume(data), "Cannot continue. Review playback and native settings.")
            self.last = state_hash(data)
            self.session = secrets.token_hex(16)
            return dict(session=self.session, message="Reviewed playback accepted. Original playback retained. No lighting change sent.")
        if op == "forget":
            self.backup = self.last = self.original_settings = None
            return dict(message="Restoration snapshot discarded. No lighting change sent.")
        if op in ("save", "arm"):
            if op == "save":
                plan = automation.validate(body["plan"])
            for rule in plan["rules"]:
                if rule["enabled"]:
                    scheduled_target(sim.record, rule, data)
            if op == "save":
                self.plans.save(key, plan, body["planRevision"])
                return dict(message="Local plan saved. Automation remains paused.")
            check(plan["owner"] == "dashboard" and any(r["enabled"] for r in plan["rules"]),
                  "Save dashboard ownership and at least one enabled rule first.")
            check(self.backup is None, "Restore or discard the playback snapshot before arming.")
            self.safe_owner(data)
            check(not self.trusted or self.trusted(force=True),"Home network changed. Review before arming.")
            self.armed = dict(revision=sim.revision, plan=body["planRevision"],
                              state=state_hash(data), occurrence=None)
            self.note = "Armed. Checking weekly windows every 30 seconds."
            return dict(message=self.note)

        native = None
        if op == "restore":
            check(self.backup is not None and self.last == state_hash(data),
                  "Restoration blocked because the controller changed.")
            target = self.backup
        elif op == "mode":
            target = dict(mode=bounded(body["mode"], 2), effect=None)
            if target["mode"] == 1:
                # Switching on resumes the controller's own manual effect.
                target = dict(mode=1, effect="resume")
        elif op == "preset":
            target = manual(preset(sim.record, body["identity"]))
        elif op == "native":
            native = bounded(body["id"], 255)
            saved = native_effects(data).get(native)
            check(saved is not None, "Native effect missing.")
            try:
                target = manual(clean_effect(saved))
            except (EdgeError, ValueError):
                raise EdgeError("Controller preset definition incomplete or unsupported. No command sent.") from None
        elif op == "zones":
            target = manual(paint(actual, sim.zones, body["changes"]))
        elif op == "brightness":
            check(actual["mode"] == 1, "Brightness requires a readable Manual effect.")
            target = manual(dict(actual["effect"], brightness=bounded(body["brightness"], 255)))
        elif op == "builtin":
            target = manual(clean_effect(dict(category=0, **{k:body[k] for k in FIELDS[op]})))
        else:
            raise EdgeError("Unsupported command.")

        check(self.backup is None or self.last == state_hash(data),
              "Playback changed or was not verified. Review current state before continuing.")
        try:
            result = self.edge.apply(row, data, target, native)
        except ActivationError as error:
            if error.attempted:
                self.last = None
                self.remember(actual, data)
            raise
        self.remember(actual, data)
        self.last = state_hash(result)
        if op == "restore":
            self.backup = self.last = self.original_settings = None
        return dict(message="Controller readback verified. Confirm the lights visually.")

    @staticmethod
    def safe_owner(data):
        check(active_native(data) == 0 and data["switchState"] != 2,
              "Dashboard ownership requires known disabled native daily timers and Off or Manual mode.")

    def tick(self, now=None):
        with self.lock:
            if not self.armed:
                return
            if not self.available():
                self.pause("Live mode disabled.")
                return
            try:
                with storage.exclusive(self.store.directory):
                    self.schedule(now)
            except EdgeError as error:
                self.pause(str(error))
            except Exception:
                self.pause("Local plan or controller invalid. Review and re-arm.")

    def schedule(self, now):
        arm = self.armed
        check(not self.trusted or self.trusted(force=True),"Home network changed. Automation paused.")
        record = self.store.read()
        plan = self.plans.read(self.edge.selected)
        check(lib.revision(record) == arm["revision"] and lib.revision(plan) == arm["plan"],
              "Library or schedule changed. Review and re-arm.")
        try:
            row, data = self.edge.read()
        except EdgeError:
            if not self.note.startswith("Disconnected"):
                self.record("Disconnected · automation suspended. Read checks only.")
            self.note = "Disconnected. Retrying reads only until identity and state match."
            return
        self.safe_owner(data)
        check(state_hash(data) == arm["state"], "External change detected. Automation paused.")
        current = automation.active(plan, now or datetime.now(timezone.utc))
        self.note = "Armed · active window" if current else "Armed · waiting for next window"
        if current == arm["occurrence"]:
            return
        if current:
            target, native = scheduled_target(record,plan["rules"][current[0]],data)
        else:
            target, native = dict(mode=0, effect=None), None
        actual = playback(data)
        self.generation += 1
        action = "window "+str(current[0]+1) if current and target["mode"] else "Off"
        self.plans.log(self.edge.selected,"Checking "+action+" · if interrupted, review playback")
        try:
            result = self.edge.apply(row, data, target, native)
        except ActivationError as error:
            if error.attempted:
                self.last = None
                self.remember(actual, data)
            self.plans.log(self.edge.selected,"Failed "+action+" · review controller before rearming")
            raise
        self.plans.log(self.edge.selected,"Readback verified · "+action)
        self.record("Schedule · verified " + action)
        arm.update(state=state_hash(result), occurrence=current)

    def run(self):
        wait = threading.Event()
        while not wait.wait(30):
            self.tick()


def create_companion(*, store=None, plans=None, api=None, pause=None, mobile=None, center=False):
    enabled()
    pins = {}
    for pair in os.environ.get("TRIMLIGHT_EDGE_PINS", "").split():
        check(re.fullmatch("[0-9a-f]{64}:[0-9a-f]{64}", pair), "Invalid local controller/layout pin.")
        key, layout = pair.split(":")
        check(key not in pins, "Duplicate controller pin.")
        pins[key] = layout
    edge = Controller(api or EdgeAPI(), pins)
    if pause is not None:
        edge.pause = pause
    service = Companion(edge, plans or automation.Plans())
    service.mobile = mobile
    service.shared = mobile is not None or center
    app = _dashboard(store, service, mobile, center)
    app.extensions["companion"] = service
    return app
