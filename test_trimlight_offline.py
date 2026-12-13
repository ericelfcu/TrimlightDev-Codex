"""In-memory offline requests. Inspect the live entry point only as syntax."""
import ast
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
import runpy
import sys
from contextlib import ExitStack
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from test_trimlight_safety import isolated
from trimlight_offline import ASSETS, ORIGIN, create_dashboard, OfflineAdapter
import trimlight_library as library
from trimlight_safety import OfflineError
from trimlight_simulator import Controller, pattern

SOURCE = Path(__file__).parent / "trimlight-web/app.py"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))
WEB = SOURCE.parent
HTML = (WEB / "dashboard.html").read_text(encoding="utf-8")
SCRIPT = (WEB / "static/dashboard.js").read_text(encoding="utf-8")
TEST_TOKEN = "mock" * 12
ENV = {"TRIMLIGHT_OFFLINE": "1", "TRIMLIGHT_SIMULATOR_TOKEN": TEST_TOKEN}
AUTH = "Basic " + b64encode(("simulator:" + TEST_TOKEN).encode()).decode()


def authorized(app):
    client = app.test_client()
    client.environ_base.update(HTTP_AUTHORIZATION=AUTH, HTTP_ORIGIN=ORIGIN)
    page = client.get("/", base_url=ORIGIN).get_data(as_text=True)
    csrf = re.search(r'name="csrf-token" content="([^"]+)"', page)[1]
    client.environ_base["HTTP_X_CSRF_TOKEN"] = csrf
    return client


def activation(state, *, name=None, number=None):
    """Bind test clicks to the exact selection seen when rendering the controls."""
    if name is not None:
        effect = next(e for e in state["effects"] if e["name"] == name)
        action = dict(command="preset", name=name)
    else:
        effect = next(e for e in state["effects"] if e["id"] == number)
        action = dict(command="saved_effect", effectId=number)
    return dict(action, identity=effect["identity"], revision=state["revision"])


class DashboardTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(os, "environ", ENV.copy()))
        for name in ("load_live_cli", "run_controller", "read_credentials", "open_http"):
            stack.enter_context(patch("trimlight_safety." + name, side_effect=AssertionError(name)))
        # Only packaged resources may be read at construction.
        read = Path.read_text
        def resource(path, **kwargs):
            self.assertIn(path, [WEB / "simulator.html", WEB / "dashboard.html",
                                 WEB / "data/animations.json", *(WEB / "static" / a for a in ASSETS)])
            return read(path, **kwargs)
        with patch.object(Path, "read_text", resource), patch.object(
                Path, "home", side_effect=AssertionError("home access")):
            store = stack.enter_context(patch("trimlight_offline.library.LibraryStore")).return_value
            store.read.return_value = library.snapshot(library.samples())
            self.app = create_dashboard()
        self.app.testing = True
        self.app.config["SERVER_NAME"] = ORIGIN.split("//")[1]
        self.client = authorized(self.app)
        stack.enter_context(isolated())

    def get(self, path):
        result = self.client.get("/offline/api/" + path)
        self.assertEqual(result.status_code, 200, result.data)
        return result.get_json()

    def post(self, path, expected=200, **data):
        if expected == 200 and path == "preset/christmas":
            data["revision"] = self.get(path)["revision"]
        if expected == 200 and path == "schedules/save":
            state = self.get("schedules")
            data.update(revision=state["revision"], identity=next(
                e["identity"] for e in state["effects"] if e["id"] == data["proposed"]["effectId"]))
        result = self.client.post("/offline/api/" + path, json=data)
        self.assertEqual(result.status_code, expected, result.data)
        return result.get_json()

    def bulbs(self, tick=0):
        return self.get(f"frame?tick={tick}")["bulbs"]

    def test_fail_closed(self):
        for flag in ("0", "false", "", "garbage", "1"):
            os.environ["TRIMLIGHT_OFFLINE"] = flag
            self.assertTrue(self.get("health")["offline"])
        del os.environ["TRIMLIGHT_OFFLINE"]
        with self.assertRaises(OfflineError):
            create_dashboard()
        for url in ("/", "/offline/api/frame", "/api/action"):
            self.assertEqual(self.client.get(url).status_code, 503)
        self.assertEqual(self.client.post("/offline/api/reset").status_code, 503)

    def test_no_fallback(self):
        with patch.object(Controller, "frame", side_effect=RuntimeError("broken")):
            with self.assertRaisesRegex(RuntimeError, "broken"):
                self.client.get("/offline/api/frame")
        with patch("trimlight_offline.Controller", side_effect=RuntimeError("unavailable")):
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                self.post("reset")
        self.assertEqual(self.bulbs(), [0]*387)
        self.assertEqual(self.client.get("/api/controller").status_code, 404)
        self.assertEqual(self.client.post("/api/action").status_code, 404)
        self.assertEqual(self.client.post("/offline/api/reset",
                         headers={"Origin": "https://other.invalid"}).status_code, 403)
        self.post("unknown", 400)

    def test_shared_markup_and_api_coverage(self):
        page = self.client.get("/")
        self.assertIn("connect-src 'self'", page.headers["Content-Security-Policy"])
        text = page.get_data(as_text=True)
        self.assertIn("OFFLINE SIMULATION", text)
        self.assertNotRegex(text, r'(?<!/offline)/api/')
        self.assertNotIn("actual schedule", text)
        self.assertIn("sim-map", text)
        paths = {p for p in re.findall(r'"([a-z/-]+)(?:\?name=)?"', SCRIPT)
                 if "/" in p or p in {"controller", "action", "zones", "animations",
                                      "schedules", "animation-presets"}}
        live = {d.args[0].value[5:] for f in TREE.body if isinstance(f, ast.FunctionDef)
                for d in f.decorator_list if isinstance(d, ast.Call)
                and ast.unparse(d.func) == "_live.route" and d.args[0].value.startswith("/api/")}
        self.assertTrue(live - {"health"} <= paths, live - paths)
        self.assertEqual(self.get("controller")["mode"], "Off")

    def test_zone_ranges_color_and_restore(self):
        self.post("zone/start", mode="off")
        expected = [0]*387
        zones = self.get("zones")["zones"]
        self.assertEqual(len(zones), 18)
        for i, z in enumerate(zones, 1):
            self.post("zone/set", zone=i, color=f"#{i:06x}")
            expected[z["Start"]-1:z["End"]] = [i]*z["Count"]
            self.assertEqual(self.bulbs(), expected)
        self.assertNotIn(0, expected)
        self.post("zone/set", zone=18, color="#000000")
        self.assertEqual(self.bulbs()[-10:], [0]*10)
        self.post("zone/on", zone=18)
        self.assertEqual(self.bulbs(), expected)
        self.post("zone/start", mode="preserve")
        self.assertEqual(self.bulbs(), expected)

    def test_animated_masks(self):
        self.post("zone/animated/start")
        before = self.bulbs(1)
        self.assertNotEqual(before, self.bulbs())
        self.post("zone/animated/color", zone=1, color="#ff0102")
        self.post("zone/animated/off", zone=1)
        self.assertTrue(self.get("zone/state")["disabledZones"][0])
        self.assertEqual(self.bulbs(1), [0]*20 + before[20:])
        self.post("zone/animated/on", zone=1)
        self.assertEqual(self.bulbs(1)[:20], [0xff0102]*20)
        self.post("zone/animated/restore", zone=1)
        self.assertEqual(self.bulbs(1), before)

    def test_manual_brightness_and_reset(self):
        self.post("solid", color="#ff8000")
        self.post("brightness", value=128)
        self.assertEqual(self.bulbs(), [0x804000]*387)
        self.post("paint", zone=18, color="#0000ff")
        self.assertEqual(self.bulbs(), [0x804000]*377 + [128]*10)
        self.post("power", mode=0)
        self.assertFalse(any(self.bulbs()))
        self.post("power", mode=1)
        self.assertEqual(self.bulbs(), [0x804000]*377 + [128]*10)
        self.assertFalse(any(OfflineAdapter().frame(0)["bulbs"]))
        self.post("reset")
        self.assertFalse(any(self.bulbs()))
        self.assertEqual(self.get("frame")["brightness"], 255)

    def test_presets(self):
        names = self.get("animation-presets")["presets"]
        self.assertEqual(set(names), set(re.findall(r'data-preset="([A-Za-z]+)"', HTML)))
        for name in names:
            self.assertTrue(self.get("animation-preview/preset?name=" + name)["colors"])
            self.post("action", **activation(self.get("schedules"), name=name))
            self.assertTrue(any(self.bulbs()))
        before = self.bulbs()
        self.post("preset/christmas", mode=5, brightness=100, speed=77)
        self.assertEqual(self.bulbs(), before)
        self.assertEqual(self.get("preset/christmas")["speed"], 77)
        self.post("action", **activation(self.get("schedules"), number=1))
        self.assertEqual(self.bulbs(), [0xffffff]*387)

    def test_every_catalog_entry_and_nested_preview(self):
        self.post("paint", zone=3, color="#aa33ff")
        before = self.bulbs()
        catalog = self.get("animations")
        for family, count in (("custom", 17), ("builtin", 180)):
            self.assertEqual(len(catalog[family]), count)
            for entry in catalog[family]:
                effect = pattern([0xffffff, 0], mode=entry["mode"])
                if family == "builtin":
                    effect = dict(category=0, mode=entry["mode"], brightness=255, speed=127)
                self.post("animation-preview/start", **effect)
                self.assertTrue(any(self.bulbs(1)))
        self.assertTrue(self.get("animation-preview/status")["restoreAvailable"])
        self.post("animation-preview/restore")
        self.assertEqual(self.bulbs(), before)
        self.post("animation-preview/restore", 400)

    def test_schedule_review_timer_and_clock(self):
        for slot in self.get("schedules")["schedules"]:
            original = dict(id=slot["id"], enable=slot["enabled"], effectId=slot["effectId"],
                            repetition=slot["repetition"], startTime=slot["start"], endTime=slot["end"])
            state = self.get("schedules")
            data = dict(original=original, proposed=dict(original, enable=True, repetition=0),
                        revision=state["revision"], identity=next(e["identity"] for e in state["effects"]
                                                                 if e["id"] == original["effectId"]))
            self.assertTrue(self.post("schedules/save", **data)["verified"])
            self.post("schedules/save", 400, **data)
        self.post("action", command="timer")
        self.post("clock", value="2026-01-05T17:59")
        self.assertFalse(any(self.bulbs()))
        self.post("clock", advance=1)
        self.assertEqual(self.bulbs(), [0xffffff]*387)
        self.post("animation-preview/start", **pattern([255]))
        self.post("clock", advance=1440)
        self.post("animation-preview/restore")
        self.assertFalse(any(self.bulbs()))
        self.assertEqual(self.get("frame")["mode"], "Timer")

    def test_invalid_commands_preserve_state(self):
        self.post("action", **activation(self.get("schedules"), number=2))
        before = self.get("frame")
        for path, data in [
            ("paint", dict(zone=19, color="#abcdef")), ("paint", dict(zone=True, color="red")),
            ("power", dict(mode=3)), ("solid", dict(color="#xyzzzz")),
            ("brightness", dict(value=-1)), ("clock", dict(value="invalid")),
            ("action", dict(command="saved_effect", effectId=500)),
            ("animation-preview/start", dict(category=1)), ("zone/on", dict(zone=1)),
            ("schedules/save", dict(original={}, proposed={}))
        ]:
            self.post(path, 400, **data)
            self.assertEqual(self.get("frame"), before)

    def test_auth_host_origin_csrf_and_content_type(self):
        self.post("solid", color="#330011")
        before = self.get("frame")
        route = "/offline/api/reset"
        for field, status in (("HTTP_AUTHORIZATION", 401), ("HTTP_ORIGIN", 403),
                              ("HTTP_X_CSRF_TOKEN", 403)):
            for value in (None, "invalid"):
                with self.subTest(field=field, value=value):
                    with patch.dict(self.client.environ_base):
                        if value is None:
                            del self.client.environ_base[field]
                        else:
                            self.client.environ_base[field] = value
                        self.assertEqual(self.client.post(route, json={}).status_code, status)
        for host in ("127.0.0.1:5001", "localhost:5002", "other.invalid:5002"):
            r = self.client.post(route, headers={"Host": host, "Origin": "http://" + host}, json={})
            self.assertIn(r.status_code, (400, 403))
        self.assertEqual(self.client.post(route, json={}, environ_overrides={
            "REMOTE_ADDR": "192.0.2.1"}).status_code, 403)
        for url in ("/", "/offline/api/frame", "/offline/assets/dashboard.js"):
            self.assertEqual(self.app.test_client().get(url).status_code, 401)
        for content in ("text/plain", "application/x-www-form-urlencoded", "application/xml"):
            self.assertEqual(self.client.post(route, data="{}", content_type=content).status_code, 415)
        for body in ("{", "[]", "null", "true", '{"invalid":true}', '{"a":NaN}'):
            self.assertEqual(self.client.post(route, data=body, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(route, data=" "*65537,
                                          content_type="application/json").status_code, 413)
        self.assertEqual(before, self.get("frame"))

    def test_strict_shapes_and_atomic_writes(self):
        self.post("paint", zone=5, color="#ffeedd")
        before = self.get("frame")
        for raw in ('{"mode":0,"mode":1}', '{"mode":true}', '{"mode":1.0}', '{"mode":1,"x":1}'):
            self.assertEqual(self.client.post("/offline/api/power", data=raw,
                                              content_type="application/json").status_code, 400)
        self.post("clock", 400, value="2026-02-01T00:00", advance=30)
        self.post("animation-preview/start", 400, **dict(pattern([1]), extra=1))
        self.post("zone/animated/start", 400, mode="off")
        self.post("brightness", 400, value=True)
        self.post("reset", 400, value=True)
        # Simulate failure after switch() and before the effect is installed.
        original = Controller.api_post
        def interrupted(edge, endpoint, *args):
            if endpoint == "device/effect/preview":
                raise RuntimeError("interrupted")
            return original(edge, endpoint, *args)
        with patch.object(Controller, "api_post", interrupted), self.assertRaises(RuntimeError):
            self.post("solid", color="#333333")
        self.assertEqual(before, self.get("frame"))

    def test_csp_and_assets(self):
        page = self.client.get("/")
        text = page.get_data(as_text=True)
        self.assertIn('data-api-base="/offline/api/"', text)
        self.assertNotIn("unsafe-", page.headers["Content-Security-Policy"])
        self.assertNotRegex(text, r'<style|<script>|\son\w+=|\sstyle=')
        for name in ASSETS:
            path = "/offline/assets/" + name
            self.assertIn(path, text)
            self.assertEqual(self.client.get(path).status_code, 200)
        for path in ("app.py", "simulator.html", "../app.py", "data/animations.json"):
            self.assertEqual(self.client.get("/offline/assets/" + path).status_code, 404)

    def test_scheduled_effect_latches_until_next_activation(self):
        original = dict(id=0, enable=False, effectId=1, repetition=1,
                        startTime=dict(hours=18, minutes=0), endTime=dict(hours=22, minutes=0))
        christmas = next(e["id"] for e in self.get("schedules")["effects"] if e["name"] == "Christmas")
        self.post("schedules/save", original=original,
                  proposed=dict(original, effectId=christmas, enable=True, endTime=dict(hours=1, minutes=0)))
        self.post("clock", value="2026-01-05T19:00")
        self.post("power", mode=2)
        before = self.bulbs()
        self.assertTrue(all(before))
        self.post("preset/christmas", mode=0, speed=100, brightness=0)
        self.assertEqual(self.bulbs(), before)
        self.post("clock", value="2026-01-06T00:30")
        self.assertEqual(self.bulbs(), before)
        self.post("clock", value="2026-01-06T19:00")
        self.assertFalse(any(self.bulbs()))

    def test_restore_after_manual_transitions_and_discard(self):
        self.post("zone/animated/start")
        self.post("zone/animated/color", zone=3, color="#ff0000")
        self.post("zone/animated/off", zone=4)
        self.post("brightness", value=210)
        original = self.get("frame?tick=3")
        zones = self.get("zone/state")
        self.post("animation-preview/start", **pattern([1,2]))
        for path, data in (("paint", dict(zone=7, color="#aabbcc")),
                           ("action", activation(self.get("schedules"), name="Christmas")),
                           ("action", dict(command="timer")), ("power", dict(mode=0)),
                           ("brightness", dict(value=10)),
                           ("animation-preview/start", pattern([3,4]))):
            self.post(path, **data)
            self.assertTrue(self.get("animation-preview/status")["restoreAvailable"])
        self.post("animation-preview/restore")
        self.assertEqual(self.get("frame?tick=3"), original)
        self.assertEqual(self.get("zone/state"), zones)
        self.post("animation-preview/start", **pattern([100]))
        before = self.bulbs()
        self.post("reset", 409)
        self.assertTrue(self.get("frame")["restoreAvailable"])
        self.post("animation-preview/discard")
        self.assertEqual(self.bulbs(), before)
        self.assertFalse(self.get("frame")["restoreAvailable"])
        self.post("animation-preview/restore", 400)

    def test_clock_bounds_and_overnight(self):
        orig = dict(id=0, enable=False, effectId=1, repetition=1,
                    startTime=dict(hours=18, minutes=0), endTime=dict(hours=22, minutes=0))
        self.post("schedules/save", original=orig,
                  proposed=dict(orig, enable=True, endTime=dict(hours=1, minutes=0)))
        self.post("power", mode=2)
        self.post("clock", value="2000-01-01T00:20")
        self.assertTrue(all(self.bulbs()))
        self.post("clock", value="2099-12-31T23:59")
        before = self.get("frame")
        for value in ("0001-01-01T00:20", "1999-12-31T23:59", "2100-01-01T00:00",
                      "2026-02-29T00:00", "2026-1-1T1:2", None):
            self.post("clock", 400, value=value)
        self.post("clock", 400, advance=1)
        self.post("clock", 400, running=True)
        self.assertEqual(before, self.get("frame"))

    def test_shared_monotonic_clock(self):
        second = authorized(self.app)
        with patch("trimlight_offline.time.monotonic", return_value=100) as now:
            self.post("clock", running=True)
            now.return_value += 4.7
            self.assertEqual(self.get("frame")["clock"], "2026-01-05T12:04")
            self.assertEqual(second.get("/offline/api/frame").json["clock"], "2026-01-05T12:04")
            second.post("/offline/api/clock", json={"running": True})
            now.return_value += 0.4
            self.post("clock", running=False)
            now.return_value += 500
            self.assertEqual(self.get("frame")["clock"], "2026-01-05T12:05")
            self.post("clock", value="2099-12-31T23:58")
            self.post("clock", running=True)
            now.return_value += 500
            self.assertFalse(self.get("frame")["running"])
            self.assertEqual(self.get("frame")["clock"], "2099-12-31T23:59")

    def test_concurrent_writes_are_serialized(self):
        clients = [authorized(self.app) for _ in range(18)]
        def update(zone):
            client = clients[zone - 1]
            r = client.post("/offline/api/paint", json={"zone": zone, "color": f"#{zone:06x}"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(client.post("/offline/api/clock", json={"advance": 1}).status_code, 200)
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(update, range(1, 19)))
        self.assertEqual(self.get("frame")["clock"], "2026-01-05T12:18")
        self.assertEqual(set(self.bulbs()), set(range(1, 19)))


class StartupTests(unittest.TestCase):
    def test_launcher_is_offline_only(self):
        launcher = WEB / "offline_app.py"
        with patch.object(os, "environ", {}), self.assertRaises(OfflineError):
            runpy.run_path(str(launcher))
        with patch.object(os, "environ", {"TRIMLIGHT_OFFLINE": "1"}), self.assertRaises(OfflineError):
            create_dashboard()
        for value in ("", "0", "false", "1"):
            with patch.object(os, "environ", dict(ENV, TRIMLIGHT_OFFLINE=value)), \
                    patch("flask.Flask.run") as run, patch.object(Path, "home", side_effect=AssertionError):
                before = set(sys.modules)
                module = runpy.run_path(str(launcher), run_name="__main__")
                run.assert_called_once_with(host="127.0.0.1", port=5002, debug=False,
                                            use_reloader=False, load_dotenv=False)
                self.assertFalse({"app", "trimlight_cli", "trimlight"} & (set(sys.modules)-before))
                self.assertTrue(all(rule.rule == "/" or rule.rule.startswith("/offline/")
                                    for rule in module["app"].url_map.iter_rules()))

    def test_live_template_contract_without_running_app(self):
        from flask import Flask, render_template_string
        with Flask("mock").app_context():
            page = render_template_string(HTML, simulation=False, api_base="/api/", asset_base="/static/")
        self.assertIn('data-api-base="/api/"', page)
        self.assertIn('data-mode="live"', page)
        self.assertNotIn("csrf-token", page)
        self.assertNotIn("simulator.", page)
        for name in ("dashboard.js", "dashboard.css"):
            self.assertIn("/static/" + name, page)
            self.assertTrue((WEB/"static"/name).is_file())

    def test_restart_invalidates_old_csrf(self):
        with patch.object(os, "environ", ENV.copy()):
            first = authorized(create_dashboard())
            second = authorized(create_dashboard())
            old = first.environ_base["HTTP_X_CSRF_TOKEN"]
            r = second.post("/offline/api/reset", base_url=ORIGIN, headers={"X-CSRF-Token": old}, json={})
            self.assertEqual(r.status_code, 403)

    def test_missing_resources_abort_startup(self):
        is_file = Path.is_file
        for name in ("dashboard.html", "simulator.html", "data/animations.json",
                     *("static/" + a for a in ASSETS)):
            with self.subTest(name=name), patch.object(os, "environ", ENV.copy()), \
                    patch.object(Path, "is_file", lambda path: path != WEB/name and is_file(path)), \
                    self.assertRaises(OfflineError):
                create_dashboard()
