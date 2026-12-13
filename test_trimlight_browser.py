"""Optional headless browser suite. No server, network or production imports."""
import importlib.util
import os
import shutil
import unittest
from unittest.mock import patch

from test_trimlight_offline import AUTH, ENV, ORIGIN, create_dashboard, isolated


class BrowserTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("playwright"), "Requires Playwright and Chromium")
    def test_simulator_dashboard(self):
        from playwright.sync_api import sync_playwright, expect

        with patch.object(os, "environ", ENV.copy()):
            client = create_dashboard().test_client()
        failures, writes = [], []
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
            with isolated():
                response = client.open(path, base_url=ORIGIN, method=req.method,
                                       headers=headers, data=req.post_data)
            if response.status_code != 200:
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
                page.on("dialog", lambda d: d.accept())
                page.goto(ORIGIN + "/")
                expect(page.locator("#sim-map i")).to_have_count(387)
                return page

            try:
                page = new_tab()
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
                page.set_viewport_size({"width": 375, "height": 800})
                self.assertTrue(page.locator("#sim").evaluate("s => s.scrollWidth <= s.clientWidth"))
                expect(page.locator("#sim-error")).to_be_empty()
                self.assertFalse(failures, failures)
            finally:
                browser.close()
