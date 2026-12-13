"""Offline-only dashboard. No live routes, controller imports or home directory."""
from base64 import b64encode
from copy import deepcopy
from datetime import datetime, timedelta
from itertools import accumulate
import json
import os
import secrets
import time
from pathlib import Path
import re
from threading import RLock

from flask import Flask, Response, abort, jsonify, render_template_string, request

from trimlight_safety import OfflineError, offline
from trimlight_simulator import (Controller, DEVICE_ID, ZONE_COUNTS, CLOCK_MAX, bounded,
                                 mapping, pattern, validate_effect)

PORT = 5002
HOST = f"127.0.0.1:{PORT}"
ORIGIN = f"http://{HOST}"
ASSETS = {"dashboard.js": "text/javascript", "dashboard.css": "text/css",
          "simulator.js": "text/javascript", "simulator.css": "text/css"}
WEB = Path(__file__).resolve().parent / "trimlight-web"
RGB = dict(Red=0xff0000, Green=0x00ff00, White=0xffffff, Orange=0xffa500, Purple=0x800080)
# Demonstration palettes only. Never discover presets from a user's home.
PALETTES = {
    "Everyday": ["Orange", "White"],
    "Nebraska": ["Red", "White"],
    "Christmas": ["Red", "Green", "White"],
    "Halloween": ["Orange", "Purple"],
    "CandyCane": ["White", "Red"],
    "ChristmasMagic": ["Green", "White", "Red", "White"],
}
ZONES = [dict(Zone=i, Name=f"Section {i}", Start=end-count+1, End=end, Count=count)
         for i, (count, end) in enumerate(zip(ZONE_COUNTS, accumulate(ZONE_COUNTS)), 1)]


def rgb(value):
    if not isinstance(value, str) or not re.fullmatch("#[0-9a-fA-F]{6}", value):
        raise ValueError("Expected #RRGGBB")
    return int(value[1:], 16)


def send(edge, action, **payload):
    return edge.api_post("device/" + action, DEVICE_ID, payload)["payload"]


