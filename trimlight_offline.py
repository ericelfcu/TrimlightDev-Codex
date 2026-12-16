"""Offline-only dashboard. No live routes, controller imports or home directory."""
from base64 import b64encode
from copy import deepcopy
from datetime import datetime, timedelta
import json
import os
import secrets
import time
from pathlib import Path
import re
from threading import RLock

from flask import Flask, Response, abort, g, jsonify, render_template_string, request

import trimlight_library as library
from trimlight_safety import OfflineError, offline
from trimlight_simulator import (Controller, DEVICE_ID, CLOCK_MAX, bounded,
                                 mapping, pattern, validate_effect)

PORT = 5002
HOST = f"127.0.0.1:{PORT}"
ORIGIN = f"http://{HOST}"
ASSETS = {"library.js": "text/javascript", "library.css": "text/css",
          "dashboard.js": "text/javascript", "dashboard.css": "text/css",
          "simulator.js": "text/javascript", "simulator.css": "text/css"}
WEB = Path(__file__).resolve().parent / "trimlight-web"


def rgb(value):
    if not isinstance(value, str) or not re.fullmatch("#[0-9a-fA-F]{6}", value):
        raise ValueError("Expected #RRGGBB")
    return int(value[1:], 16)


def send(edge, action, **payload):
    return edge.api_post("device/" + action, DEVICE_ID, payload)["payload"]


