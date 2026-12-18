"""Household capability boundary. No generic HTTP forwarding or native configuration."""
from copy import deepcopy
import json
import hashlib
import ipaddress
import re
import secrets
import threading
import time
from pathlib import Path

from flask import g, Flask, abort, jsonify, request, send_from_directory

import trimlight_library as lib
import trimlight_storage as storage
from trimlight_offline import command
from trimlight_edge import ActivationError, EdgeError


def check(condition):
    if not condition:
        raise ValueError("Review required")


def network(host, allowed):
    ip = ipaddress.IPv4Address(host)
    lan = ipaddress.IPv4Network(allowed)
    check(str(ip) == host and str(lan) == allowed and ip in lan and
          24 <= lan.prefixlen <= 30 and ip not in (lan.network_address, lan.broadcast_address))
    check(any(lan.subnet_of(ipaddress.ip_network(block)) for block in
              ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
    return lan


def hostnames(config):
    allowed = {config["host"] + ":5088"}
    alias = config.get("alias", "")
    if alias:
        check(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.local", alias))
        allowed.add(alias + ":5088")
    return allowed


def pin_digest(pin, salt):
    check(type(pin) is str and pin.isascii() and pin.isdecimal() and 6 <= len(pin) <= 12)
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 600000).hex()


def level(value):
    check(type(value) is int and 0 <= value <= 100)
    return (255 * value + 50) // 100


class Household:
    """One read-only monitor. A deliberate admin disconnect suspends automatic selection."""
    def __init__(self, service):
        self.service = service
        self.connected = False
        self.reason = "Tap Refresh to review the lights."
        self.state = "Connecting"
        self.latest = None
        self.stop = threading.Event()

    def poll(self):
        s = self.service
        with s.lock:
            self.latest = None
            self.state = "Needs attention"
            self.reason = "Ask the administrator to check live access and the household library."
            try:
                sim = s.adapter()
                if not sim or not s.available():
                    return
                s.store.verify(sim.record)
                self.reason = "Ask the administrator to approve this controller and layout."
                approved = [k for k, v in s.edge.pins.items() if v == lib.revision(sim.zones)]
                if not approved:
                    return
                if s.edge.selected is None:
                    if self.connected or s.manual_disconnect or s.backup or s.armed:
                        self.reason = "Disconnected. Ask the administrator to reconnect in Control Center."
                        return
                    self.reason = "Controller unavailable. Check power and internet, then Refresh."
                    if len(approved) > 1:
                        available = s.edge.api.discover()
                        approved = [k for k in approved if k in available]
                    if not approved:
                        self.state = "Offline"
                        return
                    if len(approved) != 1:
                        self.reason = "Multiple approved lights. Ask the administrator to select one in Control Center."
                        return
                    s.edge.selected = approved[0]
                    try:
                        review = s.status(sim)
                    except Exception:
                        s.edge.selected = None
                        raise
                    s.session = secrets.token_hex(16)
                    review["session"] = s.session
                else:
                    if s.edge.selected not in approved:
                        return
                    review = s.status(sim)
                self.connected = True
                if review["matched"]:
                    self.latest = review
                    self.state = "Connected"
            except (OSError, lib.LibraryError):
                self.state = "Needs attention"
            except Exception:
                self.reason = "Controller read failed. Tap Refresh. If it persists, ask the administrator to review connectivity and playback."
                self.state = "Offline"

    def run(self):
        previous = None
        while not self.stop.is_set():
            if previous != self.state:
                print("Trimlight Home ·", self.state, flush=True)
                previous = self.state
            if self.stop.wait(30):
                break
            self.poll()

    def snapshot(self, session):
        s = self.service
        with s.lock:
            session.pop("ticket", None)
            r = self.latest
            sim = s.adapter()
            if not s.available() or not sim or not r or r["session"] != s.session or (
                    r["revision"] != sim.revision or r["generation"] != s.generation):
                return dict(status=self.state if not r else "Connecting", reason=self.reason if not r else "Household changed. Tap Refresh.")
            locked = r["armed"] or (r["backup"] and not r["canRestore"])
            ticket = secrets.token_urlsafe(24)
            session["ticket"] = (ticket, r, time.monotonic()+90)
            limits = s.limits(sim)
            designs = [dict(name=name, favorite=bool(raw.get("Favorite")),
                            category=raw.get("Category") or "More designs",
                            limitation=limits.get(name), partial=bool(raw.get("Targets")), playable=name not in limits)
                       for name, raw in sim.document["presets"].items()]
            saved = [dict(name=item["name"], number=item["id"], preview=bool(item.get("local")))
                     for item in r["native"] if item["playable"]]
            names = {v:k for k,v in sim.record["identities"].items()}
            names.update({item["scheduleID"]:item["name"] for item in r["native"] if item.get("scheduleID")})
            names["off"] = "Lights off"
            windows = [dict(first=rule.get("first"),last=rule.get("last"),annual=rule.get("annual"),
                            priority=rule.get("priority",0),name=names.get(rule["identity"],"Unavailable"), days=rule["days"],
                            start=rule["start"], end=rule["end"])
                       for rule in r["plan"]["rules"] if rule["enabled"]]
            upcoming = r["upcoming"]
            reason = ("Home schedules are armed. Ask the administrator to pause automation." if r["armed"]
                      else "Playback changed or is uncertain. Administrator review required in Control Center → Playback recovery." if locked
                      else "")
            return dict(status=self.state, ticket=ticket, locked=locked, reason=reason, mode=r["mode"],
                        nativeCount=r["daily"], needsManual=r["needsManual"],
                        brightness=round(r["effect"]["brightness"]*100/255) if r["effect"] else None,
                        current=r["matches"][0] if len(r["matches"]) == 1 else None,
                        partial=r["mode"] == 0 or (r["mode"] == 1 and r["effect"]["category"] == 1 and r["effect"]["mode"] == 0),
                        automatic=r["plan"]["owner"] == "native" and bool(r["daily"]),
                        timer=r["mode"] == 2 and bool(r["daily"]), running=r["armed"] and s.note.startswith("Armed · active"),
                        armed=r["armed"], nextTime=upcoming["time"] if upcoming else None,
                        saved=saved, windows=windows, zone=r["plan"]["zone"],
                        designs=designs, areas=[z["Name"] for z in sim.zones])

    def perform(self, session, data):
        s = self.service
        with s.lock:
            data = dict(data)
            key, review, expires = session.pop("ticket")
            check(s.available() and self.latest and time.monotonic() < expires and data.pop("ticket") == key and
                  review["session"] == s.session and review["generation"] == s.generation)
            sim = s.adapter()
            check(sim and review["revision"] == sim.revision)
            op = data.pop("action")
            if op in ("preview","preview_saved"):
                if op == "preview":
                    check(set(data) == {"name"})
                    raw = sim.document["presets"][data["name"]]
                else:
                    raw = saved_entry(review,data)["local"]
                    check(raw is not None)
                candidate = deepcopy(sim)
                candidate.master = 255
                candidate.start_preview(lib.compile_preset(raw, sim.zones))
                frame = candidate.frame(0, catalog=True)["bulbs"]
                # Bind Light up to exactly the previewed review, including native
                # settings and library revision. Never extend the original expiry.
                ticket = secrets.token_urlsafe(24)
                session["ticket"] = (ticket, review, expires)
                return dict(frame=frame, ticket=ticket)
            check(not s.armed and not (review["backup"] and not review["canRestore"]))
            if op == "create":
                check(set(data) == {"name", "colors"} and isinstance(data["colors"], list)
                      and 1 <= len(data["colors"]) <= 4)
                candidate = deepcopy(sim)
                command(candidate, "library/create", dict(name=data["name"], preset=dict(
                    Colors=data["colors"], Favorite=True, Category="Family")))
                s.store.commit(sim.record, candidate.record)
                s.publish_library(candidate)
                return dict(message="Saved to Favorites. Lights unchanged.")
            check(data.pop("confirm") is True)
            args = {k:review[k] for k in ("state", "revision", "planRevision")}
            if op in ("on", "off", "automatic"):
                check(not data)
                if op == "automatic":
                    check(review["plan"]["owner"] == "native" and review["daily"])
                args["mode"] = {"on":1, "off":0, "automatic":2}[op]
                op = "mode"
            elif op == "brightness":
                check(set(data) == {"percent"} and review["mode"] == 1)
                args["brightness"] = level(data["percent"])
            elif op == "preset":
                check(set(data) == {"name"} and data["name"] not in s.limits(sim))
                args["identity"] = sim.record["identities"][data["name"]]
            elif op == "saved":
                args["id"] = saved_entry(review,data)["id"]
                op = "native"
            elif op == "areas":
                rows = data["rows"]
                check(set(data) == {"rows","color"} and isinstance(rows, list)
                      and all(type(i) is int and 1 <= i <= len(sim.zones) for i in rows)
                      and 0 < len(rows) == len(set(rows)))
                lib.color(data["color"])
                args["changes"] = [dict(zone=i, color=data["color"], brightness=255) for i in rows]
                op = "zones"
            else:
                raise ValueError
            with storage.exclusive(s.store.directory):
                s.store.verify(sim.record)
                try:
                    result = s.execute(sim, op, args)
                except ActivationError as error:
                    s.record("Family · " + str(error))
                    raise
                except EdgeError:
                    s.record("Family action stopped. Review playback before continuing.")
                    raise
                s.record("Family · " + op + " · " + result["message"])
            return dict(message="Controller confirmed. Check the lights visually.")


def saved_entry(review, data):
    check(set(data) == {"number"} and type(data["number"]) is int)
    matches = [e for e in review["native"] if e["id"] == data["number"] and e["playable"]]
    check(len(matches) == 1)
    return matches[0]


def family_app(home, config, now=time.monotonic, *, trusted, ingress=None):
    """Separate listener. No administrative routes, proxy trust or shared browser sessions."""
    host = config["host"]
    lan = network(host, config["range"])
    names = hostnames(config)
    root = Path(__file__).resolve().parent / "family"
    app = Flask("family", static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 4096
    sessions, failures = {}, []
    mutex = threading.Lock()

    @app.before_request
    def guard():
        if ingress:
            ingress.identify()
            if request.method=="POST" and (request.content_type!="application/json" or
                                           request.headers.get("X-Home")!="1"):
                abort(403)
            return
        try:
            peer = ipaddress.IPv4Address(request.remote_addr)
        except (ValueError, TypeError):
            abort(403)
        if (peer not in lan or peer in (lan.network_address, lan.broadcast_address)
                or request.scheme != "http" or request.environ.get("HTTP_HOST") not in names
                or request.method not in ("GET","POST")
                or request.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin")):
            abort(403)
        if request.method == "POST" and (request.headers.get("Origin") != "http://"+request.environ["HTTP_HOST"]
                or request.content_type != "application/json" or request.headers.get("X-Home") != "1"):
            abort(403)

        if not trusted():
            abort(403)

    @app.after_request
    def protect(response):
        response.headers.update({"Cache-Control":"no-store", "X-Content-Type-Options":"nosniff",
            "Referrer-Policy":"same-origin", "X-Frame-Options":"DENY",
            "Content-Security-Policy":"default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})
        if ingress:
            response.headers["X-Frame-Options"]="SAMEORIGIN"
            response.headers["Content-Security-Policy"]=response.headers["Content-Security-Policy"].replace(
                "frame-ancestors 'none'","frame-ancestors 'self'")
        return response

    @app.get("/")
    @app.get("/<name>")
    def page(name="index.html"):
        if name not in ("index.html","home.css","home.js","light.svg"):
            abort(404)
        return send_from_directory(root, name)

    @app.post("/<action>")
    def dispatch(action):
        try:
            data = json.loads(request.get_data(), object_pairs_hook=lib.unique_object)
            check(type(data) is dict)
        except (ValueError, RecursionError):
            abort(400)
        peer = g.binding if ingress else request.remote_addr
        cookie = "tl_ha_family" if ingress else "tl_family"
        path = g.prefix+"/house/" if ingress else "/"
        with mutex:
            t = now()
            for sid in list(sessions):
                if t >= sessions[sid]["until"]:
                    del sessions[sid]
            sid = request.cookies.get(cookie)
            if action == "join":
                if set(data) != {"pin"}:
                    abort(400)
                failures[:] = [v for v in failures if v > t-300]
                if len(failures) >= 6 or len(sessions) >= 128:
                    abort(429)
                if config["digest"]:
                    failures.append(t)
                    try:
                        valid = secrets.compare_digest(pin_digest(data["pin"],config["salt"]),config["digest"])
                    except ValueError:
                        valid = False
                    if not valid:
                        abort(403)
                    failures.pop()
                sid = secrets.token_urlsafe(32)
                sessions[sid] = dict(peer=peer, until=t+1800)
                response = jsonify(ok=True)
                response.set_cookie(cookie,sid,path=path,secure=bool(ingress),httponly=True,samesite="Strict",max_age=1800)
                return response
            session = sessions.get(sid)
            if not session or session["peer"] != peer:
                abort(401)
            if action == "leave":
                del sessions[sid]
                response = jsonify(ok=True)
                response.delete_cookie(cookie,path=path,secure=bool(ingress))
                return response
            if action not in ("review","do"):
                abort(404)
            try:
                with home.service.lock:
                    if action == "do" and not trusted(force=True):
                        abort(403)
                    if now() >= session["until"]:
                        abort(401)
                    if action == "review" and (not data or data == {"refresh":True}):
                        if data or not home.latest or home.latest["session"] != home.service.session or (
                                home.latest["generation"] != home.service.generation or
                                not home.service.adapter() or
                                home.latest["revision"] != home.service.adapter().revision):
                            home.poll()
                        return jsonify(home.snapshot(session))
                    if action == "do":
                        try:
                            return jsonify(home.perform(session,data))
                        finally:
                            if data.get("action") not in ("preview", "preview_saved"):
                                home.latest = None
                                home.state = "Connecting"
            except lib.LibraryError:
                if data.get("action") == "create":
                    return jsonify(message="Not saved. Use a unique printable name up to 64 characters. If this continues, ask the administrator to check storage."), 409
                return jsonify(message="Library unavailable. Ask the administrator to review it."), 409
            except ActivationError as error:
                # Fixed stage and outcome only. Never return arbitrary exception text.
                return jsonify(message=str(error).replace("Use Review current state.", "Check lights and tap Refresh.")), 409
            except (ValueError, KeyError, TypeError):
                return jsonify(message="Review expired, changed or invalid. Tap Refresh and review before confirming again."), 409
            except (EdgeError, OSError):
                return jsonify(message="Action unverified. Check the lights and tap Refresh. Ask an administrator to review playback if locked."), 409
            abort(400)
    return app


class VoiceAdapter:
    """Trusted in-process bridge prototype. No network endpoint or Alexa account."""
    def __init__(self, home, scenes):
        self.home, self.scenes = home, dict(scenes)

    def directive(self, name, value=None):
        with self.home.service.lock:
            self.home.poll()
            return self._dispatch(name,value)

    def _dispatch(self, name, value):
        session = {}
        state = self.home.snapshot(session)
        check(state["status"] == "Connected" and not state["locked"])
        data = dict(action=name, ticket=state["ticket"], confirm=True)
        if name == "preset":
            identity = self.scenes[value]
            sim = self.home.service.adapter()
            match = [k for k,v in sim.record["identities"].items() if v == identity]
            check(len(match) == 1)
            data["name"] = match[0]
        elif name == "brightness":
            data["percent"] = value
        else:
            check(name in ("on","off","automatic") and value is None)
        return self.home.perform(session,data)
