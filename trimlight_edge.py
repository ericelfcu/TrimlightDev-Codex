"""Opt-in Trimlight Edge transport and exact, bounded effect compilation."""
import base64
from contextlib import closing, contextmanager
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import stat
import time

import trimlight_library as lib
from trimlight_safety import OfflineError, require_live
from trimlight_simulator import BULBS, bounded, expand, pattern, validate_effect


class EdgeError(RuntimeError):
    """Only fixed messages suitable for an authenticated user."""


def category(error):
    # Never interpolate exception text or arbitrary exception class names.
    for kind in (TimeoutError, ConnectionError, OSError, json.JSONDecodeError,
                 ValueError, TypeError, KeyError, http.client.HTTPException, EdgeError):
        if isinstance(error, kind):
            return kind.__name__
    return "Other"


class ActivationError(EdgeError):
    """Only fixed stage labels, dispatch information and safe categories."""
    def __init__(self, stage, error, outcome, attempted):
        self.attempted = attempted
        kind = error.kind if isinstance(error, TransportFailure) else category(error)
        super().__init__(f"[{stage} / {kind}] {outcome} No automatic retry. Use Review current state.")


class TransportFailure(EdgeError):
    def __init__(self, message, error):
        self.kind = category(error)
        super().__init__(message)


class BeforeDispatch(TransportFailure):
    """The HTTP request method was never entered."""


@contextmanager
def stage(label, outcome="No lighting command sent.", *, attempted=False, sending=False):
    try:
        yield
    except Exception as error:
        if sending and isinstance(error, (BeforeDispatch, OfflineError)):
            outcome = ("Manual confirmed. Effect not sent." if attempted else "No lighting command sent.")
        else:
            attempted = attempted or sending
        raise ActivationError(label, error, outcome, attempted) from None


def check(condition, message):
    if not condition:
        raise EdgeError(message)


def enabled():
    require_live()
    check(os.environ.get("TRIMLIGHT_LIVE") == "1", "Live access is disabled.")


def credentials():
    """Read only on explicit discovery or subsequent authorized requests."""
    enabled()
    if os.name == "nt":
        from keyring.backends.Windows import WinVaultKeyring
        raw = WinVaultKeyring().get_password("Trimlight Companion", "edge")
    else:
        directory = Path.home() / ".config" / "trimlight-companion"
        path = directory / "edge.json"
        info = directory.lstat()
        check(directory.resolve() == directory and stat.S_ISDIR(info.st_mode)
              and info.st_uid == os.getuid() and not info.st_mode & 0o077,
              "Use a private Companion configuration directory.")
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
            info = os.fstat(file.fileno())
            check(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_nlink == 1
                  and not info.st_mode & 0o077 and info.st_size <= 4096,
                  "Use a private Companion credential file.")
            raw = file.read(4097)
    data = json.loads(raw, object_pairs_hook=lib.unique_object)
    client, secret = data["client_id"], data["client_secret"]
    check(isinstance(client, str) and re.fullmatch(r"[!-~]{1,256}", client)
          and isinstance(secret, str) and 1 <= len(secret) <= 2048, "Invalid local credentials.")
    return client, secret


def fingerprint(device_id):
    return hashlib.sha256(str(device_id).encode()).hexdigest()


