"""Practice-only tests for saved pattern integrity, rendering and safety."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock

from werkzeug.exceptions import Forbidden, Conflict
import trimlight_library as lib
from trimlight_edge import EdgeError, compile_live
from trimlight_simulator import expand
from v2.designer import compile_design, design, practice_target, preview_data


class StudioTests(TestCase):
    def setUp(self):
        self.doc = lib.samples()
        self.s = dict(record=lib.snapshot(self.doc), owners={}, plan=dict(rules=[]),
                      users={key:dict(admin=key=="admin",favorites=[]) for key in ("owner","admin","other")})
        self.engine = Mock()
        self.draft = dict(whole=False,mode=0,speed=50,brightness=255,independent=True,areas=[
            dict(name="Left",groups=[0],mode=1,speed=64,steps=[
                dict(color="#ff0000",count=2),dict(color="#ffffff",count=2)]),
            dict(name="Right",groups=[1],mode=2,speed=128,steps=[
                dict(color="#0000ff",count=1),dict(color="#00ff00",count=2)])])

    def create(self):
        design(self.engine,self.s,dict(op="create",name="Duet",draft=self.draft,category="Holiday"),"owner")
        return self.s["record"]["identities"]["Duet"]

    def test_simulation_tracks_and_controller_denial(self):
        identity = self.create()
        saved = self.s["record"]
        lib.validate_snapshot(saved)
        raw = saved["document"]["presets"]["Duet"]
        self.assertEqual(raw["Category"],"Holiday")
        self.assertTrue(self.s["private"][identity])
        with self.assertRaises(EdgeError):
            compile_live(raw,lib.zones(self.doc["zones"]))
        self.assertIn("Independent",self.s["simulationOnly"][identity])
        target = practice_target(self.s,identity)["effect"]
        expected = [0xff0000,0xff0000,0xffffff,0xffffff]*5 + ([255,65280,65280]*10)[:29]+[0]*338
        self.assertEqual(expand(target),expected)
        self.assertEqual(target["tracks"],[dict(start=1,end=20,mode=1,speed=64),
                                           dict(start=21,end=49,mode=2,speed=128)])
        self.assertEqual(preview_data(self.s,"Duet")["frame"],expected)
        self.assertEqual(self.engine.controller.mock_calls,[])

    def test_over_budget_preserved_on_duplicate(self):
        self.draft["independent"]=False
        self.draft["areas"][1]["groups"]=list(range(1,18))
        identity=self.create()
        self.assertIn("30",self.s["simulationOnly"][identity])
        design(self.engine,self.s,dict(op="create",source="Duet",name="Other",shared=True),"owner")
        copied=self.s["record"]["identities"]["Other"]
        self.assertNotEqual(identity,copied)
        self.assertEqual(practice_target(self.s,copied),practice_target(self.s,identity))
        self.assertFalse(self.s["private"][copied])
        self.assertTrue(self.s["private"][identity])

    def test_legacy_animation_preserves_original(self):
        raw=dict(Colors=["Red","White"],BulbsPerColor=2,Description="Three each", ZoneEffects={
            "01":dict(Colors=["Green","Blue"],Mode=3,Speed=84,Brightness=128)})
        self.doc["presets"]["CandyCane"]=deepcopy(raw)
        preview=preview_data(self.s,"CandyCane")
        self.assertEqual(preview["frame"][:24],[0x008000,0x000080]*10+[0xff0000]*2+[0xffffff]*2)
        self.assertEqual(preview["tracks"],[dict(start=1,end=20,mode=3,speed=84)])
        self.assertFalse(preview["compatible"])
        design(self.engine,self.s,dict(op="edit",source="CandyCane",name="CandyCane",category="Holidays"),"admin")
        self.assertEqual(self.s["record"]["document"]["presets"]["CandyCane"],dict(raw,Category="Holidays"))

    def test_owner_only_access(self):
        identity=self.create()
        for user in ("admin","other"):
            for op in ("preview","create","edit","share","delete"):
                with self.assertRaises(Forbidden):
                    design(self.engine,self.s,dict(op=op,name="Duet",source="Duet",shared=True),user)
        design(self.engine,self.s,dict(op="share",name="Duet",shared=True),"owner")
        self.s["plan"]["rules"].append(dict(identity=identity))
        with self.assertRaises(Conflict):
            design(self.engine,self.s,dict(op="share",name="Duet",shared=False),"owner")

    def test_input_limits(self):
        for changes in (dict(mode=17),dict(speed=256),dict(groups=[0,0]),dict(name="<script>"),
                        dict(steps=[dict(color="White",count=61)])):
            draft=deepcopy(self.draft)
            draft["areas"][0].update(changes)
            with self.assertRaises(lib.LibraryError):
                compile_design(self.doc,draft)
        for change in (dict(groups=["large"*14000]),dict(arbitrary=True)):
            draft=deepcopy(self.draft)
            draft.update(whole=True,independent=False,areas=[dict(self.draft["areas"][0],**change)])
            with self.assertRaises(lib.LibraryError):
                compile_design(self.doc,draft)


class StudioBrowserTests(TestCase):
    def test_custom_groups(self):
        import os
        import shutil
        from playwright.sync_api import sync_playwright, expect
        from test_v2_acceptance import AcceptanceTests, ORIGIN, PASSWORD

        fixture = AcceptanceTests("test_browser")
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        errors = []

        def route_to_fixture(route):
            req=route.request
            if not req.url.startswith(ORIGIN+"/"):
                errors.append("Unexpected network")
                route.abort()
                return
            res=fixture.client.open(req.url[len(ORIGIN):],base_url=ORIGIN,method=req.method,
                headers={k:v for k,v in req.headers.items() if k in ("origin","content-type","x-csrf")},
                data=req.post_data)
            route.fulfill(status=res.status_code,headers=dict(res.headers),body=res.data)
            res.close()

        with sync_playwright() as p:
            name=os.environ.get("V2_BROWSER","chromium")
            options={}
            if name=="chromium":
                options=dict(executable_path=shutil.which("chromium"),args=[
                    "--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            browser=getattr(p,name).launch(**options)
            page=browser.new_page(offline=name!="firefox",service_workers="block",
                                  viewport={"width":390,"height":844},reduced_motion="reduce")
            page.set_default_timeout(5000)
            page.context.route("**/*",route_to_fixture)
            page.on("pageerror",lambda err:errors.append(str(err)))
            page.goto(ORIGIN)

            def button(label):
                return page.get_by_role("button",name=label,exact=True)

            page.get_by_label("Account").fill("family")
            page.get_by_label("Password").fill(PASSWORD)
            button("Sign in").click()
            button("Create").click()
            expect(button("Select All")).to_be_hidden()
            page.get_by_label("Preset name").fill("My duet")
            page.get_by_label("Coverage").select_option("areas")
            page.get_by_label("Group name").fill("Garages")
            page.get_by_label("Right Garage / North Front").check()
            button("Add group").click()
            expect(page.get_by_label("Right Garage / North Front").nth(1)).to_be_disabled()
            page.get_by_label("Left Garage").nth(1).check()
            page.get_by_label("Animate groups independently").check()
            page.get_by_label("Group motion").nth(0).select_option("1")
            page.get_by_label("Group motion").nth(1).select_option("2")
            expect(page.get_by_role("status").filter(has_text="49 lit")).to_be_visible()
            button("Play").click()
            button("Pause").click()
            button("Save preset").click()
            expect(page.get_by_role("heading",name="My duet",exact=True)).to_be_visible()
            self.assertEqual(errors,[])
            with fixture.engine.session() as state:
                identity=state["record"]["identities"]["My duet"]
                self.assertTrue(state["private"][identity])
                self.assertTrue(state["simulationOnly"][identity])
                self.assertEqual(state["designs"][identity]["areas"][0]["name"],"Garages")
            button("Create").click()
            page.get_by_label("Preset name").fill("Porch accent")
            page.once("dialog",lambda dialog:dialog.accept())
            button("Accent lighting").click()
            expect(page.get_by_role("status").filter(has_text="97 lit")).to_be_visible()
            page.get_by_text("Advanced · individual bulbs").click()
            button("Position 1 · house bulb 1").click()
            button("Darken bulbs").click()
            expect(page.get_by_role("status").filter(has_text="96 lit")).to_be_visible()
            button("Restore pattern").click()
            expect(page.get_by_role("status").filter(has_text="97 lit")).to_be_visible()
            page.get_by_label("Number from").select_option("1")
            button("Position 1 · house bulb 21").click()
            page.get_by_label("Through bulb").fill("3")
            page.get_by_label("Bulb edit color").fill("#ff0000")
            button("Paint bulbs").click()
            expect(page.get_by_role("status").filter(has_text="99 lit")).to_be_visible()
            expect(page.get_by_text("Preview only · can still save",exact=False)).to_be_visible()
            button("Darken bulbs").click()
            expect(page.get_by_role("status").filter(has_text="96 lit")).to_be_visible()
            button("Restore pattern").click()
            expect(page.get_by_role("status").filter(has_text="97 lit")).to_be_visible()
            expect(page.get_by_text("Fits Edge · 2 / 30 segments")).to_be_visible()
            button("Save preset").click()
            expect(page.get_by_role("heading",name="Porch accent",exact=True)).to_be_visible()
            with fixture.engine.session() as state:
                from v2.archives import snapshot,read_archive
                path=snapshot(fixture.engine,state,"accent")
                copy=read_archive(fixture.engine.root/"backups"/path,True)
                self.assertEqual(copy["record"]["document"]["presets"]["Porch accent"]["Colors"][1],"#000000")
            self.assertEqual(errors,[])
            browser.close()
