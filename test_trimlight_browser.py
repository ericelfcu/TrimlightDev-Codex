"""Optional headless browser suite. No server, network or production imports."""
import importlib.util
import json
import os
import shutil
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import io

from trimlight_library import LibraryStore
from test_trimlight_library import house, large_export

from test_trimlight_offline import AUTH, ENV, ORIGIN, create_dashboard, isolated


@unittest.skipUnless(importlib.util.find_spec("playwright"), "Requires Playwright and Chromium")
class BrowserTests(unittest.TestCase):
    def test_simulator_dashboard(self):
        self.run_dashboard()

    def test_zone_identifier_edits(self):
        from playwright.sync_api import expect

        def check(page, new_tab, expected_errors):
            for padding in ("layout", "none", "maps"):
                layout, presets = house()
                if padding == "layout":
                    for index, zone in ((0, "01"), (1, "02"), (17, "018")):
                        layout[index]["Zone"] = zone
                raw = presets["Nebraska"]
                raw["ZoneEffects"] = {str(i): dict(Colors=["Blue"], Speed="03", BulbsPerColor="2")
                                      for i in (1, 2, 18)}
                if padding == "maps":
                    for field in ("Zones", "ZoneEffects"):
                        for key in ("1", "2", "18"):
                            raw[field]["0" + key] = raw[field].pop(key)
                page.locator("#library summary").last.click()
                for key, value in (("zones", layout), ("presets", presets)):
                    page.set_input_files("#lib-" + key, {"name": key + ".json",
                        "mimeType": "application/json", "buffer": json.dumps(value).encode()})
                with page.expect_navigation():
                    page.click("#lib-import-house")
                page.select_option("#lib-list", "Nebraska")
                expect(page.locator("#lib-overrides input:checked")).to_have_count(3)
                page.fill("#lib-description", "Description only")
                page.click("#lib-save")
                expect(page.locator("#lib-message")).to_contain_text("Saved locally")
                doc = page.evaluate("async () => (await (await dashboardRequest('library')).json()).document")
                self.assertEqual(doc["zones"], layout)
                self.assertEqual(doc["presets"]["Nebraska"], dict(raw, Description="Description only"))

        self.run_dashboard(check)

    def test_stale_activation_two_tabs(self):
        from playwright.sync_api import expect

        def check(page, new_tab, expected_errors):
            page.click("#toggle-all-presets")
            button = page.locator("#all-presets-grid button", has_text="Everyday")
            expect(button).to_have_count(1)
            page.select_option("#lib-list", "Everyday")
            other = new_tab()
            ids = other.evaluate("""async () => {
                const read = async () => (await dashboardRequest('library')).json();
                const update = async (op, data) => dashboardRequest('library/' + op, {
                    method:'POST', body: JSON.stringify({revision:(await read()).revision, ...data})});
                const before = await read();
                await update('delete', {name:'Everyday',confirm:'Everyday'});
                await update('create', {name:'Everyday',preset:{Colors:['Blue']}});
                return [before.document.ids.Everyday, (await read()).document.ids.Everyday];
            }""")
            self.assertEqual(ids[0], ids[1])
            for control in (button, page.locator('[data-preset="Everyday"]'), page.locator("#lib-play")):
                expected_errors.append(("/offline/api/action", 400))
                with page.expect_response("**/api/action") as response:
                    control.click()
                self.assertEqual(response.value.status, 400)
                expect(page.locator("#sim-error")).to_contain_text("Library changed")
                frame = other.evaluate("async () => (await (await dashboardRequest('frame')).json()).bulbs")
                self.assertEqual(frame, [0]*387)
            page.reload()
            page.select_option("#lib-list", "Everyday")
            page.click("#lib-play")
            expect(page.locator("#sim-map i").first).to_have_css("color", "rgb(0, 0, 255)")

        self.run_dashboard(check)

    def test_center_preview_without_transport(self):
        from playwright.sync_api import expect
        def check(page, new_tab, expected_errors):
            expect(page.locator("#edge")).to_have_count(0)
            page.click('nav a[href="#designs"]')
            page.click("#cc-new")
            page.fill("#lib-name","North")
            page.select_option("#lib-type","Builtin")
            page.select_option("#lib-builtin","179")
            page.check("#lib-reverse")
            page.click("#lib-preview")
            expect(page.locator("#sim-restore")).to_be_enabled()
            page.click("#lib-save")
            expect(page.locator("#lib-message")).to_contain_text("Saved locally")
            second = new_tab()
            second.click('nav a[href="#studio"]')
            second.select_option("#lib-list","North")
            expect(second.locator("#lib-reverse")).to_be_checked()
            expect(second.locator("#lib-builtin")).to_have_value("179")
            second.select_option("#lib-type","Pattern")
            second.select_option("#lib-base select","3")
            second.click("#lib-save")
            expect(second.locator("#lib-message")).to_contain_text("Saved locally")
            second.click('nav a[href="#designs"]')
            second.select_option("#cc-filter","Animated")
            expect(second.locator("#cc-cards")).to_contain_text("North")
            expect(second.locator("#cc-cards button.physical")).to_have_count(0)
        self.run_dashboard(check,center=True)

    def run_dashboard(self, scenario=None, *, center=False):
        from playwright.sync_api import sync_playwright, expect

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve() / "private"

        def restart():
            with patch.object(os, "environ", ENV.copy()):
                return create_dashboard(store=LibraryStore(root),center=center).test_client()

        client = restart()
        real_open, real_io = os.open, io.open

        def allowed(path):
            return path == root or (path.parent == root.parent and path.name.startswith(".library-"))

        def private_open(path, flags, *args, **kwargs):
            path = Path(path)
            self.assertTrue(path == root.parent or allowed(path) or allowed(path.parent))
            return real_open(path, flags, *args, **kwargs)

        def fd_only(fd, *args, **kwargs):
            self.assertTrue(isinstance(fd, int) or ("opener" in kwargs and allowed(Path(fd))))
            return real_io(fd, *args, **kwargs)

        failures, writes, expected_errors, rejected = [], [], [], []

        def verify_browser():
            self.assertFalse(expected_errors)
            # Some Chromium versions log HTTP errors in addition to the response.
            log = "Failed to load resource: the server responded with a status of 400 (Bad Request)"
            for _ in rejected:
                if log in failures:
                    failures.remove(log)
            self.assertFalse(failures, failures)

        def intercept(route):
            req = route.request
            if req.url != ORIGIN + "/" and not req.url.startswith(
                    (ORIGIN + "/offline/assets/", ORIGIN + "/offline/api/")):
                failures.append("Unexpected request: " + req.url)
                route.abort()
                return
            path = req.url[len(ORIGIN):]
            # Supply only mock Basic auth. The browser must supply Origin, JSON and CSRF.
            headers = {"Authorization": AUTH}
            for key in ("origin", "content-type", "x-csrf-token"):
                if key in req.headers:
                    headers[key] = req.headers[key]
            if req.method == "POST":
                writes.append((path, req.post_data_json))
            with isolated(), patch("os.open", private_open), patch("io.open", fd_only):
                response = client.open(path, base_url=ORIGIN, method=req.method,
                                       headers=headers, data=req.post_data)
            if response.status_code != 200:
                if expected_errors and (path, response.status_code) == expected_errors[0]:
                    rejected.append(expected_errors.pop(0))
                else:
                    failures.append((path, response.status_code))
            route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=shutil.which("chromium"), headless=True,
                args=["--disable-background-networking", "--no-proxy-server",
                      "--host-resolver-rules=MAP * ~NOTFOUND"])
            context = browser.new_context(offline=True, service_workers="block", reduced_motion="reduce")
            context.route("**/*", intercept)
            def new_tab():
                page = context.new_page()
                page.on("pageerror", lambda e: failures.append(str(e)))
                page.on("console", lambda m: failures.append(m.text) if m.type == "error" else None)
                page.on("dialog", lambda d: d.accept(d.default_value) if d.type == "prompt" else d.accept())
                page.goto(ORIGIN + "/")
                expect(page.locator("#sim-map i")).to_have_count(387)
                return page

            try:
                page = new_tab()
                if scenario:
                    scenario(page, new_tab, expected_errors)
                    verify_browser()
                    return
                expect(page.locator("#sim-map button")).to_have_count(18)
                page.locator("#sim-map button").last.click()
                expect(page.locator("#sim-target")).to_have_value("18")
                page.click("#sim-apply")
                last = page.locator("#sim-map i").last
                expect(last).to_have_css("color", "rgb(0, 229, 188)")
                expect(page.locator("#animation-effect option")).to_have_count(17)
                page.select_option("#animation-category", "builtin")
                expect(page.locator("#animation-effect option")).to_have_count(180)
                page.click("#animation-preview-button")
                expect(page.locator("#sim-restore")).to_be_enabled()
                page.locator("button.preset").first.click()
                expect(last).to_have_css("color", "rgb(255, 255, 255)")
                page.click("#sim-restore")
                expect(last).to_have_css("color", "rgb(0, 229, 188)")
                expect(page.locator("#sim-restore")).to_be_disabled()
                page.click("#toggle-zones")
                page.click("#initialize-zones")
                expect(page.locator(".zone-card")).to_have_count(18)
                page.locator("#schedule-list button").first.click()
                page.check("#edit-enabled")
                page.click('button:has-text("Review Changes")')
                page.click("#schedule-confirm-button")
                expect(page.locator("#schedule-editor")).to_be_hidden()
                page.evaluate("""() => {
                    const step = document.querySelector('[data-min="1"]');
                    for (let i=0; i<5; i++) step.click();
                    if (!document.querySelector('#sim-pending').textContent.includes('5 pending'))
                        throw new Error('Missing write progress');
                }""")
                expect(page.locator("#sim-status")).to_contain_text("12:05")
                expect(page.locator("#sim-pending")).to_be_empty()
                # A rejected endpoint must never be sent to the browser transport.
                self.assertTrue(page.evaluate("""async () => {
                    for (const path of ["/api/action", "../api/action", "https://other.invalid/"]) {
                        try { await dashboardRequest(path); return false; }
                        catch (error) {
                            if (error.message !== "Invalid dashboard endpoint") return false;
                        }
                    }
                    return true;
                }"""))
                other = new_tab()
                page.click("#sim-run")
                expect(other.locator("#sim-run")).to_have_text("Pause clock")
                other.click("#sim-run")
                expect(page.locator("#sim-run")).to_have_text("Run 1 min/sec")
                clocks = [data for path, data in writes if path.endswith("/clock")]
                self.assertEqual(clocks, [{"advance": 1}]*5 + [{"running": True}, {"running": False}])
                page.click("#lib-new")
                page.fill("#lib-name", "Garden")
                page.fill("#lib-base .lib-colors input", "#102030, Blue")
                page.locator("#library summary").first.click()
                page.locator("#lib-overrides input[type=checkbox]").first.check()
                page.locator("#lib-overrides .lib-colors input").first.fill("Red")
                page.click("#lib-preview")
                expect(page.locator("#sim-map i").first).to_have_css("color", "rgb(255, 0, 0)")
                expect(page.locator("#sim-restore")).to_be_enabled()
                page.click("#sim-restore")
                page.click("#lib-save")
                expect(page.locator("#lib-list")).to_have_value("Garden")
                page.fill("#lib-description", "Browser edit")
                page.click("#lib-save")
                expect(page.locator("#lib-message")).to_contain_text("Saved locally")
                page.click("#lib-play")
                expect(page.locator("#sim-map i").first).to_have_css("color", "rgb(255, 0, 0)")
                page.click("#lib-copy")
                expect(page.locator("#lib-list")).to_have_value("Garden copy")
                page.click("#lib-delete")
                expect(page.locator("#lib-message")).to_contain_text("Deleted")
                page.locator("#library summary").last.click()
                for key, value in zip(("zones", "presets"), house()):
                    page.set_input_files("#lib-" + key, {"name": key + ".json",
                        "mimeType": "application/json", "buffer": json.dumps(value).encode()})
                page.click("#lib-import-house")
                expect(page.locator("#sim-target")).to_contain_text("Porch")
                page.locator("#library summary").last.click()
                with page.expect_download() as download:
                    page.click("#lib-export")
                self.assertEqual(download.value.suggested_filename, "trimlight-library.json")
                exported = json.loads(download.value.path().read_text())
                self.assertEqual(exported["presets"]["Garden"]["Description"], "Browser edit")
                self.assertEqual(exported["presets"]["Everyday"], house()[1]["Everyday"])
                # Exercise the shared animation editor, including physical spacing.
                page.select_option("#animation-category", "custom")
                page.select_option("#animation-color-preset", "Everyday")
                page.select_option("#animation-effect", "0")
                page.click("#animation-preview-button")
                expect(page.locator("#sim-restore")).to_be_enabled()
                self.assertEqual(page.evaluate("""async () =>
                    (await (await dashboardRequest('frame')).json()).bulbs"""),
                    ([255]*3 + [0xffff00]*3 + [0]*3)*43)
                page.click("#sim-restore")
                expect(page.locator("#sim-restore")).to_be_disabled()
                page.set_viewport_size({"width": 375, "height": 800})
                self.assertTrue(page.locator("#sim").evaluate("s => s.scrollWidth <= s.clientWidth"))
                self.assertTrue(page.locator("#library").evaluate("s => s.scrollWidth <= s.clientWidth"))
                expect(page.locator("#sim-error")).to_be_empty()
                other.close()
                page.close()
                client = restart()
                page = new_tab()
                page.select_option("#lib-list", "Garden")
                expect(page.locator("#lib-description")).to_have_value("Browser edit")
                page.locator("#library summary").last.click()
                large = large_export()
                page.set_input_files("#lib-file", {"name":"large.json", "mimeType":"application/json",
                                                   "buffer":large})
                with page.expect_navigation():
                    page.click("#lib-import")
                page.locator("#library summary").last.click()
                with page.expect_download() as saved:
                    page.click("#lib-export")
                self.assertEqual(json.loads(saved.value.path().read_bytes()), json.loads(large))
                page.set_input_files("#lib-file", {"name":"again.json", "mimeType":"application/json",
                                                   "buffer":saved.value.path().read_bytes()})
                with page.expect_navigation():
                    page.click("#lib-import")
                page.close()
                refs = json.loads((root / "manifest.json").read_text())
                (root / (refs["current"] + ".json")).unlink()
                client = restart()
                page = new_tab()
                expect(page.locator("#lib-message")).to_contain_text("recovery required")
                expect(page.locator("#lib-save")).to_be_disabled()
                with page.expect_navigation():
                    page.click("#lib-recover")
                expect(page.locator("#lib-save")).to_be_enabled()
                expect(page.locator("#lib-list")).to_contain_text("Everyday")
                self.assertEqual(LibraryStore(root).read()["document"], json.loads(large))
                expected_errors.append(("/offline/api/library/import", 400))
                page.locator("#library summary").last.click()
                duplicate = large.replace(b'"version":1', b'"version":1,"version":1')
                page.set_input_files("#lib-file", {"name":"duplicate.json", "mimeType":"application/json",
                                                   "buffer":duplicate})
                page.click("#lib-import")
                expect(page.locator("#lib-message")).to_have_text("Duplicate JSON field.")
                expect(page.locator("#sim-error")).to_have_text("Duplicate JSON field.")
                self.assertFalse(expected_errors)
                self.assertEqual(LibraryStore(root).read()["document"], json.loads(large))
                verify_browser()
            finally:
                browser.close()
