"""No traffic beyond Playwright's in-process fixture."""
import shutil
import unittest
import test_v2_remote as fixture


class RemoteBrowserTests(unittest.TestCase):
    def test_mobile_admin_and_family(self):
        from playwright.sync_api import sync_playwright, expect
        f=fixture.RemoteTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        client=f.client()
        errors=[]
        def handle(route):
            req=route.request
            if not req.url.startswith(fixture.URL+"/"):
                errors.append("unexpected request")
                route.abort()
                return
            h={k:v for k,v in req.headers.items() if k in ("content-type","origin","x-csrf")}
            h.update({"X-V2-Proxy":fixture.KEY,"X-V2-Peer":"100.64.0.2"})
            r=client.open(req.url[len(fixture.URL):],base_url=fixture.URL,method=req.method,
                          headers=h,data=req.post_data)
            route.fulfill(status=r.status_code,headers=dict(r.headers),body=r.data)
            r.close()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("chromium"),
                args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            page=browser.new_page(viewport=dict(width=360,height=780),offline=True,service_workers="block")
            page.route("**/*",handle)
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.set_default_timeout(6000)
            page.goto(fixture.URL)
            for user in ("admin","family"):
                page.get_by_label("Account").fill(user)
                page.get_by_label("Password").fill(fixture.fixtures.PASSWORD)
                page.get_by_role("button",name="Sign in").click()
                page.get_by_role("button",name="Settings",exact=True).click()
                section=page.get_by_text("Remote Access",exact=True)
                if user=="admin":
                    section.click()
                    expect(page.get_by_label("Private address")).to_have_value(fixture.URL)
                    expect(page.get_by_text("Remote access enabled")).to_be_visible()
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                else:
                    expect(section).to_have_count(0)
                page.get_by_role("button",name="Sign out").click()
                expect(page.get_by_label("Account")).to_be_visible()
            self.assertEqual(errors,[])
            self.assertEqual(f.commands,[])
            browser.close()
