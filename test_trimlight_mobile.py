"""Synthetic home network, in-process HTTP clients and intercepted Chromium."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import test_trimlight_companion as fixtures
from trimlight_automation import Plans
from trimlight_companion import create_companion
from trimlight_library import LibraryStore
from trimlight_mobile import COOKIE, MARKER, MobileAccess

HOST = "192.168.1.10"
PHONE = "192.168.1.20"
PASSWORD = "mobileFixture" * 3


class MobileTests(unittest.TestCase):
    def test_household_changes_and_network_drift(self):
        phone=self.login()
        self.access.network_guard=Mock(return_value=True)
        version=phone.get("/edge/changes",base_url=self.base).json
        self.connect()
        updated=phone.get("/edge/changes",base_url=self.base).json
        self.assertNotEqual(version["session"],updated["session"])
        self.assertEqual(updated["revision"],self.app.extensions["companion"].adapter().revision)
        self.access.network_guard.return_value=False
        self.post(phone,"info",403)
        self.access.network_guard.assert_called_with(force=True)
        self.assertEqual(phone.get("/edge/changes",base_url=self.base).status_code,403)
        self.assertEqual(self.pc.get("/edge/changes",base_url=fixtures.ORIGIN).status_code,200)
        self.assertFalse(self.api.writes)

    def setUp(self):
        self.original = os.environ
        env = patch.object(os, "environ", fixtures.ENV.copy())
        env.start()
        self.addCleanup(env.stop)
        for path in ("http.client.HTTPSConnection.request", "trimlight_edge.credentials",
                     "trimlight_safety.read_credentials"):
            guard = patch(path, side_effect=AssertionError(path))
            guard.start()
            self.addCleanup(guard.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.api = fixtures.Fake()
        self.api.data.update(switchState=2, daily=[dict(enable=True)])
        self.store = LibraryStore(root / "library")
        self.access = MobileAccess(HOST, [PHONE], PASSWORD)
        self.origin = self.access.origin
        self.base = self.origin.replace("https:", "http:")
        self.app = create_companion(api=self.api, mobile=self.access, store=self.store, center=True,
                                    plans=Plans(root / "plans"), pause=lambda _: None)
        self.app.testing = True
        self.pc = self.app.test_client()
        self.pc.environ_base.update(HTTP_AUTHORIZATION=fixtures.AUTH, HTTP_ORIGIN=fixtures.ORIGIN)
        self.csrf(self.pc, fixtures.ORIGIN)

    def csrf(self, client, base):
        page = client.get("/", base_url=base)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(PASSWORD, page.text)
        self.assertNotIn(self.access.gateway, page.text)
        client.environ_base["HTTP_X_CSRF_TOKEN"] = re.search('name="csrf-token" content="([^"]+)"', page.text)[1]

    def client(self):
        client = self.app.test_client()
        client.environ_base.update(HTTP_X_COMPANION_GATEWAY=self.access.gateway, HTTP_ORIGIN=self.origin)
        return client

    def login(self):
        client = self.client()
        nonce = re.search('name="nonce" value="([^"]+)"', client.get("/", base_url=self.base).text)[1]
        response = client.post("/mobile/login", base_url=self.base, data=dict(password=PASSWORD, nonce=nonce))
        self.assertEqual(response.status_code, 303)
        cookie = client.get_cookie(COOKIE, domain=HOST)
        self.assertTrue(cookie.secure and cookie.http_only and cookie.same_site == "Strict")
        self.csrf(client, self.base)
        return client

    def post(self, client, action, status=200, **body):
        response = client.post("/edge/api/" + action, json=body,
                               base_url=fixtures.ORIGIN if client is self.pc else self.base)
        self.assertEqual(response.status_code, status, response.data)
        return response.json

    def command(self, state, **extra):
        return {**{k: state[k] for k in ("state", "session", "revision", "planRevision")},
                "confirm": True, **extra}

    def connect(self):
        session = self.post(self.pc, "info")["session"]
        return self.post(self.pc, "connect", key=fixtures.KEY, session=session)

    def test_launcher_reserves_loopback_and_isolates_proxy(self):
        import mobile_app
        waitress = Mock()
        binary = str(Path(sys.executable).resolve())
        with patch("builtins.print"), patch.dict(sys.modules, {"waitress": waitress}), patch.object(
                mobile_app, "create_companion", return_value=self.app), patch.object(
                mobile_app.subprocess, "Popen") as spawn, patch.object(
                mobile_app.threading, "Thread") as thread:
            proxy = spawn.return_value.__enter__.return_value
            proxy.wait.side_effect = [subprocess.TimeoutExpired("proxy", 2), 1]
            with self.assertRaisesRegex(RuntimeError, "stopped"):
                mobile_app.launch(self.access, binary)
            server = waitress.create_server
            self.assertEqual(server.call_args.kwargs["host"], "127.0.0.1")
            self.assertEqual(server.call_args.kwargs["port"], 5003)
            self.assertTrue(server.call_args.kwargs["clear_untrusted_proxy_headers"])
            self.assertFalse(server.call_args.kwargs["expose_tracebacks"])
            server.return_value.close.assert_called_once()
            self.assertEqual(thread.call_count, 2)
            self.assertFalse(any(k.startswith("TRIMLIGHT") for k in spawn.call_args.kwargs["env"]))
            self.assertNotIn(self.access.gateway, str(spawn.call_args.args))
            proxy.stdin.write.assert_called_once_with(self.access.config().encode())
            thread.reset_mock()
            proxy.wait.side_effect = [1]
            with self.assertRaisesRegex(RuntimeError, "failed to start"):
                mobile_app.launch(self.access, binary)
            thread.assert_not_called()

    def test_default_launcher_rejects_proxy_and_mobile_routes(self):
        app = create_companion(api=self.api, store=self.store, plans=self.app.extensions["companion"].plans)
        client = app.test_client()
        self.assertEqual(client.get("/", base_url=self.base).status_code, 403)
        headers = {"Authorization": fixtures.AUTH, MARKER: self.access.gateway}
        self.assertEqual(client.get("/", base_url=fixtures.ORIGIN, headers=headers).status_code, 403)
        self.assertFalse(self.api.log)

    def test_private_tls_configuration(self):
        for host, peer in (("0.0.0.0", PHONE), ("8.8.8.8", PHONE), (HOST, HOST),
                           (HOST, "10.0.0.4"), (HOST, "192.168.1.0/24"), (HOST, "127.0.0.1")):
            with self.assertRaises(ValueError):
                MobileAccess(host, [peer], PASSWORD)
        config = self.access.config()
        for directive in ("admin off", "persist_config off", "skip_install_trust",
                          "auto_https disable_redirects", self.origin, "bind " + HOST, "tls internal",
                          "not remote_ip " + PHONE, "respond @blocked 403", "lb_retries 0",
                          "reverse_proxy 127.0.0.1:5003", "keepalive off"):
            self.assertIn(directive, config)
        self.assertNotIn(PASSWORD, config)
        self.assertNotIn(fixtures.TOKEN, config)

    def test_no_forwarded_trust_or_unauthenticated_access(self):
        plain = self.app.test_client()
        spoof = {"X-Forwarded-Proto": "https", "X-Forwarded-For": PHONE, "Authorization": fixtures.AUTH}
        self.assertEqual(plain.get("/", base_url=self.base, headers=spoof).status_code, 403)
        self.assertEqual(plain.get("/", base_url=self.base, headers={MARKER:"fake"}).status_code, 403)
        client = self.client()
        self.assertEqual(client.get("/", base_url=self.base, environ_overrides={"REMOTE_ADDR": PHONE}).status_code, 403)
        self.assertEqual(client.get("/", base_url=fixtures.ORIGIN).status_code, 403)
        self.assertEqual(client.get("/offline/api/library", base_url=self.base).status_code, 401)
        self.post(client, "info", 401)
        self.assertEqual(client.post("/mobile/login", base_url=self.base, data=dict(password=PASSWORD)).status_code, 403)
        nonce = re.search('name="nonce" value="([^"]+)"', client.get("/", base_url=self.base).text)[1]
        for code in [401] * 5 + [429]:
            self.assertEqual(client.post("/mobile/login", base_url=self.base,
                                         data=dict(nonce=nonce, password="bad")).status_code, code)
        self.assertFalse(self.api.log)

    def test_expiry_logout_origin_and_cross_client_csrf(self):
        one, two = self.login(), self.login()
        for origin in ("http://" + self.access.authority, "null", self.origin + ".evil", fixtures.ORIGIN):
            one.environ_base["HTTP_ORIGIN"] = origin
            self.post(one, "info", 403)
        one.environ_base["HTTP_ORIGIN"] = self.origin
        one.environ_base["HTTP_X_CSRF_TOKEN"] = two.environ_base["HTTP_X_CSRF_TOKEN"]
        self.post(one, "info", 403)
        self.csrf(one, self.base)
        sid = one.get_cookie(COOKIE, domain=HOST).value
        self.assertEqual(one.post("/mobile/logout", base_url=self.base).status_code, 204)
        one.set_cookie(COOKIE, sid, domain=HOST)
        self.post(one, "info", 401)
        self.post(two, "info")
        with patch("trimlight_mobile.time.monotonic", return_value=1e12):
            self.post(two, "info", 401)
        self.assertFalse(self.api.log)

    def test_two_clients_restore_and_reject_same_state_replay(self):
        phone = self.login()
        state = self.connect()
        original = deepcopy(self.api.data)
        self.post(phone, "mode", **self.command(state, mode=1))
        self.post(self.pc, "mode", 409, **self.command(state, mode=0))
        reviewed = self.post(self.pc, "status", session=state["session"])
        self.assertTrue(reviewed["canRestore"])
        self.post(self.pc, "restore", **self.command(reviewed))
        self.assertEqual(self.api.data, original)
        self.post(phone, "mode", 409, **self.command(state, mode=1))
        self.post(phone, "disconnect", 409, session=state["session"], generation=state["generation"])
        self.assertEqual(self.api.writes, [("mode", 1), ("mode", 2)])

    def test_concurrent_submission_and_uncertain_write(self):
        state = self.connect()
        phone = self.login()
        def submit(client):
            base = self.base if client is phone else fixtures.ORIGIN
            return client.post("/edge/api/mode", base_url=base, json=self.command(state, mode=1)).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(submit, [self.pc, phone])), [200, 409])
        self.assertEqual(self.api.writes, [("mode", 1)])
        reviewed = self.post(phone, "status", session=state["session"])
        with patch.object(self.api, "preview", side_effect=TimeoutError("private")) as preview:
            for client in (phone, self.pc):
                self.post(client, "brightness", 409, **self.command(reviewed, brightness=50))
            preview.assert_called_once()

    def test_mobile_chromium(self):
        from playwright.sync_api import sync_playwright, expect
        client = self.app.test_client(use_cookies=False)
        failures = []
        signed_out = False

        def intercept(route):
            nonlocal signed_out
            req = route.request
            if not req.url.startswith(self.origin + "/"):
                failures.append("Non-local request")
                route.abort()
                return
            headers = {MARKER: self.access.gateway}
            for key, value in req.all_headers().items():
                if key in ("origin", "content-type", "x-csrf-token", "cookie"):
                    headers[key] = value
            with patch.object(os, "environ", fixtures.ENV.copy()):
                reply = client.open(req.url[len(self.origin):], base_url=self.base, headers=headers,
                                    method=req.method, data=req.post_data)
            if req.url == self.origin + "/mobile/logout" and reply.status_code == 204:
                signed_out = True
            # A pending simulator frame can arrive after session revocation.
            if signed_out and req.url.startswith(self.origin + "/offline/api/frame?"):
                self.assertEqual(reply.status_code, 401)
            elif reply.status_code >= 400:
                failures.append((req.url, reply.status_code))
            headers = dict(reply.headers)
            if "Set-Cookie" in headers:
                headers["Set-Cookie"] = reply.headers.getlist("Set-Cookie")[-1]
            if reply.status_code == 303:
                # Playwright does not reliably route a redirect's next hop
                # offline. Validate it, then navigate explicitly in Chromium.
                self.assertEqual(req.url, self.origin + "/mobile/login")
                self.assertEqual(headers.pop("Location"), "/")
                headers.pop("Content-Length", None)
                route.fulfill(status=200, headers=headers, body="<p>Signed in</p>")
            else:
                route.fulfill(status=reply.status_code, headers=headers, body=reply.data)

        with patch.object(os, "environ", self.original), sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"), headless=True,
                args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            try:
                context = browser.new_context(offline=True, service_workers="block", is_mobile=True,
                                              has_touch=True, viewport={"width":375, "height":812})
                context.route("**/*", intercept)
                page = context.new_page()
                page.set_default_timeout(6000)
                page.on("pageerror", lambda e: failures.append(str(e)))
                page.goto(self.origin + "/")
                page.fill("input[name=password]", PASSWORD)
                with page.expect_response(self.origin + "/mobile/login") as login:
                    page.click("button[type=submit]")
                self.assertEqual(login.value.status, 200, failures)
                expect(page.locator("p")).to_have_text("Signed in")
                self.assertIn(COOKIE, [c["name"] for c in context.cookies(self.origin)])
                page.goto(self.origin + "/")
                expect(page.locator("#edge-discover")).to_be_visible()
                page.click("#edge-discover")
                page.click("#edge-connect")
                expect(page.locator("#edge-actual")).to_contain_text("Native timer")
                page.click('nav a[href="#zones"]')
                expect(page.locator('#cc-groups > div')).to_have_count(18)
                expect(page.locator("#edge-zones input[type=checkbox]")).to_have_count(18)
                for width in (320, 390, 768, 1024):
                    page.set_viewport_size({"width":width, "height":812})
                    self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                    self.assertTrue(page.locator("#edge").evaluate(
                        "e=>e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().right<=innerWidth+1"))
                for width in (375, 768):
                    page.set_viewport_size({"width":width, "height":812})
                    for view in ("designs","studio","plans","preview","settings","zones","home"):
                        page.click('nav a[href="#'+view+'"]')
                        expect(page.locator("#"+view)).to_be_visible()
                        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), width, view)
                page.set_viewport_size({"width":375, "height":812})
                page.click('nav a[href="#home"]')
                page.select_option("#edge-preset", label="CandyCane")
                page.once("dialog", lambda d: d.dismiss())
                page.click("#edge-send")
                self.assertFalse(self.api.writes)
                page.on("dialog", lambda d: d.accept())
                page.click("#edge-send")
                expect(page.locator("#edge-restore")).to_be_enabled()
                page.click("#edge-refresh")
                expect(page.locator("#edge-actual")).to_contain_text("Manual")
                page.click("#edge-off")
                expect(page.locator("#edge-actual")).to_contain_text("Off")
                page.click('nav a[href="#zones"]')
                page.locator("#edge-zones input[type=checkbox]").last.check()
                page.click("#edge-apply")
                expect(page.locator("#edge-actual")).to_contain_text("Manual")
                self.assertEqual(fixtures.static_frame(self.api.data["currentEffect"])[-10:], [0x007aff]*10)
                page.click('nav a[href="#home"]')
                page.click("#edge-restore")
                expect(page.locator("#edge-actual")).to_contain_text("Native timer")
                self.assertEqual(self.api.data["daily"], [dict(enable=True)])
                before = len(self.api.writes)
                page.click('nav a[href="#designs"]')
                page.click("#cc-new")
                page.fill("#lib-name","Mobile")
                page.click("#lib-save")
                expect(page.locator("#lib-message")).to_contain_text("Saved locally")
                page.click('nav a[href="#designs"]')
                page.fill("#cc-search","Mobile")
                page.locator("#cc-cards button",has_text="Edit").click()
                page.select_option("#lib-base select","2")
                page.click("#lib-preview")
                expect(page.locator("#sim-map i")).to_have_count(387)
                page.click("#lib-save")
                expect(page.locator("#lib-message")).to_contain_text("Saved locally")
                page.click('nav a[href="#home"]')
                self.assertEqual(len(self.api.writes),before)
                page.click("#edge-logout")
                expect(page.locator("input[name=password]")).to_be_visible()
                self.assertFalse(failures, failures)
            finally:
                browser.close()
