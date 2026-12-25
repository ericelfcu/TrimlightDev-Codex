"""Synthetic migration and family acceptance. No listener, controller or external traffic."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import shutil
import tempfile
import unittest

import trimlight_library as lib
from trimlight_simulator import expand
from v2.engine import Engine
from v2.platform import Simulator, SIM, migrate
from v2.web import account, create

ORIGIN = "http://127.0.0.1:8765"
PASSWORD = "example-household-only"


def fixture():
    """A portable 18-run synthetic fixture with a deliberately inaccurate description."""
    doc = lib.samples()
    doc["zones"][0]["Name"] = "Right Garage / North Front"
    doc["zones"][1]["Name"] = "Left Garage"
    doc["presets"]["CandyCane"] = dict(Colors=["Red", "White"], BulbsPerColor=2,
                                        Brightness=185, Description="Three red and three white")
    doc["presets"]["Halloween"] = dict(Colors=["Orange", "Purple"], BulbsPerColor=1,
                                        Brightness=255)
    for i in range(8):
        name = f"Porch {i+1}"
        doc["presets"][name] = dict(Colors=["Blue", "White"], BulbsPerColor=i+1)
        doc["ids"][name] = i+20
    record = lib.snapshot(doc)
    rule = dict(enabled=True, start="17:00", end="23:00", days=list(range(7)),
                identity=record["identities"]["CandyCane"])
    plan = dict(owner="native", zone="America/Chicago", rules=[rule])
    payload = dict(version=1, current=record, previous=record, plans={SIM: plan})
    return dict(payload=payload, checksum=lib.revision(payload))


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root = base / "private"
        self.time = datetime(2026, 1, 14, 22, 55, tzinfo=timezone.utc)  # 4:55 PM Central
        self.restart()
        file = base / "synthetic.json"
        file.write_bytes(lib.encode(fixture()))
        file.chmod(0o600)
        migrate(self.engine, file, SIM)
        with self.engine.session() as state:
            state["users"] = {name: account(PASSWORD, name == "admin")
                              for name in ("admin", "family", "guest")}
            self.engine.save(state)

    def restart(self):
        self.engine = Engine(self.root, Simulator(), lambda: self.time)
        self.client = create(self.engine, "practice").test_client()

    def post(self, op, **body):
        return self.client.post("/api", base_url=ORIGIN,
                                headers={"Origin": ORIGIN, "X-CSRF": getattr(self, "csrf", "")},
                                json=dict(op=op, revision=getattr(self, "revision", 0), **body))

    def step(self, op, **body):
        result = self.post(op, **body)
        self.assertEqual(result.status_code, 200, (op, result.status_code, result.data[:120]))
        state, self.csrf = result.get_json()
        self.revision = state["revision"]
        return state

    def login(self, name):
        return self.step("login", name=name, password=PASSWORD)

    def test_member_isolation_after_restart(self):
        self.login("admin")
        self.step("review")
        family = self.login("family")
        self.assertEqual(len(family["record"]["identities"]), 14)
        self.assertEqual(len(family["record"]["document"]["zones"]), 18)
        self.assertFalse(family["authority"])
        self.assertEqual(family["next"]["identity"], family["record"]["identities"]["CandyCane"])
        frame = self.post("preview", name="CandyCane").get_json()["frame"]
        self.assertEqual(frame, ([0xb90000]*2 + [0xb9b9b9]*2)*96 + [0xb90000]*2 + [0xb9b9b9])
        draft = dict(whole=True, speed=60, brightness=217, mode=0, areas=[
            dict(groups=[], steps=[dict(color="#0000ff", count=1), dict(color="#ffffff", count=1)])])
        own = self.step("create", name="Family Personal Test", draft=draft)
        private = own["record"]["identities"]["Family Personal Test"]
        both = self.step("create", name="Family Shared", draft=draft, shared=True)
        shared = both["record"]["identities"]["Family Shared"]
        self.step("favorite", identity=shared)
        self.step("favorite", identity=private)
        playing = self.step("activate", confirm=True, identity=private)
        self.assertEqual(playing["activeIdentity"], private)
        self.restart()
        own = self.login("family")
        self.assertEqual(len(own["record"]["identities"]), 16)
        self.assertCountEqual(own["favorites"], [shared, private])
        for user in ("guest", "admin"):
            other = self.login(user)
            self.assertNotIn("Family Personal Test", str(other))
            self.assertNotIn(private, str(other))
            self.assertIsNone(other["activeIdentity"])
            self.assertEqual(other["playback"], {"mode":1,"personal":True})
            self.assertEqual(self.post("activate",confirm=True,zone=0,color="#123456",level=120).status_code,403)
            self.assertIn("Family Shared", other["record"]["identities"])
            self.assertEqual(other["favorites"], [])
            for op, body in (
                ("favorite", dict(identity=private)),
                ("share", dict(name="Family Personal Test", shared=True)),
                ("preview", dict(name="Family Personal Test")),
                ("activate", dict(confirm=True, identity=private)),
                ("create", dict(source="Family Personal Test", name="Not mine")),
                ("edit", dict(source="Family Personal Test", name="Not mine", draft=draft)),
                ("delete", dict(source="Family Personal Test", name="Family Personal Test",
                                confirm="Family Personal Test")),
            ):
                self.assertIn(self.post(op, **body).status_code, (400, 403, 404, 409), (user, op))
        self.assertIn(self.post("plan", plan=dict(owner="dashboard",zone="UTC",rules=[
            dict(start="12:00",end="13:00",days=[1],enabled=True,identity=private)])).status_code,
                      (400, 403, 404, 409, 422))
        self.assertEqual(self.login("family")["favorites"], [shared, private])

    def test_manual_runs_and_halloween_after_restart(self):
        self.login("admin")
        self.step("review")
        user = self.login("family")
        self.step("activate", identity="off", confirm=True)
        self.step("activate", zone=0, color="#00ff00", level=255, confirm=True)
        both = self.step("activate", zone=1, color="#ff0000", level=255, confirm=True)
        colors = [0x00ff00]*20 + [0xff0000]*29 + [0]*338
        self.assertEqual(expand(both["playback"]["effect"]), colors)
        lowered = self.step("activate", adjust=True, brightness=130, confirm=True)
        self.restart()
        other = self.login("admin")
        self.assertEqual(other["playback"], lowered["playback"])
        self.assertEqual(other["playback"]["effect"]["brightness"], 130)
        self.assertEqual(expand(other["playback"]["effect"]), colors)
        self.assertTrue(other["manual"])
        self.assertFalse(other["authority"])
        self.assertEqual(other["next"], user["next"])
        halloween = user["record"]["identities"]["Halloween"]
        for level in (128, 255):
            self.step("activate", identity=halloween, confirm=True)
            changed = self.step("activate", zone=0, color="#00ff00", level=level, confirm=True)
            effect = changed["playback"]["effect"]
            self.assertIsNone(changed["activeIdentity"])
            self.assertEqual(len(effect["pixels"]), 368)
            self.assertEqual(expand(effect), [level << 8]*20 +
                             [lib.RGB["Orange"],lib.RGB["Purple"]]*183 + [lib.RGB["Orange"]])
        self.restart()
        self.assertEqual(self.login("family")["playback"], changed["playback"])

    def test_sharing_dependency_and_revoke(self):
        family = self.login("family")
        shared = self.step("create", name="Household Blue", source="CandyCane", shared=True)
        identity = shared["record"]["identities"]["Household Blue"]
        self.login("guest")
        self.step("favorite", identity=identity)
        self.login("admin")
        plan = dict(owner="dashboard",zone="UTC",rules=[
            dict(start="12:00",end="13:00",days=[1],enabled=False,identity=identity)])
        self.step("plan", plan=plan)
        self.login("family")
        self.assertEqual(self.post("share", name="Household Blue", shared=False).status_code, 409)
        self.assertEqual(self.post("delete", name="Household Blue", source="Household Blue",
                                   confirm="Household Blue").status_code, 409)
        self.login("admin")
        self.step("plan", plan=family["plan"])
        self.login("family")
        self.step("share", name="Household Blue", shared=False)
        self.restart()
        self.assertNotIn(identity, str(self.login("guest")))
        self.assertTrue(self.login("family")["private"][identity])

    def test_accent_override_archive(self):
        from test_v2_optimizer import accent
        from v2 import archives
        from v2.designer import preview_data
        self.login("family")
        name="Accent Override Test"
        draft=accent()
        saved=self.step("create",name=name,draft=draft,shared=False)
        key=saved["record"]["identities"][name]
        self.assertIn("196",saved["simulationOnly"][key])
        self.restart()
        self.assertEqual(self.login("family")["designs"][key],draft)
        self.step("create",source=name,name="Personal copy")
        self.step("share",name=name,shared=True)
        self.restart()
        guest=self.login("guest")
        self.assertEqual(guest["cards"][key]["lit"],98)
        self.assertNotIn("Personal copy",guest["record"]["identities"])
        self.login("family")
        edited=self.step("edit",source="Personal copy",name="Personal copy",
                         draft=dict(draft,overrides=[]),shared=False)
        copy=edited["record"]["identities"]["Personal copy"]
        self.assertNotIn(copy,edited["simulationOnly"])
        with self.engine.session() as state:
            path=archives.snapshot(self.engine,state,"household")
            saved=archives.read_archive(self.engine.root/"backups"/path,True)
        recovered=Engine(self.root.parent/"isolated",Simulator())
        with recovered.session() as state:
            archives.restore(recovered,state,saved)
        with recovered.session() as state:
            self.assertEqual(state["designs"][key],draft)
            self.assertEqual(preview_data(state,name)["segments"],196)
            self.assertEqual(preview_data(state,"Personal copy")["segments"],2)
            self.assertFalse(state["authority"])

    def test_real_transports_are_never_automatic(self):
        from unittest.mock import Mock
        from trimlight_edge import EdgeAPI
        from v2.platform import GuardedAPI, Physical
        for transport in (EdgeAPI, GuardedAPI):
            keys, connection = Mock(), Mock()
            controller = Physical(transport(keys=keys, connection=connection), writable=True)
            self.assertFalse(controller.automation_allowed)
            keys.assert_not_called()
            connection.assert_not_called()

    def test_browser(self):
        """Drive the real rendered app through the ownership and override cycle."""
        from playwright.sync_api import sync_playwright, expect

        browser_name = os.environ.get("V2_BROWSER", "chromium")
        self.assertIn(browser_name, ("chromium", "firefox", "webkit"))
        errors = []

        def handle(route):
            req = route.request
            if not req.url.startswith(ORIGIN + "/"):
                errors.append("Unexpected network request")
                route.abort()
                return
            response = self.client.open(
                req.url[len(ORIGIN):], base_url=ORIGIN, method=req.method,
                headers={k:v for k,v in req.headers.items() if k in ("content-type", "origin", "x-csrf")},
                data=req.post_data)
            if response.status_code >= 400 and response.status_code != 401:
                errors.append((req.url, response.status_code, response.data[:120]))
            route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)
            response.close()

        with sync_playwright() as pw:
            opts = {}
            if browser_name == "chromium":
                opts = dict(executable_path=shutil.which("chromium"),
                            args=["--disable-background-networking", "--no-proxy-server",
                                  "--host-resolver-rules=MAP * ~NOTFOUND"])
            browser = getattr(pw, browser_name).launch(**opts)
            page = browser.new_page(offline=browser_name!="firefox", service_workers="block",
                                    viewport=dict(width=390, height=844), reduced_motion="reduce")
            page.set_default_timeout(8000)
            page.context.route("**/*",handle)
            page.on("pageerror",lambda err: errors.append(str(err)))
            page.on("dialog",lambda d:d.accept())
            page.goto(ORIGIN)

            def button(label):
                return page.get_by_role("button", name=label, exact=True)

            def click(label):
                button(label).click()

            def verify(t, mode, color=None):
                self.time = t
                self.engine.tick()
                self.engine.tick()
                with self.engine.session() as s:
                    self.assertTrue(s["authority"], s["held"])
                    self.assertIsNone(s["pending"])
                    self.assertEqual(s["simulated"]["switchState"],mode)
                    if color is not None:
                        self.assertEqual(s["simulated"]["currentEffect"]["pixels"][0]["color"], color)
                page.reload()
                expect(button("Home")).to_be_visible()

            page.get_by_label("Account").fill("admin")
            page.get_by_label("Password").fill(PASSWORD)
            click("Sign in")
            expect(button("Home")).to_be_visible()
            if button("Review controller").is_visible():
                with page.expect_response("**/api"):
                    click("Review controller")
            click("Schedules")
            click("Resume automation")
            click("Pause automation")
            click("Resume automation")
            expect(button("Pause automation")).to_be_visible()
            start = self.time + timedelta(minutes=5)
            verify(start,1,0xff0000)
            expect(page.locator("main")).to_contain_text("CandyCane")
            self.time = start + timedelta(hours=2)
            page.get_by_label("Choose preset").select_option(label="Halloween")
            click("Apply Preset")
            expect(page.locator("main")).to_contain_text("Active · Halloween")
            self.assertEqual(page.get_by_label("Choose preset").locator("option:checked").inner_text(),"Halloween")
            verify(start + timedelta(hours=3),1,lib.RGB["Orange"])
            expect(page.locator("main")).to_contain_text("Active · Halloween")
            verify(start + timedelta(hours=6),0)
            expect(page.locator("main")).to_contain_text(re.compile("lights off",re.I))
            verify(start + timedelta(days=1),1,0xff0000)
            expect(page.locator("main")).to_contain_text("Active · CandyCane")
            click("Presets")
            click("Favorite Halloween")
            expect(button("Remove favorite Halloween")).to_be_visible()
            click("Home")
            click("Halloween")
            expect(page.locator("main")).to_contain_text("Active · Halloween")
            page.get_by_text("Individual areas", exact=True).click()
            area=page.locator("details.area")
            area.get_by_role("button",name="Use #00ff00",exact=True).click()
            click("Apply area color")
            expect(page.locator("main")).to_contain_text("368 runs")
            expect(area.get_by_label("Area color",exact=True)).to_have_value("#00ff00")
            area.locator("select").select_option("1")
            area.get_by_role("button",name="Use #ff0000",exact=True).click()
            click("Apply area color")
            expect(page.locator("main")).to_contain_text("340 runs")
            expect(area.locator("select")).to_have_value("1")
            expect(area.get_by_label("Area color",exact=True)).to_have_value("#ff0000")
            with self.engine.session() as s:
                self.assertEqual(expand(s["playback"]["effect"])[:49],[0x00ff00]*20+[0xff0000]*29)
            click("Halloween")
            expect(page.locator("main")).to_contain_text("Active · Halloween")
            for width, height in ((390,844),(1366,900)):
                page.set_viewport_size(dict(width=width,height=height))
                for name in ("Home","Presets","Create","Schedules","Settings"):
                    click(name)
                    expect(page.get_by_role("heading", name=name,exact=True).first).to_be_visible()
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"),(name,width))
                    self.assertTrue(page.evaluate("""[...document.querySelectorAll('button')].every(b =>
                        b.textContent.trim() || b.getAttribute('aria-label') || b.title)"""),name)
                    if os.environ.get("V2_SHOTS"):
                        if name=="Create":
                            expect(page.locator("main")).to_contain_text("387 bulbs ·")
                        dest=Path(os.environ["V2_SHOTS"])
                        dest.mkdir(parents=True,exist_ok=True)
                        page.evaluate("window.scrollTo(0,0)")
                        page.screenshot(path=dest/f"{browser_name}-{width}-{name}.png",
                                        full_page=width>500,animations="disabled")
            self.assertEqual(errors,[])
            browser.close()