class OfflineAdapter:
    def __init__(self):
        self.edge = Controller()
        self.preview = None
        self.master = 255
        self.snapshot = None
        self.clock_anchor = None
        self.clear_zones()
        for number, (name, colors) in enumerate(PALETTES.items(), 3):
            effect = pattern([RGB[colors[i % len(colors)]] for i in range(len(ZONES))],
                             mode=int(name == "ChristmasMagic"))
            for pixel, count in zip(effect["pixels"], ZONE_COUNTS):
                pixel["count"] = count
            self.edge.save_preset(number, name, effect)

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
            self.edge.restore_playback(playback)
        elif self.preview:
            # Keep the visible effect as manual playback when discarding the backup.
            self.edge.restore_playback(self.preview.capture_playback())
            self.clear_zones()
        self.preview = self.snapshot = None

    def pixels(self, tick):
        frame = (self.preview or self.edge).frame(tick)
        if self.control and self.mode() == "Manual":
            for i, zone in enumerate(ZONES):
                if i in self.disabled or i in self.paint:
                    color = 0 if i in self.disabled else self.paint[i]
                    frame[zone["Start"]-1:zone["End"]] = [color] * zone["Count"]
        return frame

    def frame(self, tick):
        frame = self.pixels(tick)
        if self.master != 255:
            frame = [sum((((c >> s) & 255) * self.master // 255) << s
                         for s in (16, 8, 0)) for c in frame]
        return dict(bulbs=frame, clock=self.edge.now.isoformat(timespec="minutes"),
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
            if not current or (current["category"] == 1 and not current["mode"]):
                send(self.edge, "effect/view", id=2)
            else:
                send(self.edge, "effect/preview", **current)
        else:
            effect = pattern([colors[z["Start"]-1] for z in ZONES])
            for pixel, count in zip(effect["pixels"], ZONE_COUNTS):
                pixel["count"] = count
            send(self.edge, "effect/preview", **effect)
            if mode == "off":
                self.disabled.update(range(len(ZONES)))
        self.control = "animated" if mode == "animated" else "static"

    def zone(self, number, action, color=None):
        if not bounded(number, len(ZONES)) or not self.control or self.mode() != "Manual":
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
            if self.control == "static" and i not in self.paint and not self.edge.frame()[ZONES[i]["Start"]-1]:
                self.paint[i] = 0xffffff
        else:
            raise ValueError("Unknown zone action")
        self.disabled.discard(i)

    def zone_state(self):
        frame = self.pixels(0)
        effect = self.state()["currentEffect"] or {}
        return dict(active=bool(self.control and self.mode() == "Manual"), controlType=self.control,
                    effectName=effect.get("name", "Simulation"),
                    disabledZones=[i in self.disabled for i in range(len(ZONES))],
                    colors=[f'#{frame[z["Start"]-1]:06X}' for z in ZONES])

    def schedules(self):
        effects = self.effects()
        slots = send(self.edge, "get")["daily"]
        return dict(effects=[dict(id=i, name=e["name"]) for i, e in effects.items()],
                    schedules=[dict(id=s["id"], enabled=s["enable"], effectId=s["effectId"],
                                    effect=effects[s["effectId"]]["name"], repetition=s["repetition"],
                                    start=s["startTime"], end=s["endTime"]) for s in slots])

    def save_schedule(self, original, proposed):
        fields = ("id", "enable", "effectId", "repetition", "startTime", "endTime")
        item = {k: proposed[k] for k in fields}
        slot = bounded(item["id"], 1)
        if send(self.edge, "get")["daily"][slot] != original:
            raise ValueError("Schedule changed. Refresh and review again.")
        send(self.edge, "daily/save", **item)
        return send(self.edge, "get")["daily"][slot] == item


# Exact request shapes. The simulator validates numeric ranges and effect semantics.
FIELDS = {
    "power": ("mode",), "solid": ("color",), "paint": ("zone", "color"),
    "brightness": ("value",), "zone/start": ("mode",), "zone/set": ("zone", "color"),
    "zone/on": ("zone",), "zone/animated/on": ("zone",),
    "zone/animated/color": ("zone", "color"), "zone/animated/restore": ("zone",),
    "animation-preview/restore": (), "animation-preview/discard": (),
    "preset/christmas": ("mode", "brightness", "speed"),
    "schedules/save": ("original", "proposed"),
}


def exact_fields(data, fields):
    if mapping(data).keys() != set(fields):
        raise ValueError("Unexpected fields")


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate field")
    return result


def reject_number(value):
    raise ValueError("Only integer numbers are supported")


def parse_command(path):
    if request.mimetype != "application/json":
        abort(415)
    try:
        data = mapping(json.loads(request.get_data().decode("utf-8"), object_pairs_hook=unique_object,
                                  parse_float=reject_number, parse_constant=reject_number))
    except RecursionError as error:
        raise ValueError("Excessive nesting") from error
    if path == "reset":
        if data:
            exact_fields(data, ("discardBackup",))
            if data["discardBackup"] is not True:
                raise ValueError("Explicit discard required")
    elif path == "action":
        extra = {"preset": ("name",), "saved_effect": ("effectId",), "timer": ()}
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
        if data["category"] == 0:
            exact_fields(data, fields | (data.keys() & {"pixelLen", "reverse"}))
        else:
            exact_fields(data, fields | {"pixels"})
            validate_effect(data)
            for pixel in data["pixels"]:
                exact_fields(pixel, ("index", "disable", "count", "color"))
    else:
        exact_fields(data, FIELDS[path])
        if path == "schedules/save":
            for item in data.values():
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


def create_dashboard():
    if not offline():
        raise OfflineError("Offline flag required")
    token = os.environ.get("TRIMLIGHT_SIMULATOR_TOKEN", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
        raise OfflineError("A separate random TRIMLIGHT_SIMULATOR_TOKEN is required")
    authorization = b"Basic " + b64encode(("simulator:" + token).encode("ascii"))
    csrf = secrets.token_urlsafe(32)
    app = Flask(__name__, static_folder=None)
    app.config.update(MAX_CONTENT_LENGTH=65536, TRUSTED_HOSTS=["127.0.0.1"])
    adapter = OfflineAdapter()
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
    with app.app_context():
        page = render_template_string(resource("dashboard.html"), simulation=True,
                                      panel=resource("simulator.html"), csrf=csrf,
                                      api_base="/offline/api/", asset_base="/offline/assets/")

    @app.before_request
    def check_mode():
        if not offline():
            return jsonify(error="Simulator disabled. Restart in offline mode."), 503
        if (request.remote_addr != "127.0.0.1" or request.scheme != "http"
                or request.environ.get("HTTP_HOST") != HOST):
            abort(403)
        supplied = request.headers.get("Authorization", "").encode("utf-8")
        if not secrets.compare_digest(supplied, authorization):
            return Response("Simulator authorization required", 401,
                            {"WWW-Authenticate": 'Basic realm="Trimlight simulator"'})
        if request.method == "POST":
            if request.headers.get("Origin") != ORIGIN:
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
        return response

    @app.get("/")
    def home():
        return page

    @app.get("/offline/assets/<name>")
    def asset(name):
        if name not in assets:
            abort(404)
        return Response(assets[name], mimetype=ASSETS[name])

    @app.get("/offline/api/<path:path>")
    def read(path):
        with lock:
            adapter.sync_clock()
            return jsonify(success=True, **query(adapter, path, request.args, catalog))

    @app.post("/offline/api/<path:path>")
    def write(path):
        nonlocal adapter
        data = parse_command(path)
        with lock:
            # A failed multi-step update must never partially change the shared state.
            if path == "reset" and adapter.snapshot is not None and not data.get("discardBackup"):
                return jsonify(error="Confirm discard of the playback backup."), 409
            candidate = OfflineAdapter() if path == "reset" else deepcopy(adapter)
            candidate.sync_clock()
            result = {} if path == "reset" else command(candidate, path, data)
            adapter = candidate
            return jsonify(success=True, message="Simulation updated.", **result)

    @app.errorhandler(KeyError)
    @app.errorhandler(ValueError)
    @app.errorhandler(TypeError)
    @app.errorhandler(OverflowError)
    def invalid(error):
        return jsonify(success=False, error="Invalid or stale simulator request."), 400

    return app


def query(sim, path, args, catalog):
    if path == "frame":
        tick = args.get("tick", "0")
        if not re.fullmatch("[0-9]{1,12}", tick):
            raise ValueError("Invalid animation tick")
        return sim.frame(int(tick))
    if path == "health":
        return dict(offline=True)
    if path == "controller":
        return dict(name="Offline Edge", firmware="Simulator", online=True, mode=sim.mode())
    if path == "zones":
        return dict(zones=ZONES)
    if path == "zone/state":
        return sim.zone_state()
    if path == "schedules":
        return sim.schedules()
    if path == "animations":
        return dict(custom=catalog["custom"], builtin=catalog["builtin"])
    if path == "animation-presets":
        return dict(presets=list(PALETTES))
    if path == "animation-preview/preset":
        return dict(colors=PALETTES[args["name"]], bulbsPerColor=1)
    if path == "animation-preview/status":
        return dict(restoreAvailable=sim.snapshot is not None)
    if path == "preset/christmas":
        effect = next(e for e in sim.effects().values() if e["name"] == "Christmas")
        return {key: effect[key] for key in ("mode", "brightness", "speed")}
    raise ValueError("Unknown offline endpoint")


def command(sim, path, data):
    if path == "action":
        action = data["command"]
        if action == "preset":
            ids = {v["name"]: k for k, v in sim.effects().items()}
            sim.activate(ids[data["name"]])
        elif action == "saved_effect":
            sim.activate(data["effectId"])
        elif action == "timer":
            sim.switch(2)
        else:
            raise ValueError("Unknown action")
    elif path == "power":
        sim.switch(data["mode"])
    elif path == "paint":
        number = bounded(data["zone"], len(ZONES))
        if not number:
            raise ValueError("Zones start at one")
        rgb(data["color"])
        if not sim.control or sim.mode() != "Manual":
            current = sim.state()["currentEffect"]
            animated = current and (current["category"] == 0 or current["mode"])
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
        sim.start_preview(data)
    elif path in ("animation-preview/restore", "animation-preview/discard"):
        sim.finish_preview(path.endswith("/restore"))
    elif path == "preset/christmas":
        effect = next(e for e in sim.effects().values() if e["name"] == "Christmas")
        effect.update({key: data[key] for key in ("mode", "brightness", "speed")})
        sim.edge.save_preset(effect["id"], effect["name"], effect)
    elif path == "schedules/save":
        return dict(verified=sim.save_schedule(data["original"], data["proposed"]))
    else:
        raise ValueError("Unknown offline endpoint")
    return {}