class EdgeAPI:
    """Fixed HTTPS origin. No redirects, proxies, caller-specified URLs or retries."""
    def __init__(self, keys=credentials, connection=http.client.HTTPSConnection):
        self.keys = keys
        self.connection = connection

    def _request(self, resource, device=None, payload=None):
        try:
            enabled()
        except OfflineError:
            raise
        except EdgeError as error:
            raise BeforeDispatch("Live access disabled.", error) from None
        try:
            client, secret = self.keys()
        except Exception as error:
            raise BeforeDispatch("Cannot load Companion credentials. Check local setup.", error) from None
        try:
            timestamp = str(time.time_ns() // 1_000_000)
            signature = hmac.digest(secret.encode(), f"Trimlight|{client}|{timestamp}".encode(), "sha256")
            headers = {"Authorization": base64.b64encode(signature).decode("ascii"),
                       "S-ClientId": client, "S-Timestamp": timestamp}
            body = None
            if device is not None:
                headers["Content-Type"] = "application/json"
                body = lib.encode(dict(deviceId=device, payload=payload))
            enabled()
            conn = self.connection("trimlight.ledhue.com", timeout=12)
        except Exception as error:
            raise BeforeDispatch("Cannot prepare controller request.", error) from None
        dispatched = False
        try:
            with closing(conn):
                enabled()
                # Once request() starts, a raised exception cannot rule out delivery.
                dispatched = True
                conn.request("GET" if device is None else "POST",
                             "/trimlight/v1/oauth/resources/" + resource, body=body, headers=headers)
                response = conn.getresponse()
                check(response.status not in (401, 403), "Authentication failed. Check keys and system clock.")
                check(response.status == 200, "Cloud service unavailable or request refused.")
                raw = response.read(1048577)
            check(len(raw) <= 1048576, "Controller response too large.")
            data = json.loads(raw, object_pairs_hook=lib.unique_object)
            code = data["code"]
            check(type(code) is int, "Invalid cloud response.")
            if code != 0:
                raise EdgeError(f"Cloud rejected request (code {code}). Check permissions, keys and clock.")
            return data.get("payload")
        except Exception as error:
            if not dispatched:
                raise BeforeDispatch("Live access disabled.", error) from None
            if isinstance(error, EdgeError):
                raise
            raise TransportFailure("Cloud connection or response failed. Check connectivity and retry reads.", error) from None

    def discover(self):
        payload = self._request("devices")
        rows = payload.get("data") if isinstance(payload, dict) else None
        check(isinstance(rows, list), "Invalid discovery response.")
        result = {}
        for row in rows:
            device = row.get("deviceId") if isinstance(row, dict) else None
            check(type(device) in (int, str) and str(device).strip() and len(str(device)) <= 256,
                  "Invalid controller identity.")
            key = fingerprint(device)
            check(key not in result, "Ambiguous controller identity.")
            result[key] = dict(id=device, name=str(row.get("name") or "Edge")[:100],
                               firmware=str(row.get("fwVersionName") or "Unknown")[:64],
                               online=type(row.get("connectivity")) is int and row["connectivity"] == 1)
        return result

    def read(self, device):
        data = self._request("device/get", device, {})
        check(isinstance(data, dict) and data.get("deviceId", device) == device
              and type(data.get("deviceId", device)) is type(device), "Controller identity mismatch.")
        return data

    def mode(self, device, mode):
        self._request("device/update", device, {"switchState": bounded(mode, 2)})

    def preview(self, device, effect):
        self._request("device/effect/preview", device, clean_effect(effect))

    def view(self, device, number):
        self._request("device/effect/view", device, {"id": bounded(number, 255)})


def clean_effect(raw):
    """Whitelist fields, retaining only active segments and valid trailing padding."""
    check(isinstance(raw, dict), "Current effect cannot be captured.")
    fields = ("category", "mode", "speed", "brightness")
    result = {k: raw.get(k) for k in fields}
    if raw.get("category") == 0:
        result.update(pixelLen=raw.get("pixelLen"), reverse=raw.get("reverse"))
    else:
        pixels = raw.get("pixels")
        check(isinstance(pixels, list) and 1 <= len(pixels) <= 30, "Unsupported segment count.")
        result["pixels"] = []
        for index, item in enumerate(pixels):
            check(isinstance(item, dict) and item.get("index") == index, "Invalid segment order.")
            result["pixels"].append({k: item.get(k) for k in ("index", "color", "count", "disable")})
    validate_effect(result)
    if result["category"] == 1:
        while result["pixels"] and result["pixels"][-1]["count"] == 0:
            result["pixels"].pop()
        check(any(p["count"] for p in result["pixels"] if not p["disable"]), "Empty effect.")
    return result


def playback(data):
    mode = bounded(data.get("switchState"), 2)
    return dict(mode=mode, effect=clean_effect(data.get("currentEffect")) if mode == 1 else None)


def scale(rgb, brightness):
    return sum((((rgb >> shift) & 255) * brightness // 255) << shift for shift in (16, 8, 0))


def static_frame(effect, size=BULBS):
    check(effect["category"] == 1 and effect["mode"] == 0, "Partial changes require static lighting.")
    colors = expand(effect)
    return [scale(colors[i % len(colors)], effect["brightness"]) for i in range(size)]


def encode_frame(frame, size=BULBS):
    """Lossless run encoding only. Do not approximate a pattern that won't fit."""
    check(len(frame) == size, "Incorrect physical bulb count.")
    result = pattern([])
    runs = result["pixels"]
    for value in frame:
        if not runs or runs[-1]["color"] != value or runs[-1]["count"] == 60:
            runs.append(dict(index=len(runs), color=value, count=0, disable=False))
        runs[-1]["count"] += 1
    check(len(runs) <= 30, "This exact layout exceeds 30 segments. Simplify colors or use the simulator.")
    return clean_effect(result)


def compile_live(raw, layout):
    effect = lib.compile_preset(raw, layout)
    size = layout[-1]["End"]
    if not effect.get("overrides") and not effect.get("targets"):
        return clean_effect(effect)
    frame = static_frame(effect, size)
    for region in effect.get("overrides", ()):
        start, count = region["start"], region["count"]
        frame[start:start + count] = static_frame(region["effect"], count)
    if "targets" in effect:
        selected = lib.bulbs_in(effect["targets"], size)
        frame = [c if i in selected else 0 for i, c in enumerate(frame, 1)]
    return encode_frame(frame, size)


def paint(actual, layout, changes):
    check(isinstance(changes, list) and 1 <= len(changes) <= len(layout), "Select at least one zone.")
    size = layout[-1]["End"]
    frame = [0] * size
    if len(changes) != len(layout) and actual["mode"] != 0:
        check(actual["mode"] == 1, "Partial changes require static Manual mode or Off.")
        frame = static_frame(actual["effect"], size)
    seen = set()
    for item in changes:
        check(isinstance(item, dict) and set(item) == {"zone", "color", "brightness"}, "Invalid zone settings.")
        n = bounded(item["zone"], len(layout))
        check(n and n not in seen, "Duplicate or missing physical zone.")
        seen.add(n)
        row = layout[n - 1]
        value = scale(lib.color(item["color"]), bounded(item["brightness"], 255))
        frame[row["Start"]-1:row["End"]] = [value] * row["Count"]
    return encode_frame(frame, size)


def active_native(data):
    daily = data.get("daily")
    if not isinstance(daily, list) or any(not isinstance(row, dict) or type(row.get("enable")) is not bool
                                          for row in daily):
        return None
    return sum(row["enable"] for row in daily)


def state_hash(data):
    return lib.revision({k: data.get(k) for k in ("switchState", "currentEffect", "daily", "effects")})


def native_hash(data):
    return lib.revision({k: data.get(k) for k in ("daily", "effects")})


def playback_difference(actual, target):
    """Explain an exact comparison of validated playback using fixed labels only."""
    if actual == target:
        return None
    if actual["mode"] != target["mode"]:
        return "Operating mode changed."
    reported, expected = actual["effect"], target["effect"]
    if reported["category"] != expected["category"]:
        return "Effect type differs."
    differences = []
    if reported["brightness"] != expected["brightness"]:
        differences.append("brightness")
    if any(reported.get(k) != expected.get(k) for k in ("mode", "speed", "reverse", "pixelLen")):
        differences.append("animation parameters")
    if reported.get("pixels") != expected.get("pixels"):
        differences.append("colors or pixel assignments")
    # Unclassified differences must never count as matches.
    return "Mismatch in " + ", ".join(differences or ["effect identity"]) + "."


class Controller:
    """Identity is rediscovered before each operation. Never select the first device."""
    def __init__(self, api, pins, pause=time.sleep):
        self.api, self.pins, self.pause = api, pins, pause
        self.selected = None

    def devices(self):
        return [dict(key=key, approved=key in self.pins, **{k: row[k] for k in ("name","firmware","online")})
                for key, row in self.api.discover().items()]

    def read(self):
        check(self.selected in self.pins, "Select an approved controller.")
        row = self.api.discover().get(self.selected)
        check(row and row["online"] and fingerprint(row["id"]) == self.selected,
              "Selected controller is offline or missing.")
        data = self.api.read(row["id"])
        bounded(data.get("switchState"), 2)
        return row, data

    def apply(self, row, data, target, native=None):
        """No write retries. Check readback before claiming success."""
        with stage("ACT-01 initial validation"):
            device = row["id"]
            before = state_hash(data)
            settings = native_hash(data)
            switching = target["mode"] != data["switchState"]
            manual = target["mode"] == 1
            activate = manual and target["effect"] != "resume"
            if activate:
                if native is None:
                    clean_effect(target["effect"])
                else:
                    bounded(native, 255)
            if manual and not switching:
                playback(data)
            if switching and activate:
                clean_effect(data.get("currentEffect"))
                check(all(isinstance(data.get(k), list) for k in ("daily", "effects")),
                      "Incomplete native settings.")
                expected = state_hash(dict(data, switchState=1))

        if switching:
            label = "ACT-02 switch to Manual" if manual else "ACT-02 mode switch"
            with stage(label, "Mode outcome uncertain. No effect sent.", sending=True):
                self.api.mode(device, target["mode"])
            with stage("ACT-03 mode readback", "Mode outcome uncertain. No effect sent.", attempted=True):
                # A delayed read may still show the entire old state. Never
                # poll past conflicting evidence, even if it later disappears.
                for delay in (2, 1, 1):
                    self.pause(delay)
                    data = self.api.read(device)
                    if bounded(data.get("switchState"), 2) == target["mode"]:
                        break
                    check(state_hash(data) == before, "Conflicting mode readback.")
                else:
                    raise EdgeError("Mode unconfirmed.")
                if manual and not activate:
                    playback(data)
            with stage("ACT-04 native settings", "Mode confirmed. Native settings changed. No effect sent.",
                       attempted=True):
                check(native_hash(data) == settings, "Native settings changed.")
            if activate:
                # Compare raw fields, including metadata discarded by clean_effect.
                with stage("ACT-04 P4-1 playback", "Manual confirmed. currentEffect changed or unavailable. "
                           "Effect not sent.", attempted=True):
                    check(state_hash(data) == expected, "Playback changed.")

        if activate:
            # Capture the raw Manual state *after* P4-1, before the sole write.
            baseline = expected if switching else before
            label = "ACT-05 preview" if native is None else "ACT-05 saved effect"
            with stage(label, "Effect outcome uncertain.", attempted=switching, sending=True):
                if native is None:
                    self.api.preview(device, target["effect"])
                else:
                    self.api.view(device, native)
            return self._verify_effect(device, target, settings, baseline, native)
        return data

    def _verify_effect(self, device, target, settings, baseline, native):
        attempts = 3 if native is None and target["effect"]["category"] == 1 else 1
        for _ in range(attempts):
            with stage("ACT-06 effect readback", "Effect outcome uncertain. Readback unavailable.",
                       attempted=True):
                self.pause(1)
                data = self.api.read(device)
            with stage("ACT-07 final comparison",
                       "Playback uncertain. Incomplete or invalid controller information.", attempted=True):
                if native_hash(data) != settings:
                    reason = "Native settings changed."
                    break
                reason = playback_difference(playback(data), target)
                if reason is None:
                    return data
                # Only the exact pre-preview state warrants another read.
                if state_hash(data) != baseline:
                    break
        else:
            reason = "Previous playback still reported. Delay unconfirmed. " + reason
        raise ActivationError("ACT-07 final comparison", EdgeError(),
                              "Playback uncertain. " + reason, attempted=True)