class OfflineAdapter:
    def __init__(self, record=None):
        self.edge = Controller()
        self.preview = None
        self.master = 255
        self.snapshot = None
        self.clock_anchor = None
        self.clear_zones()
        self.install(library.snapshot(library.samples()) if record is None else record)

    def install(self, record, operation=None):
        document = library.validate_snapshot(record)["document"]
        layout = library.zones(document["zones"])
        by_id = {v: record["identities"][k] for k, v in document["ids"].items()}
        if operation:
            # A schedule must never silently start pointing to an unrelated definition.
            for slot in self.schedules()["schedules"]:
                i = slot["effectId"]
                if i > 2 and by_id.get(i) != self.identity(i):
                    raise library.LibraryError("Reassign both enabled and disabled schedules before removing a preset.")
            if layout != self.zones and (self.snapshot or self.control):
                raise library.LibraryError("Restore or discard playback and exit zone control before changing layout.")
        self.edge.replace_library(
            (document["ids"][name], name,
             dict(library.compile_preset(raw, layout), identity=record["identities"][name]))
            for name, raw in document["presets"].items())
        self.zones = layout
        self.document = document
        self.identities = by_id
        self.record = record
        self.revision = library.revision(record)

    def identity(self, number):
        if number in (1, 2):
            return f"builtin-{number}"
        return self.identities[number]

    def sync_clock(self):
        """One monotonic source per dashboard, independent of tab count/poll rate."""
        if self.clock_anchor is None:
            return
        elapsed = int(time.monotonic() - self.clock_anchor)
        if elapsed > 0:
            remaining = (CLOCK_MAX - self.edge.now) // timedelta(minutes=1)
            self.edge.now += timedelta(minutes=min(remaining, elapsed))
            self.clock_anchor = None if elapsed >= remaining else self.clock_anchor + elapsed

    def set_clock(self, data):
        if "running" in data:
            running = data["running"]
            if type(running) is not bool or (running and self.edge.now == CLOCK_MAX):
                raise ValueError("Invalid clock state")
            if running != (self.clock_anchor is not None):
                self.clock_anchor = time.monotonic() if running else None
            return
        if "advance" in data:
            value = self.edge.now + timedelta(minutes=bounded(data["advance"], 10080))
        else:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", data["value"]):
                raise ValueError("Invalid clock format")
            value = datetime.strptime(data["value"], "%Y-%m-%dT%H:%M")
        self.edge.now = value
        if self.clock_anchor is not None:
            self.clock_anchor = None if value == CLOCK_MAX else time.monotonic()

    def clear_zones(self):
        self.control = None
        self.paint = {}
        self.disabled = set()

    def state(self):
        return send(self.preview or self.edge, "get")

    def switch(self, mode):
        bounded(mode, 2)
        self.preview = None
        send(self.edge, "update", switchState=mode)

    def activate(self, number):
        if type(number) is not int or number not in self.effects():
            raise ValueError("Unknown preset")
        self.switch(1)
        self.clear_zones()
        send(self.edge, "effect/view", id=number)

    def effects(self):
        return {item["id"]: item for item in send(self.edge, "get")["effects"]}

    def start_preview(self, effect):
        validate_effect(effect)
        candidate = Controller()
        send(candidate, "update", switchState=1)
        send(candidate, "effect/preview", **effect)
        if self.snapshot is None:
            self.snapshot = (self.edge.capture_playback(), self.control, self.paint.copy(),
                             self.disabled.copy(), self.master)
        self.preview = candidate

    def finish_preview(self, restore):
        if self.snapshot is None:
            raise ValueError("No saved playback")
        if restore:
            playback, self.control, self.paint, self.disabled, self.master = self.snapshot
            if not self.edge.restore_playback(playback):
                self.clear_zones()
        elif self.preview:
            # Keep the visible effect as manual playback when discarding the backup.
            self.edge.restore_playback(self.preview.capture_playback())
            self.clear_zones()
        self.preview = self.snapshot = None

    def pixels(self, tick, *, catalog=False):
        frame = (self.preview or self.edge).frame(tick, self.zones[-1]["End"], catalog=catalog)
        if self.control and self.mode() == "Manual":
            for i, zone in enumerate(self.zones):
                if i in self.disabled or i in self.paint:
                    color = 0 if i in self.disabled else self.paint[i]
                    frame[zone["Start"]-1:zone["End"]] = [color] * zone["Count"]
        return frame

    def frame(self, tick, *, catalog=False):
        frame = self.pixels(tick, catalog=catalog)
        if self.master != 255:
            frame = [sum((((c >> s) & 255) * self.master // 255) << s
                         for s in (16, 8, 0)) for c in frame]
        return dict(bulbs=frame, libraryRevision=self.revision, clock=self.edge.now.isoformat(timespec="minutes"),
                    brightness=self.master, mode=self.mode(), running=self.clock_anchor is not None,
                    restoreAvailable=self.snapshot is not None)

    def mode(self):
        if self.preview:
            return "Preview"
        return ("Off", "Manual", "Timer")[self.state()["switchState"]]

    def start_zones(self, mode):
        if mode not in ("animated", "preserve", "off"):
            raise ValueError("Unknown zone mode")
        current = self.state()["currentEffect"]
        # Sample once before replacing the previous zone session.
        colors = self.pixels(0)
        self.switch(1)
        self.clear_zones()
        if mode == "animated":
            if not current or (current["category"] == 1 and not current["mode"] and not current.get("overrides")):
                send(self.edge, "effect/view", id=2)
            else:
                send(self.edge, "effect/preview", **current)
        else:
            effect = library.zone_pattern([colors[z["Start"]-1] for z in self.zones], self.zones)
            send(self.edge, "effect/preview", **effect)
            if mode == "off":
                self.disabled.update(range(len(self.zones)))
        self.control = "animated" if mode == "animated" else "static"

    def zone(self, number, action, color=None):
        if not bounded(number, len(self.zones)) or not self.control or self.mode() != "Manual":
            raise ValueError("Start zone control first")
        i = number - 1
        if action == "off" or (action == "set" and color == "#000000"):
            self.disabled.add(i)
            return
        if action in ("set", "color"):
            self.paint[i] = rgb(color)
        elif action == "restore":
            self.paint.pop(i, None)
        elif action == "on":
            if self.control == "static" and i not in self.paint and not self.edge.frame(size=self.zones[-1]["End"])[self.zones[i]["Start"]-1]:
                self.paint[i] = 0xffffff
        else:
            raise ValueError("Unknown zone action")
        self.disabled.discard(i)

    def zone_state(self):
        frame = self.pixels(0)
        effect = self.state()["currentEffect"] or {}
        return dict(active=bool(self.control and self.mode() == "Manual"), controlType=self.control,
                    effectName=effect.get("name", "Simulation"),
                    disabledZones=[i in self.disabled for i in range(len(self.zones))],
                    colors=[f'#{frame[z["Start"]-1]:06X}' for z in self.zones])

    def schedules(self):
        effects = self.effects()
        slots = send(self.edge, "get")["daily"]
        return dict(revision=self.revision, effects=[dict(id=i, name=e["name"], identity=self.identity(i)) for i, e in effects.items()],
                    schedules=[dict(id=s["id"], enabled=s["enable"], effectId=s["effectId"],
                                    effect=effects[s["effectId"]]["name"], repetition=s["repetition"],
                                    start=s["startTime"], end=s["endTime"]) for s in slots])

    def save_schedule(self, original, proposed):
        fields = ("id", "enable", "effectId", "repetition", "startTime", "endTime")
        item = {k: proposed[k] for k in fields}
        slot = bounded(item["id"], 1)
        if send(self.edge, "get")["daily"][slot] != original:
            raise library.LibraryError("Schedule changed. Refresh and review again.")
        send(self.edge, "daily/save", **item)
        return send(self.edge, "get")["daily"][slot] == item


# Exact request shapes. The simulator validates numeric ranges and effect semantics.
FIELDS = {
    "library/merge": ("revision", "document"),
    "library/rollback": ("revision",),
    "week/forecast": ("revision","plan","date"),
    "map/validate": ("version","bulbs","groups"),
    "library/project": ("revision", "groups", "motions"),
    "library/create": ("revision", "name", "preset"),
    "library/edit": ("revision", "source", "name", "preset"),
    "library/duplicate": ("revision", "source", "name"),
    "library/delete": ("revision", "name", "confirm"),
    "library/preview": ("revision", "preset"),
    "library/house": ("revision", "zones", "presets"),
    "library/import": ("revision", "document"),
    "library/zones": ("revision", "zones"),
    "power": ("mode",), "solid": ("color",), "paint": ("zone", "color"),
    "brightness": ("value",), "zone/start": ("mode",), "zone/set": ("zone", "color"),
    "zone/on": ("zone",), "zone/animated/on": ("zone",),
    "zone/animated/color": ("zone", "color"), "zone/animated/restore": ("zone",),
    "animation-preview/restore": (), "animation-preview/discard": (),
    "library/recover": ("revision",),
    "preset/christmas": ("revision", "mode", "brightness", "speed"),
    "schedules/save": ("revision", "identity", "original", "proposed"),
}


def exact_fields(data, fields):
    if mapping(data).keys() != set(fields):
        raise ValueError("Unexpected fields")


def reject_number(value):
    raise ValueError("Only integer numbers are supported")


def request_object():
    if request.mimetype != "application/json":
        abort(415)
    try:
        data = mapping(json.loads(request.get_data().decode("utf-8"), object_pairs_hook=library.unique_object,
                                  parse_float=reject_number, parse_constant=reject_number))
    except RecursionError as error:
        raise ValueError("Excessive nesting") from error
    return data


def parse_command(path):
    data = request_object()
    if path == "reset":
        if data:
            exact_fields(data, ("discardBackup",))
            if data["discardBackup"] is not True:
                raise ValueError("Explicit discard required")
    elif path == "action":
        extra = {"preset": ("name", "revision", "identity"),
                 "saved_effect": ("effectId", "revision", "identity"), "timer": ()}
        exact_fields(data, ("command", *extra[data["command"]]))
    elif path == "clock":
        if len(data) != 1 or not data.keys() <= {"running", "advance", "value"}:
            raise ValueError("Invalid clock command")
    elif path == "zone/animated/start":
        if data and data != {"mode": "animated"}:
            raise ValueError("Invalid start")
    elif path == "zone/animated/off":
        exact_fields(data, ("zone", "color") if "color" in data else ("zone",))
        if data.get("color", "#000000") != "#000000":
            raise ValueError("Expected off")
    elif path == "animation-preview/start":
        fields = {"category", "mode", "speed", "brightness"}
        if "name" in data:
            exact_fields(data, ("name", "revision", "mode", "brightness", "speed"))
            bounded(data["mode"], 16)
            bounded(data["brightness"], 255)
            bounded(data["speed"], 255)
        elif data["category"] == 0:
            exact_fields(data, fields | (data.keys() & {"pixelLen", "reverse"}))
        else:
            exact_fields(data, fields | {"pixels"})
            validate_effect(data)
            for pixel in data["pixels"]:
                exact_fields(pixel, ("index", "disable", "count", "color"))
    else:
        exact_fields(data, FIELDS[path])
        if path == "schedules/save":
            for item in (data["original"], data["proposed"]):
                exact_fields(item, ("id", "enable", "effectId", "repetition", "startTime", "endTime"))
                if type(item["enable"]) is not bool:
                    raise ValueError("Invalid enable flag")
                for field in ("id", "effectId", "repetition"):
                    bounded(item[field], 255)
                for field in ("startTime", "endTime"):
                    exact_fields(item[field], ("hours", "minutes"))
                    bounded(item[field]["hours"], 23)
                    bounded(item[field]["minutes"], 59)
    return data


def create_dashboard(*, store=None, center=False):
    if not offline():
        raise OfflineError("Offline flag required")
    return _dashboard(store, None, center=center)


def _dashboard(store, companion, mobile=None, center=False):
    # The dedicated simulator never imports a live adapter or registers live routes.
    user = "companion" if companion else "simulator"
    host = "127.0.0.1:5003" if companion else HOST
    variable = f"TRIMLIGHT_{user.upper()}_TOKEN"
    token = os.environ.get(variable, "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
        raise OfflineError(f"A separate random {variable} is required")
    authorization = b"Basic " + b64encode((user + ":" + token).encode("ascii"))
    csrf = secrets.token_urlsafe(32)
    app = Flask(__name__, static_folder=None)
    app.config.update(MAX_CONTENT_LENGTH=65536, TRUSTED_HOSTS=["127.0.0.1"])
    if mobile:
        if not companion:
            raise OfflineError("Mobile access requires Companion")
        app.config["TRUSTED_HOSTS"].append(mobile.host)
    if store is None:
        store = library.LibraryStore()
    recovery = False
    try:
        record = store.read()
    except library.RecoveryRequired:
        record = store.read(backup=True)
        recovery = True
    adapter = OfflineAdapter(record)
    lock = RLock()

    # Load only the fixed package manifest, before accepting requests.
    def resource(name):
        path = WEB / name
        if path.resolve() != path or not path.is_file():
            raise OfflineError("Missing or linked simulator resource")
        content = path.read_text(encoding="utf-8")
        if not content.strip():
            raise OfflineError("Empty simulator resource")
        return content

    catalog = json.loads(resource("data/animations.json"))
    for family, category, count in (("custom", 1, 17), ("builtin", 0, 180)):
        rows = catalog[family]
        if (len(rows) != count or {r["mode"] for r in rows} != set(range(count))
                or any(r["category"] != category or not isinstance(r["name"], str) for r in rows)):
            raise OfflineError("Invalid simulator catalog")
    assets = {name: resource("static/" + name) for name in ASSETS}
    panel = resource("simulator.html")
    if companion:
        panel = resource("companion.html") + panel
        for name in ("companion.css", "companion.js"):
            assets[name] = resource("static/" + name)
        def publish_library(candidate):
            # Called only under the same lock, after a successful store commit.
            nonlocal adapter
            adapter = candidate
        companion.publish_library = publish_library
        companion.register(app, store, lock, lambda: None if recovery else adapter)
    if center:
        panel = resource("center.html") + panel + '<script defer src="{{ asset_base }}photos.js"></script><script defer src="{{ asset_base }}center.js"></script>'
        for name in ("photos.js", "center.js", "center.css"):
            assets[name] = resource("static/" + name)
    template = resource("dashboard.html")
    ingress = getattr(mobile,"ingress",False) is True
    login = resource("mobile-login.html") if mobile and not ingress else None

    def dashboard_page(token, origin):
        prefix = g.get("prefix","") if ingress else ""
        return render_template_string(template, simulation=True, companion_origin=origin,
                                      ingress_base=prefix,
                                      panel=render_template_string(panel, asset_base=prefix+"/offline/assets/"), csrf=token,
                                      api_base=prefix+"/offline/api/", asset_base=prefix+"/offline/assets/")

    with app.app_context():
        page = dashboard_page(csrf, "http://" + host if companion else None)

    @app.before_request
    def check_mode():
        if companion:
            if not companion.available():
                return jsonify(error="Companion disabled. Restart required."), 503
        elif not offline():
            return jsonify(error="Simulator disabled. Restart in offline mode."), 503
        if ingress:
            return mobile.authorize()
        if request.remote_addr != "127.0.0.1" or request.scheme != "http":
            abort(403)
        if "X-Companion-Gateway" in request.headers:
            if not mobile:
                abort(403)
            return mobile.authorize(login)
        if request.environ.get("HTTP_HOST") != host:
            abort(403)
        supplied = request.headers.get("Authorization", "").encode("utf-8")
        if not secrets.compare_digest(supplied, authorization):
            return Response("Simulator authorization required", 401,
                            {"WWW-Authenticate": 'Basic realm="Trimlight simulator"'})
        if request.method == "POST":
            if request.headers.get("Origin") != "http://" + host:
                abort(403)
            supplied = request.headers.get("X-CSRF-Token", "").encode("utf-8")
            if not secrets.compare_digest(supplied, csrf.encode("ascii")):
                abort(403)

    @app.after_request
    def secure(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if ingress:
            response.headers["Content-Security-Policy"] = response.headers["Content-Security-Policy"].replace(
                "frame-ancestors 'none'", "frame-ancestors 'self'")
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
        if g.get("signin"):
            # A no-referrer form POST can produce a null Origin in Chromium.
            response.headers["Referrer-Policy"] = "same-origin"
            response.headers["Content-Security-Policy"] = (
                f"default-src 'none'; style-src 'nonce-{g.signin}'; frame-ancestors 'none'; "
                "base-uri 'none'; form-action 'self'")
        return response

    @app.get("/")
    def home():
        if g.get("mobile_csrf"):
            return dashboard_page(g.mobile_csrf, mobile.origin)
        return page

    @app.get("/offline/assets/<name>")
    def asset(name):
        if name not in assets:
            abort(404)
        return Response(assets[name], mimetype=ASSETS.get(name, "text/css" if name.endswith(".css") else "text/javascript"))

    @app.get("/offline/api/<path:path>")
    def read(path):
        with lock:
            adapter.sync_clock()
            if path == "library/backup":
                previous = store.read(backup=True)["document"]
                return jsonify(success=True, document=previous,
                               changes=library.plan_changes(previous, adapter.document))
            result = query(adapter, path, request.args, catalog)
            if path == "library":
                result["recovery"] = recovery
                if companion and center:
                    result["limits"] = companion.limits(adapter)

            return jsonify(success=True, **result)

    @app.post("/offline/api/<path:path>")
    def write(path):
        nonlocal adapter, recovery
        data = parse_command(path)
        with lock:
            if mobile:
                mobile.recheck()
            if recovery and path != "library/recover":
                return jsonify(error="Restore the backup before making changes."), 409
            if "revision" in data:
                library.require(data["revision"] == adapter.revision,
                                "Library changed. Reload and review before saving.")
            if path == "week/forecast":
                from trimlight_week import forecast
                events=forecast(data["plan"],data["date"],set(adapter.identities.values()))
                return jsonify(events=events)
            if path == "map/validate":
                total = adapter.zones[-1]["End"]
                library.require(type(data["version"]) is int and data["version"] == 1 and
                                type(data["bulbs"]) is int and data["bulbs"] == total, "Wrong map version or size.")
                library.validate_groups(data["groups"], total)
                return jsonify(groups=data["groups"])
            if path == "library/rollback":
                previous = deepcopy(store.read(backup=True))
                previous["generation"] = secrets.token_hex(16)
                candidate = deepcopy(adapter)
                candidate.install(previous, "rollback")
                library.require(not companion or not companion.armed, "Pause automation before rollback.")
                store.commit(adapter.record, previous)
                adapter = candidate
                return jsonify(success=True, revision=adapter.revision)
            if path == "library/recover":
                library.require(recovery, "Recovery is not required.")
                restored = dict(adapter.record, generation=secrets.token_hex(16))
                candidate = OfflineAdapter(restored)
                store.commit(adapter.record, restored, recover=True)
                adapter, recovery = candidate, False
                return jsonify(success=True)
            store.verify(adapter.record)
            # A failed multi-step update must never partially change the shared state.
            if path == "reset" and adapter.snapshot is not None and not data.get("discardBackup"):
                return jsonify(error="Confirm discard of the playback backup."), 409
            candidate = OfflineAdapter(adapter.record) if path == "reset" else deepcopy(adapter)
            candidate.sync_clock()
            result = {} if path == "reset" else command(candidate, path, data)
            if candidate.record != adapter.record:
                if companion and companion.armed:
                    raise library.LibraryError("Pause live schedules before changing the library.")
                store.commit(adapter.record, candidate.record)
            adapter = candidate
            return jsonify(success=True, message="Simulation updated.", **result)

    @app.errorhandler(library.RecoveryRequired)
    def recovery_required(error):
        return jsonify(error="Storage damaged. Restart to review the backup."), 409

    @app.errorhandler(library.LibraryError)
    def library_error(error):
        return jsonify(success=False, error=str(error)), 400

    @app.errorhandler(OSError)
    def storage_error(error):
        return jsonify(success=False, error="Storage error. Restart and verify the saved version before retrying."), 503

    @app.errorhandler(KeyError)
    @app.errorhandler(ValueError)
    @app.errorhandler(TypeError)
    @app.errorhandler(OverflowError)
    def invalid(error):
        return jsonify(success=False, error="Invalid or stale simulator request."), 400

    return app


def query(sim, path, args, catalog):
    if path == "library":
        return dict(document=sim.document, revision=sim.revision, identities=sim.record["identities"],
                    colors=library.RGB, samples=sim.document == library.samples())
    if path == "frame":
        tick = args.get("tick", "0")
        if not re.fullmatch("[0-9]{1,12}", tick):
            raise ValueError("Invalid animation tick")
        return sim.frame(int(tick), catalog=args.get("catalog") == "1")
    if path == "health":
        return dict(offline=True)
    if path == "controller":
        return dict(name="Offline Edge", firmware="Simulator", online=True, mode=sim.mode())
    if path == "zones":
        return dict(zones=sim.zones)
    if path == "zone/state":
        return sim.zone_state()
    if path == "schedules":
        return sim.schedules()
    if path == "animations":
        return dict(custom=catalog["custom"], builtin=catalog["builtin"])
    if path == "animation-presets":
        return dict(presets=[k for k,v in sim.document["presets"].items() if v.get("Type") != "Builtin"])
    if path == "animation-preview/preset":
        raw = sim.document["presets"][args["name"]]
        colors = raw.get("Colors")
        if not colors:
            values = library.zone_map(raw["Zones"])
            colors = list(dict.fromkeys(values[str(i)] for i in range(1, len(sim.zones)+1)))
        return dict(revision=sim.revision, colors=colors, bulbsPerColor=int(raw.get("BulbsPerColor", 1)))
    if path == "animation-preview/status":
        return dict(restoreAvailable=sim.snapshot is not None)
    if path == "preset/christmas":
        effect = sim.effects()[sim.document["ids"]["Christmas"]]
        return dict(revision=sim.revision, mode=effect["mode"], brightness=effect["brightness"], speed=effect["speed"])
    raise ValueError("Unknown offline endpoint")


def command(sim, path, data):
    if path == "library/preview":
        sim.start_preview(library.compile_preset(data["preset"], sim.zones))
    elif path.startswith("library/"):
        operation = path.split("/")[1]
        document = library.change(sim.document, operation, data)
        sim.install(library.snapshot(document, sim.record, operation), operation)
        return dict(revision=sim.revision)
    elif path == "action":
        action = data["command"]
        if action in ("preset", "saved_effect"):
            if action == "preset":
                ids = {v["name"]: k for k, v in sim.effects().items()}
                number = ids[data["name"]]
            else:
                number = bounded(data["effectId"], 255)
            library.require(data["identity"] == sim.identity(number),
                            "Preset changed. Reload and review before activating.")
            sim.activate(number)
        elif action == "timer":
            sim.switch(2)
        else:
            raise ValueError("Unknown action")
    elif path == "power":
        sim.switch(data["mode"])
    elif path == "paint":
        number = bounded(data["zone"], len(sim.zones))
        if not number:
            raise ValueError("Zones start at one")
        rgb(data["color"])
        if not sim.control or sim.mode() != "Manual":
            current = sim.state()["currentEffect"]
            animated = current and (current["category"] == 0 or current["mode"] or current.get("overrides"))
            sim.start_zones("animated" if animated else "preserve")
        sim.zone(number, "set", data["color"])
    elif path == "solid":
        effect = pattern([rgb(data["color"])])
        sim.switch(1)
        sim.clear_zones()
        send(sim.edge, "effect/preview", **effect)
    elif path == "brightness":
        sim.master = bounded(data["value"], 255)
    elif path == "clock":
        sim.set_clock(data)
    elif path == "zone/start":
        sim.start_zones(data["mode"])
    elif path == "zone/animated/start":
        sim.start_zones("animated")
    elif path in ("zone/on", "zone/set", "zone/animated/on", "zone/animated/off",
                  "zone/animated/color", "zone/animated/restore"):
        expected = "animated" if path.startswith("zone/animated/") else "static"
        if sim.control != expected:
            raise ValueError("Stale zone mode")
        sim.zone(data["zone"], path.split("/")[-1], data.get("color"))
    elif path == "animation-preview/start":
        if "name" in data:
            raw = dict(sim.document["presets"][data["name"]])
            raw.update({k.capitalize(): data[k] for k in ("mode", "speed", "brightness")})
            sim.start_preview(library.compile_preset(raw, sim.zones))
        else:
            sim.start_preview(data)
    elif path in ("animation-preview/restore", "animation-preview/discard"):
        sim.finish_preview(path.endswith("/restore"))
    elif path == "preset/christmas":
        doc = deepcopy(sim.document)
        doc["presets"]["Christmas"].update({k.capitalize(): data[k] for k in ("mode", "speed", "brightness")})
        sim.install(library.snapshot(doc, sim.record, "edit"), "edit")
        return dict(revision=sim.revision)
    elif path == "schedules/save":
        library.require(data["identity"] == sim.identity(data["proposed"]["effectId"]),
                        "Preset changed. Reload and review the schedule.")
        return dict(verified=sim.save_schedule(data["original"], data["proposed"]))
    else:
        raise ValueError("Unknown offline endpoint")
    return {}
