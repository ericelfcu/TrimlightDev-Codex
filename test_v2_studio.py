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

    def test_exact_105_segment_case_and_explicit_variations(self):
        from v2.designer import draft_preview
        draft=dict(whole=True,mode=0,speed=127,brightness=255,overrides=[[310,387,"#0000ff"]],
                   areas=[dict(steps=[dict(count=3,color="#ff0000"),dict(count=3,color="#ffffff")])])
        original=deepcopy(draft)
        result=draft_preview(self.doc,draft)
        self.assertEqual(result["segments"],105)
        self.assertFalse(result["compatible"])
        self.assertEqual(draft,original)
        self.assertEqual(len(result["alternatives"]),2)
        for option in result["alternatives"]:
            _,actual=compile_design(self.doc,option["draft"])
            self.assertTrue(actual["compatible"])
            self.assertEqual(actual["frame"],option["frame"])
            self.assertEqual(actual["frame"][309:],[255]*78)
            self.assertNotEqual(actual["frame"],result["frame"])

    def test_group_offsets_shared_motion(self):
        draft=deepcopy(self.draft)
        draft.update(independent=False,mode=6,continuous=False)
        draft["areas"][0].update(offset=1)
        draft["areas"][1].update(steps=[dict(color="#0000ff",count=1)])
        raw,report=compile_design(self.doc,draft)
        self.assertTrue(report["compatible"])
        self.assertEqual(report["frame"][:4],[0xffffff,0xff0000,0xff0000,0xffffff])
        self.assertEqual(report["frame"][20:49],[255]*29)
        self.assertEqual(compile_live(raw,lib.zones(self.doc["zones"]))["mode"],6)
        for offset in (-1,387,False):
            draft["areas"][0]["offset"]=offset
            with self.assertRaises(lib.LibraryError):
                compile_design(self.doc,draft)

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

    def test_imported_definition_and_schedule_protection(self):
        name="CandyCane"
        identity=self.s["record"]["identities"][name]
        self.s["users"]["owner"]["favorites"]=[identity]
        self.s["plan"]["rules"]=[dict(identity=identity)]
        raw=deepcopy(self.doc["presets"][name])
        raw["Zones"]["01"]="#112233"
        del raw["Zones"]["1"]
        body=dict(op="edit",name="Deck Lighting",source=name,definition=raw)
        with self.assertRaises(Conflict):
            design(self.engine,self.s,body,"admin")
        self.s["authority"]=True
        body.update(confirmSchedule=True)
        with self.assertRaises(Conflict):
            design(self.engine,self.s,body,"admin")
        self.s["authority"]=False
        with self.assertRaises(EdgeError):
            design(self.engine,self.s,dict(body,definition=dict(raw,Mode=1,Targets=[[1,2]])),"admin")
        self.assertIn(name,self.s["record"]["identities"])
        design(self.engine,self.s,body,"admin")
        self.assertEqual(self.s["record"]["identities"]["Deck Lighting"],identity)
        self.assertEqual(self.s["plan"]["rules"][0]["identity"],identity)
        self.assertEqual(self.s["users"]["owner"]["favorites"],[identity])
        self.assertFalse(self.s["private"][identity])
        self.assertEqual(preview_data(self.s,"Deck Lighting")["baseFrame"][0],0x112233)
        self.assertEqual(self.s["record"]["document"]["presets"]["Deck Lighting"],raw)

    def test_layered_ranges_and_variation(self):
        raw=dict(Colors=["Red","White"],Segments=[[3,False],[1,True]],Brightness=175,Speed=142,
                 Targets=[[1,80]],ZoneEffects={"01":dict(Colors=["Green"],Speed=57)},
                 Sections=[dict(ranges=[[2,2]],effect=dict(Colors=["Blue"]))],Tags=["winter"])
        self.doc.update(version=2,groups=lib.initial_groups(self.doc["zones"]),motions={})
        self.doc["presets"]["CandyCane"]=deepcopy(raw)
        edited=dict(raw,Colors=["Yellow","White"])
        design(self.engine,self.s,dict(op="create",source="CandyCane",name="Variation",definition=edited),"admin")
        self.assertEqual(self.s["record"]["document"]["presets"]["CandyCane"],raw)
        self.assertEqual(self.s["record"]["document"]["presets"]["Variation"],edited)
        self.assertEqual(preview_data(self.s,"Variation")["frame"][:3],[0x00ff00,255,0x00ff00])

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
        self.studio(False)

    def test_architecture(self):
        self.studio(True)

    def studio(self, architectural):
        import os
        import shutil
        from playwright.sync_api import sync_playwright, expect
        from test_v2_acceptance import AcceptanceTests, ORIGIN, PASSWORD

        fixture = AcceptanceTests("test_browser")
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        with fixture.engine.session() as state:
            state["shortcuts"]=[dict(name="All peaks",groups=[0,1]),dict(name="Left peak",groups=[1])]
            if architectural:
                from test_v2_settings import JPEG
                state["photos"]=[dict(name="Roof",image=JPEG,points=[[[0,5000],[10000,5000]]]+[[] for _ in range(17)])]
            fixture.engine.save(state)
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
            # Exercise the actual photo draw path with a synthetic backdrop.
            colors = page.evaluate("""() => {
              const fills=[];
              const ctx={drawImage(){},beginPath(){},arc(){},stroke(){},fill(){fills.push(this.fillStyle)}};
              const image={width:800,height:400,points:[[[0,0],[100,200]],[[500,0],[800,200]]]};
              draw({getContext:()=>ctx},[1,2,3,4],[{ranges:[[3,4]]},{ranges:[[1,2]]}],0,image);
              return fills;
            }""")
            self.assertEqual(colors, ["#000003","#000004","#000001","#000002"])

            def button(label):
                return page.get_by_role("button",name=label,exact=True)

            if architectural:
                page.get_by_label("Account").fill("admin")
                page.get_by_label("Password").fill(PASSWORD)
                button("Sign in").click()
                button("Settings").click()
                page.get_by_text("Architectural lighting",exact=True).click()
                page.get_by_text("Roof anchors · 0 saved").click()
                page.get_by_label("Anchor photograph").select_option("0")
                canvas=page.get_by_label("Select an anchor on the roof")
                canvas.click()
                self.assertGreater(int(page.get_by_label("Anchor bulb").input_value()),1)
                page.get_by_label("Between this bulb and next").check()
                page.get_by_label("Peak priority").select_option("high")
                page.get_by_label("Anchor bulb").fill("10")
                expect(page.get_by_text("Between 10 and 11",exact=False).first).to_be_visible()
                button("Add anchor").click()
                expect(page.get_by_text("Unsaved anchor changes",exact=False)).to_be_visible()
                page.once("dialog",lambda dialog:dialog.accept())
                button("Save household anchors").click()
                expect(page.get_by_text("Roof anchors · 1 saved")).to_be_visible()
                button("Christmas Classic").click()
                page.get_by_label("Pattern layout").select_option("optimized")
                button("Find compatible patterns").click()
                button("Select option 1").click()
                expect(button("Save new shared preset")).to_be_disabled()
                button("Preview complete pattern").click()
                expect(button("Save new shared preset")).to_be_enabled()
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                button("Save new shared preset").click()
                card=page.locator("section").filter(has=page.get_by_role("heading",name="Christmas Classic",exact=True))
                card.get_by_role("button",name="Edit",exact=True).click()
                expect(page.get_by_label("Pattern layout")).to_have_value("optimized")
                button("Preview complete pattern").click()
                expect(button("Save changes")).to_be_enabled()
                page.get_by_label("Master brightness %").fill("75")
                expect(button("Save changes")).to_be_disabled()
                button("Find compatible patterns").click()
                button("Select option 2").click()
                button("Preview complete pattern").click()
                button("Save changes").click()
                expect(card).to_be_visible()
                page.reload()
                button("Presets").click()
                card.get_by_role("button",name="Edit",exact=True).click()
                expect(page.get_by_label("Master brightness %")).to_have_value("75")
                button("Architectural Glow").click()
                page.get_by_label("Pattern layout").select_option("continuous")
                button("Preview complete pattern").click()
                save=button("Save new shared preset")
                expect(save).to_be_enabled()
                button("Add bulb override").click()
                expect(save).to_be_disabled()
                page.get_by_label("Bulb %",exact=True).fill("50")
                button("Preview complete pattern").click()
                page.get_by_text("Inspect calculated colors").click()
                expect(page.get_by_text("#73440e · with master #73440e")).to_be_visible()
                save.click()
                expect(page.get_by_text("Architectural Glow",exact=True).first).to_be_visible()
                self.assertEqual(errors,[])
                browser.close()
                return

            page.get_by_label("Account").fill("family")
            page.get_by_label("Password").fill(PASSWORD)
            button("Sign in").click()
            button("Create").click()
            expect(button("Select All")).to_be_hidden()
            page.get_by_label("Preset name").fill("My duet")
            page.get_by_label("Coverage").select_option("areas")
            page.get_by_label("Group name").fill("Garages")
            button("All peaks").click()
            page.get_by_label("Group offset in bulbs").fill("1")
            page.get_by_label("Pattern alignment").select_option("restart")
            button("Duplicate group").click()
            expect(page.get_by_label("Pattern alignment").last).to_have_value("restart")
            page.get_by_label("Pattern alignment").last.select_option("alternate")
            expect(page.get_by_label("Pattern alignment").first).to_have_value("restart")
            expect(page.get_by_label("Group offset in bulbs").last).to_have_value("1")
            button("Left peak").last.click()
            button("Move to this group").click()
            expect(page.get_by_role("checkbox",name="Left Garage").last).to_be_checked()
            page.get_by_label("Group name").last.fill("Bedroom")
            button("Move up").nth(2).click()
            expect(page.get_by_label("Group name").first).to_have_value("Bedroom")
            button("Move down").first.click()
            expect(page.get_by_role("checkbox",name="Right Garage / North Front").nth(1)).to_be_disabled()
            page.get_by_role("checkbox",name="Left Garage").nth(1).check()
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
            page.get_by_label("Search").fill("My duet")
            button("Edit").click()
            expect(page.get_by_label("Group name").first).to_have_value("Garages")
            expect(page.get_by_label("Group motion").nth(1)).to_have_value("2")
            page.get_by_label("Color",exact=True).first.fill("#32aaef")
            button("Save Changes").click()
            expect(page.get_by_role("heading",name="My duet",exact=True)).to_be_visible()
            with fixture.engine.session() as state:
                first=state["designs"][identity]["areas"][0]
                self.assertEqual(first["groups"],[0])
                self.assertEqual(first["steps"][0]["color"],"#32aaef")
            button("Sign out").click()
            page.get_by_label("Account").fill("admin")
            page.get_by_label("Password").fill(PASSWORD)
            button("Sign in").click()
            button("Presets").click()
            page.get_by_label("Search").fill("CandyCane")
            button("Edit").click()
            expect(page.get_by_text("Used by 1 schedule",exact=False)).to_be_visible()
            colors=page.get_by_label("Color",exact=True)
            expect(colors.first).to_have_value("#ff0000")
            expect(page.get_by_label("Bulbs per color").first).to_have_value("2")
            colors.first.fill("#123456")
            button("Move down").first.click()
            expect(colors.first).to_have_value("#ffffff")
            button("Add color").click()
            button("Remove color").last.click()
            page.get_by_label("Bulbs per color").first.fill("4")
            page.get_by_label("Preset name").fill("Deck Lighting")
            button("Save as New Preset").click()
            expect(page.get_by_role("heading",name="Deck Lighting",exact=True)).to_be_visible()
            page.get_by_label("Search").fill("Deck Lighting")
            button("Edit").click()
            expect(colors.nth(1)).to_have_value("#123456")
            colors.first.fill("#00aa00")
            button("Save Changes").click()
            expect(page.get_by_role("heading",name="Deck Lighting",exact=True)).to_be_visible()
            with fixture.engine.session() as state:
                presets=state["record"]["document"]["presets"]
                self.assertEqual(presets["Deck Lighting"]["Colors"],["#00aa00","#123456"])
                self.assertEqual(presets["Deck Lighting"]["Segments"],[[4,False],[2,False]])
                self.assertEqual(presets["CandyCane"]["Colors"],["Red","White"])
                self.assertEqual(presets["Deck Lighting"]["Brightness"],185)
            page.get_by_label("Search").fill("Nebraska")
            button("Edit").click()
            page.get_by_text("Right Garage / North Front · 1–20",exact=False).first.click()
            page.get_by_label("Zone color").first.fill("#aaccee")
            page.get_by_text("Advanced · individual bulbs",exact=True).click()
            page.get_by_label("Bulb edit color").fill("#123456")
            button("Paint bulbs").click()
            button("Save Changes").click()
            expect(page.get_by_role("heading",name="Nebraska",exact=True)).to_be_visible()
            page.get_by_label("Search").fill("Nebraska")
            button("Edit").click()
            expect(page.get_by_label("Zone color").first).to_have_value("#aaccee")
            expect(page.get_by_label("Color",exact=True).first).to_have_value("#123456")
            with fixture.engine.session() as state:
                self.assertEqual(preview_data(state,"Nebraska")["frame"][:2],[0x123456,0xaaccee])
            self.assertEqual(errors,[])
            browser.close()
