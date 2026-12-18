"""Control Center acceptance tests. All storage and controller data are synthetic."""
import base64
from copy import deepcopy
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import test_trimlight_companion as fixtures
import trimlight_automation as plans
import trimlight_library as lib
from trimlight_companion import create_companion
from trimlight_edge import clean_effect, compile_live, EdgeError, static_frame
from trimlight_offline import OfflineAdapter
from trimlight_simulator import expand


def project():
    runs = [dict(Zone=1, Name="A", Start=1, End=4, Count=4),
            dict(Zone=2, Name="B", Start=5, End=12, Count=8)]
    return dict(version=2, zones=runs, presets=dict(Glow=dict(Colors=["Red"], Targets=[[1,2],[7,9]])),
                ids=dict(Glow=3), groups=lib.initial_groups(runs), motions={})


class CenterTests(unittest.TestCase):
    def test_copy_ella_schedule_disabled(self):
        from playwright.sync_api import expect
        before=self.store.read()
        name="Ella's Choice"
        doc=lib.change(before["document"],"duplicate",dict(source="Everyday",name=name))
        self.store.commit(before,lib.snapshot(doc,before,"duplicate"))
        with patch.object(os,"environ",fixtures.ENV.copy()):
            self.app=create_companion(store=self.store,plans=self.plans,api=self.api,center=True)
        sim=self.app.extensions["companion"].adapter()
        original=sim.schedules()["schedules"][0]
        item=dict(id=0,enable=True,effectId=doc["ids"][name],repetition=1,
                  startTime=dict(hours=17,minutes=0),endTime=dict(hours=23,minutes=0))
        from trimlight_offline import send
        send(sim.edge,"daily/save",**item)
        saved=sim.schedules()
        self.assertNotEqual(saved["schedules"][0],original)
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            page.click("#edge-discover")
            page.click("#edge-connect")
            expect(page.locator("#edge-actual")).to_contain_text("Last read")
            go("plans")
            with page.expect_download() as download:
                page.locator("#schedule-list a").first.click()
            page.set_input_files("#edge-draft",download.value.path())
            expect(page.locator("#edge-rules select")).to_have_value(sim.record["identities"][name])
            expect(page.locator("#edge-rules input").first).not_to_be_checked()
            page.click("#edge-save")
            expect(page.locator("#edge-result")).to_contain_text("Local plan saved")
            rule=self.plans.read(fixtures.KEY)["rules"][0]
            self.assertEqual((rule["start"],rule["end"],rule["enabled"],rule["days"]),
                             ("17:00","23:00",False,list(range(7))))
            self.assertEqual(sim.schedules(),saved)
            self.assertFalse(self.api.writes)
        self.browser(scenario)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = lib.LibraryStore(self.root/".simulator-data")
        self.plans = plans.Plans(self.root/".companion-plans")
        self.api = fixtures.Fake()
        self.api.data.update(switchState=2, daily=[dict(enable=True)])
        for name in ("http.client.HTTPSConnection.request", "trimlight_safety.read_credentials",
                     "trimlight_safety.load_live_cli"):
            guard = patch(name, side_effect=AssertionError(name))
            guard.start()
            self.addCleanup(guard.stop)
        with patch.object(os, "environ", fixtures.ENV.copy()):
            self.app = create_companion(store=self.store, plans=self.plans, api=self.api,
                                        pause=lambda _: None, center=True)
        self.app.testing = True

    def test_variable_wiring_noncontiguous_targets(self):
        doc = project()
        adapter = OfflineAdapter(lib.snapshot(doc))
        adapter.activate(3)
        frame = [0xff0000]*2 + [0]*4 + [0xff0000]*3 + [0]*3
        self.assertEqual(adapter.pixels(0), frame)
        self.assertEqual(expand(compile_live(doc["presets"]["Glow"], adapter.zones)), frame)
        animated = dict(doc["presets"]["Glow"], Mode=1)
        adapter.start_preview(lib.compile_preset(animated, adapter.zones))
        self.assertEqual(adapter.pixels(10), frame)
        with self.assertRaises(EdgeError):
            compile_live(animated, adapter.zones)

    def test_builtin_variation(self):
        source = self.store.read()["document"]
        preset = dict(Type="Builtin", Mode=4, Speed=89, Brightness=81, PixelLen=8, Reverse=True)
        doc = lib.change(source, "create", dict(name="Motion",preset=preset))
        self.assertEqual(doc["version"],2)
        expected = dict(category=0,mode=4,speed=89,brightness=81,pixelLen=8,reverse=True)
        self.assertEqual(compile_live(preset,lib.zones(doc["zones"])),expected)
        with self.assertRaises(lib.LibraryError):
            lib.change(source,"create",dict(name="Bad",preset=dict(preset,Targets=[[1,2]])))

    def test_map_validation_and_migration(self):
        for spans in ([[0,1]], [[1,13]], [[1,3]], [[1,5]], [[1,3],[3,4]], [[True,4]]):
            doc = project()
            doc["groups"][0]["ranges"] = spans
            with self.assertRaises(lib.LibraryError):
                lib.validate(doc)
        original = self.store.read()
        groups = lib.initial_groups(lib.zones(original["document"]["zones"]))
        groups[0].update(name="Entrance", points=[[0,0],[10000,10000]])
        upgraded = lib.change(original["document"],"project",dict(groups=groups,motions={}))
        saved = lib.snapshot(upgraded,original,"project")
        self.store.commit(original, saved)
        self.assertEqual(self.store.read(backup=True), original)
        self.assertEqual(lib.LibraryStore(self.store.directory).read(), saved)
        self.assertEqual(saved["identities"], original["identities"])
        self.assertEqual(upgraded["presets"],original["document"]["presets"])
        merged = lib.change(upgraded,"merge",dict(document=original["document"]))
        self.assertEqual(merged, upgraded)
        other = deepcopy(upgraded)
        other["presets"]["Everyday"]["Mode"] = 1
        with self.assertRaises(lib.LibraryError):
            lib.change(upgraded,"merge",dict(document=other))

    def test_weekly_reference_and_next_event(self):
        original = self.store.read()
        plan = self.plans.read(fixtures.KEY)
        revision = lib.revision(plan)
        plan["rules"].append(dict(identity=original["identities"]["Everyday"], enabled=True,
                                  days=[6], start="02:30", end="04:00"))
        self.plans.save(fixtures.KEY, plan, revision)
        upcoming = plans.next_change(plan, datetime(2026,3,8,7,50,tzinfo=timezone.utc))
        self.assertEqual(upcoming["time"], "2026-03-08T03:00-05:00")
        after = lib.change(original["document"], "delete", dict(name="Everyday",confirm="Everyday"))
        with self.assertRaisesRegex(lib.LibraryError, "weekly schedule"):
            self.store.commit(original,lib.snapshot(after,original,"delete"))
        self.assertEqual(original,self.store.read())

    def test_segment_validation(self):
        for segments in ([], [[-1,False]], [[0,False]], [[2,True]], [[2,0]], [[61,False]],
                         [[True,False]], [[2,False],[3,False]]):
            with self.subTest(segments=segments),self.assertRaises(lib.LibraryError):
                lib.compile_preset(dict(Colors=["White"],Segments=segments),project()["zones"])

    def test_native_library_browser(self):
        from playwright.sync_api import expect
        before = self.store.read()
        doc = lib.change(before["document"],"duplicate",dict(source="Everyday",name="Christmas Eric 1"))
        local = lib.snapshot(doc,before,"duplicate")
        self.store.commit(before,local)
        with patch.object(os,"environ",fixtures.ENV.copy()):
            self.app = create_companion(store=self.store, plans=self.plans, api=self.api,
                                        pause=lambda _:None, center=True)
        first = self.api.data["effects"][0]
        first.update(name="Christmas Eric 1",brightness=87,speed=104)
        first["pixels"].append(dict(index=1,color=255,count=5,disable=True))
        effects = [first]+[dict(id=i,name="Christmas "+str(i)) for i in range(10,33)]
        effects[1]["name"]="Christmas Eric 1"
        self.api.data["effects"]=deepcopy(effects)

        def scenario(page,go):
            page.click("#edge-discover")
            page.click("#edge-connect")
            expect(page.locator("#edge-actual")).to_contain_text("Native timer")
            go("designs")
            cards=page.locator("#cc-cards article")
            expect(cards).to_have_count(31)
            page.select_option("#cc-source","Controller")
            expect(cards).to_have_count(24)
            page.select_option("#cc-source","Local")
            expect(cards).to_have_count(7)
            page.select_option("#cc-source","All sources")
            page.fill("#cc-search","Christmas Eric 1")
            expect(cards).to_have_count(3)
            exact=page.locator('[data-native-id="7"]')
            missing=page.locator('[data-native-id="10"]')
            expect(missing.locator("button")).to_have_count(0)
            expect(missing).to_contain_text("Incomplete")
            page.once("dialog",lambda d:d.dismiss())
            exact.get_by_text("Activate",exact=True).click()
            self.assertFalse(self.api.writes)
            go("designs")
            page.on("dialog",lambda d:d.accept(d.default_value) if d.type=="prompt" else d.accept())
            exact.get_by_text("Activate",exact=True).click()
            expect(page.locator("#edge-restore")).to_be_enabled()
            self.assertEqual(self.api.writes,[("mode",1),("view",7)])
            page.click("#edge-restore")
            expect(page.locator("#edge-actual")).to_contain_text("Native timer")
            self.assertEqual(self.api.data["effects"],effects)
            self.assertEqual(self.api.data["daily"],[dict(enable=True)])
            writes = list(self.api.writes)
            go("designs")
            exact.get_by_text("Save as Local Preset").click()
            expect(page.locator("#lib-name")).to_have_value("Christmas Eric 1 copy")
            saved=self.store.read()["document"]
            for name,preset in doc["presets"].items():
                self.assertEqual(saved["presets"][name],preset)
            self.assertEqual(saved["zones"],doc["zones"])
            copy=saved["presets"]["Christmas Eric 1 copy"]
            self.assertEqual(compile_live(copy,doc["zones"]),clean_effect(first))
            page.select_option("#lib-base select","3")
            page.click("#lib-preview")
            expect(page.locator("#lib-message")).to_contain_text("Previewing draft",timeout=1700)
            expect(page.locator("#sim-restore")).to_be_enabled()
            page.click("#lib-save")
            expect(page.locator("#lib-message")).to_contain_text("Saved locally")
            self.assertEqual(self.store.read()["document"]["presets"]["Christmas Eric 1 copy"]["Mode"],3)
            go("home")
            page.click("#edge-refresh")
            expect(page.locator("#edge-result")).to_contain_text("Current controller state reviewed")
            go("designs")
            page.locator("#cc-cards article").filter(has_text="Christmas Eric 1 copy").get_by_text("Schedule").click()
            page.locator("#edge-rules input[type=checkbox]").first.check()
            page.click("#edge-save")
            expect(page.locator("#edge-result")).to_contain_text("Local plan saved")
            self.assertEqual(self.plans.read(fixtures.KEY)["rules"][0]["identity"],
                             self.store.read()["identities"]["Christmas Eric 1 copy"])
            go("home")
            self.api.data["effects"]=[dict(id=2,name="Christmas Twinkle")]
            page.click("#edge-refresh")
            go("designs")
            page.fill("#cc-search","")
            expect(cards).to_have_count(9)
            expect(page.locator('[data-native-id="2"]')).to_contain_text("Christmas Twinkle")
            go("home")
            page.click("#edge-stop")
            go("designs")
            expect(cards).to_have_count(8)
            self.assertEqual(self.api.writes,writes)
        self.browser(scenario)

    def test_independent_logical_motion(self):
        doc=project()
        raw=dict(Colors=["White"],Sections=[
            dict(ranges=[[1,2],[8,9]],effect=dict(Colors=["Red","Green"],Mode=1,Speed=127)),
            dict(ranges=[[4,7]],effect=dict(Colors=["Blue"],Mode=6,Speed=127))])
        doc["presets"]["Glow"]=raw
        sim=OfflineAdapter(lib.snapshot(doc))
        sim.activate(3)
        start=sim.pixels(0,catalog=True)
        self.assertEqual(start[:4],[0xff0000,0x00ff00,0xffffff,255])
        self.assertEqual(start[:2],start[7:9])
        self.assertNotEqual(sim.pixels(1,catalog=True)[0],start[0])
        self.assertEqual(sim.pixels(24,catalog=True)[3],0)
        with self.assertRaises(EdgeError):
            compile_live(raw,doc["zones"])
        raw["Sections"][1]["ranges"]=[[2,3]]
        with self.assertRaises(lib.LibraryError):
            lib.validate(doc)

    def test_legacy_detached_paths(self):
        from playwright.sync_api import expect
        original=self.store.read()
        groups=lib.initial_groups(original["document"]["zones"])
        groups[0]["points"]=[[0,0],[9000,5000]]
        doc=lib.change(original["document"],"project",dict(groups=groups,motions={}))
        self.store.commit(original,lib.snapshot(doc,original,"project"))
        with patch.object(os,"environ",fixtures.ENV.copy()):
            self.app=create_companion(store=self.store,plans=self.plans,api=self.api,pause=lambda _:None,center=True)
        def scenario(page,go):
            go("zones")
            expect(page.locator("#cc-views option")).to_have_count(1)
            expect(page.locator("#cc-coverage")).to_contain_text("Paths retained")
            page.on("dialog",lambda d:d.accept(d.default_value) if d.type=="prompt" else d.accept())
            page.locator("#cc-groups button").first.click()
            page.click("#cc-save-map")
            expect(page.locator("#cc-notice")).to_contain_text("Zone map saved")
            self.assertEqual(self.store.read()["document"]["originalMap"],groups)
            page.reload()
            expect(page.locator("#cc-views option")).to_have_count(1)
            expect(page.locator("#cc-canvas")).to_be_hidden()
            png=page.evaluate("document.createElement('canvas').toDataURL().split(',')[1]")
            page.set_input_files("#cc-replace-photo",dict(name="house.png",mimeType="image/png",buffer=base64.b64decode(png)))
            expect(page.locator("#cc-coverage")).to_contain_text("20 / 387")
            page.click("#cc-save-photos")
            expect(page.locator("#cc-photo-status")).to_contain_text("Views saved")
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_photo_edit_recovery_keyboard(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            dialogs=[]
            def confirm(d):
                dialogs.append(d.type)
                d.accept()
            page.on("dialog",confirm)
            go("zones")
            expect(page.locator("#cc-image")).to_be_enabled()
            def photo(which,color):
                png=page.evaluate("""color=>{
                  const c=document.createElement('canvas'),ctx=c.getContext('2d');
                  ctx.fillStyle=color;ctx.fillRect(0,0,300,150);
                  return c.toDataURL().split(',')[1];
                }""",color)
                page.set_input_files("#cc-"+which,dict(name="test.png",mimeType="image/png",buffer=base64.b64decode(png)))
                expect(page.locator("#cc-views")).to_be_enabled()
            photo("image","red")
            expect(page.locator("#cc-view-name")).to_have_value("Front")
            page.fill("#cc-view-name","West")
            page.press("#cc-view-name","Tab")
            expect(page.locator("#cc-rename-photo")).to_be_focused()
            page.keyboard.press("Enter")
            expect(page.locator("#cc-views option")).to_have_text("West")
            expect(page.locator("#cc-photo-dirty")).to_contain_text("Save views")
            self.assertFalse(dialogs)
            page.locator("#cc-keyboard summary").press("Enter")
            page.fill("#cc-y","40")
            for x in ("5","95"):
                page.fill("#cc-x",x)
                page.press("#cc-add-point","Enter")
            expect(page.locator("#cc-coverage")).to_contain_text("20 / 387")
            page.press("#cc-zoom","End")
            self.assertTrue(page.locator(".photo-scroll").evaluate("el=>el.scrollWidth>el.clientWidth"))
            page.click("#cc-save-photos")
            expect(page.locator("#cc-photo-status")).to_contain_text("Views saved")
            page.reload()
            expect(page.locator("#cc-view-name")).to_have_value("West")
            photo("replace-photo","blue")
            expect(page.locator("#cc-coverage")).to_contain_text("20 / 387")
            page.fill("#cc-view-name","South")
            page.click("#cc-rename-photo")
            page.click("#cc-save-photos")
            expect(page.locator("#cc-photo-status")).to_contain_text("Views saved")
            page.get_by_text("Private backup and photo removal").click()
            page.click("#cc-delete-photo")
            expect(page.locator("#cc-attach")).to_be_visible()
            expect(page.locator("#cc-canvas")).to_be_hidden()
            page.click("#cc-reset-photos")
            expect(page.locator("#cc-canvas")).to_be_visible()
            expect(page.locator("#cc-view-name")).to_have_value("South")
            page.click("#cc-previous-photos")
            expect(page.locator("#cc-view-name")).to_have_value("West")
            expect(page.locator("#cc-photo-dirty")).to_be_visible()
            self.assertNotIn("prompt",dialogs)
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_photo_storage_failure(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            go("zones")
            expect(page.locator("#cc-image")).to_be_enabled()
            png=page.evaluate("document.createElement('canvas').toDataURL().split(',')[1]")
            page.set_input_files("#cc-image",dict(name="mock.png",mimeType="image/png",buffer=base64.b64decode(png)))
            expect(page.locator("#cc-save-photos")).to_be_enabled()
            page.evaluate("""()=>{
              window.realPut=IDBObjectStore.prototype.put;
              IDBObjectStore.prototype.put=function(){this.transaction.abort()};
            }""")
            page.click("#cc-save-photos")
            expect(page.locator("#cc-photo-status")).to_contain_text("Storage changed or full")
            expect(page.locator("#cc-photo-dirty")).to_be_visible()
            page.evaluate("()=>{IDBObjectStore.prototype.put=window.realPut}")
            page.click("#cc-save-photos")
            expect(page.locator("#cc-photo-status")).to_contain_text("Views saved")
            page.fill("#cc-view-name","Back")
            page.click("#cc-rename-photo")
            page.click("#cc-save-photos")
            expect(page.locator("#cc-photo-status")).to_contain_text("Views saved")
            page.evaluate("""()=>new Promise(resolve=>{
              const req=indexedDB.open('trimlight-house');
              req.onsuccess=()=>{
                const tx=req.result.transaction('album','readwrite'),s=tx.objectStore('album'),r=s.get(1);
                r.onsuccess=()=>s.put({...r.result,checksum:'damaged'},1);
                tx.oncomplete=()=>{req.result.close();resolve()};
              };
            })""")
            page.click("#cc-reset-photos")
            expect(page.locator("#cc-photo-status")).to_contain_text("damaged")
            page.reload()
            expect(page.locator("#cc-photo-status")).to_contain_text("Could not read")
            page.get_by_text("Private backup and photo removal").click()
            page.click("#cc-previous-photos")
            expect(page.locator("#cc-view-name")).to_have_value("Front")
            expect(page.locator("#cc-save-photos")).to_be_disabled()
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_photo_manager(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept(d.default_value) if d.type=="prompt" else d.accept())
            go("zones")
            expect(page.locator("#cc-groups > div")).to_have_count(18)
            png=page.evaluate("document.createElement('canvas').toDataURL().split(',')[1]")
            for i,name in enumerate(("Front","Garage")):
                page.fill("#cc-new-name",name)
                page.set_input_files("#cc-image",dict(name="image.png",mimeType="image/png",buffer=base64.b64decode(png)))
                expect(page.locator("#cc-views")).to_have_value(str(i))
                page.click("#cc-canvas",position=dict(x=20,y=25))
                page.click("#cc-canvas",position=dict(x=220,y=25))
                if i==0:
                    page.click("#cc-canvas",position=dict(x=220,y=110))
                    page.select_option("#cc-path","1")
                    page.click("#cc-canvas",position=dict(x=30,y=135))
                    page.click("#cc-canvas",position=dict(x=240,y=135))
                    page.select_option("#cc-path","0")
                expect(page.locator("#cc-coverage")).to_contain_text(("49" if not i else "20")+" / 387")
                page.click("#cc-save-photos")
                expect(page.locator("#cc-photo-status")).to_contain_text("Views saved")
            self.restart_host()
            page.reload()
            expect(page.locator("#cc-views option")).to_have_count(2)
            expect(page.locator("#cc-coverage")).to_contain_text("20 / 387")
            stale=page.context.new_page()
            stale.on("dialog",lambda d:d.accept())
            stale.goto(fixtures.ORIGIN+"/#zones")
            expect(stale.locator("#cc-views option")).to_have_count(2)
            page.select_option("#cc-views","0")
            expect(page.locator("#cc-coverage")).to_contain_text("49 / 387")
            # Observe the actual canvas rather than a second copy of its interpolation.
            arcs=page.evaluate("""()=>{
                const ctx=document.querySelector('#cc-canvas').getContext('2d');
                const before=ctx.arc,points=[];
                ctx.arc=function(x,y,...args){points.push([x,y]);before.call(this,x,y,...args);};
                document.querySelector('#cc-numbers').click();
                ctx.arc=before;
                return points;
            }""")
            self.assertEqual(len(arcs),49)
            import math
            first,last=arcs[0],arcs[19]
            step=(last[0]-first[0]+last[1]-first[1])/19
            for a,b in zip(arcs[:19],arcs[1:20]):
                self.assertAlmostEqual(abs(b[0]-a[0])+abs(b[1]-a[1]),step,delta=.1)
            self.assertAlmostEqual(math.dist(arcs[20],arcs[21])*28,math.dist(arcs[20],arcs[-1]),delta=.1)
            page.click("#cc-clear-path")
            expect(page.locator("#cc-coverage")).to_contain_text("29 / 387")
            page.click("#cc-undo-path")
            expect(page.locator("#cc-coverage")).to_contain_text("49 / 387")
            page.get_by_text("Private backup and photo removal").click()
            with page.expect_download() as download:
                page.click("#cc-export-photos")
            archive=download.value.path().read_bytes()
            import json
            front,garage=json.loads(archive)["payload"]["views"]
            self.assertEqual(front["paths"][0]["bulbs"],list(range(1,21)))
            self.assertEqual(len(front["paths"][0]["points"]),3)
            self.assertEqual(len(garage["paths"][0]["points"]),2)
            for data,message in ((archive.replace(b"Front",b"Other"),"checksum failed"),(archive,"Unsaved")):
                page.set_input_files("#cc-import-photos",dict(name="views.json",mimeType="application/json",buffer=data))
                expect(page.locator("#cc-photo-status")).to_contain_text(message)
            page.click("#cc-save-photos")
            expect(page.locator("#cc-photo-status")).to_contain_text("Views saved")
            stale.fill("#cc-view-name","Stale")
            stale.click("#cc-rename-photo")
            stale.click("#cc-save-photos")
            expect(stale.locator("#cc-photo-status")).to_contain_text("Storage changed")
            stale.close()
            page.locator("#cc-groups button").first.click()
            page.click("#cc-save-map")
            expect(page.locator("#cc-notice")).to_contain_text("Zone map saved")
            go("preview")
            expect(page.locator("#cc-coverage")).to_contain_text("49 / 387")
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_weekly_projection_and_overlaps(self):
        from trimlight_week import forecast
        ids=self.store.read()["identities"]
        overnight=dict(enabled=True,identity=ids["Nebraska"],start="22:00",end="02:00",days=[0])
        second=dict(overnight,identity=ids["Christmas"],start="02:00",end="04:00",days=[1])
        plan=dict(owner="native",zone="America/Chicago",rules=[overnight,second])
        events=forecast(plan,"2026-01-05",set(ids.values()))
        self.assertEqual([e["identity"] for e in events[:4]],[None,ids["Nebraska"],ids["Christmas"],None])
        self.assertEqual(events[2]["time"],"2026-01-06T02:00-06:00")
        with self.assertRaises(lib.LibraryError):
            forecast(plan,"2026-01-05",set())
        second["start"]="01:59"
        with self.assertRaisesRegex(lib.LibraryError,"overlap"):
            forecast(plan,"2026-01-05",set(ids.values()))
        self.assertFalse(self.api.log)

    def test_offline_forecast_browser(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            go("designs")
            page.fill("#cc-search","Nebraska")
            page.locator("#cc-cards button",has_text="Test schedule").click()
            page.fill("#cc-date","2026-01-05")
            times=page.locator("#cc-windows input[type=time]")
            times.first.fill("22:00")
            times.last.fill("02:00")
            page.click("#cc-forecast")
            expect(page.locator("#cc-agenda")).to_contain_text("2026-01-05 10:00 PM CST (UTC-06:00) · Nebraska")
            page.locator("#cc-agenda button").first.click()
            expect(page.locator("#sim-restore")).to_be_enabled()
            self.assertFalse(self.api.log)
            self.assertFalse(self.plans.path.exists())
        self.browser(scenario)

    def test_delayed_variation_does_not_queue_stale_preview(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept("Porch draft"))
            go("designs")
            page.click("#cc-new")
            # Delay returning the committed revision beyond the Studio debounce.
            page.evaluate("""()=>{
              const fetch=window.fetch;
              window.previews=0;
              window.fetch=async (url,options)=>{
                if(String(url).endsWith('/library/preview'))window.previews++;
                const response=await fetch(url,options);
                if(String(url).endsWith('/library/create'))await new Promise(r=>setTimeout(r,700));
                return response;
              };
            }""")
            page.evaluate("""()=>{
              const input=document.querySelector('#lib-description');
              input.value='New lighting';
              input.dispatchEvent(new Event('input',{bubbles:true}));
              Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='Save variation').click();
            }""")
            expect(page.locator("#lib-message")).to_contain_text("Saved locally")
            self.assertEqual(page.evaluate("window.previews"),0)
            self.assertEqual(self.store.read()["document"]["presets"]["Porch draft"]["Description"],"New lighting")
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_logical_studio_variation(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            go("designs")
            page.on("dialog",lambda d:d.accept("Upper and Lower") if d.type=="prompt" else d.accept())
            page.locator("#cc-cards article").filter(has_text="Nebraska").get_by_text("Edit",exact=True).click()
            page.locator("#lib-overrides").evaluate("el=>el.closest('details').open=true")
            for index,mode in enumerate(("1","6")):
                page.select_option("#lib-section",str(index))
                page.click("#lib-add-section")
                page.locator("#lib-sections select").last.select_option(mode)
            page.click("#lib-preview")
            expect(page.locator("#sim-restore")).to_be_enabled()
            page.get_by_text("Save variation",exact=True).click()
            expect(page.locator("#lib-message")).to_contain_text("Saved locally")
            saved=self.store.read()["document"]["presets"]
            self.assertEqual(saved["Nebraska"],lib.samples()["presets"]["Nebraska"])
            self.assertEqual([s["effect"]["Mode"] for s in saved["Upper and Lower"]["Sections"]],[1,6])
            go("designs")
            page.fill("#cc-search","Upper and Lower")
            expect(page.locator("#cc-cards")).to_contain_text("Preview only")
            expect(page.locator("#cc-cards button.physical")).to_have_count(0)
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_collection_counts_sort_reconnect(self):
        from playwright.sync_api import expect
        before=self.store.read()
        doc=before["document"]
        for name in ("Design 2","Design 10","Winter","Winter 2"):
            doc=lib.change(doc,"duplicate",dict(source="Everyday",name=name))
        self.store.commit(before,lib.snapshot(doc,before,"duplicate"))
        with patch.object(os,"environ",fixtures.ENV.copy()):
            self.app=create_companion(store=self.store,plans=self.plans,api=self.api,
                                      pause=lambda _:None,center=True)
        self.api.data["effects"]=[dict(fixtures.pattern([n+1]),id=n,name="Design "+str(n)) for n in range(23)]
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            cards=page.locator("#cc-cards article")
            for _ in range(2):
                page.click("#edge-discover")
                page.click("#edge-connect")
                expect(page.locator("#edge-actual")).to_contain_text("Native timer")
                go("designs")
                expect(page.locator("#cc-sources")).to_contain_text("33 shown · 10 local · 23 controller reported · 23 valid IDs · 0 reference only")
                expect(cards).to_have_count(33)
                page.fill("#cc-search","Design ")
                expect(cards).to_have_count(25)
                page.select_option("#cc-sort","asc")
                expect(cards.first).to_have_attribute("data-native-id","0")
                page.select_option("#cc-sort","desc")
                expect(cards.first).to_have_attribute("data-native-id","22")
                page.fill("#cc-search","")
                go("home")
                page.click("#edge-stop")
                expect(cards).to_have_count(10)
            self.assertFalse(self.api.writes)
        self.browser(scenario)

    def test_review_failure_disconnect(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            page.click("#edge-discover")
            page.click("#edge-connect")
            expect(page.locator("#edge-actual")).to_contain_text("Native timer")
            self.api.online=False
            page.click("#edge-refresh")
            expect(page.locator("#edge-actual")).to_have_text("Playback unverified")
            expect(page.locator("#edge-on")).to_be_disabled()
            expect(page.locator("#edge-pause")).to_be_enabled()
            count=len(self.api.log)
            page.click("#edge-stop")
            expect(page.locator("#edge-discover")).to_be_visible()
            self.assertEqual(len(self.api.log),count)
            self.assertFalse(self.api.writes)
        self.browser(scenario,expected_failure="/edge/api/status")

    def test_bulb_and_december(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            go("plans")
            page.fill("#cc-timezone","America/Chicago")
            page.fill("#cc-date","2026-12-15")
            page.click("#cc-add-window")
            page.click("#cc-forecast")
            expect(page.locator("#cc-week-result")).to_contain_text("32 h 0 min")
            expect(page.locator("#cc-agenda button")).to_have_count(8)
            expect(page.locator("#cc-agenda")).to_contain_text("2026-12-22 6:00 PM CST (UTC-06:00)")
            go("preview")
            page.get_by_text("Test one simulated bulb",exact=True).click()
            page.fill("#cc-lamp","#0000ff")
            page.fill("#cc-lamp","#ff0000")
            page.fill("#cc-bulb","388")
            expect(page.locator("#cc-isolate")).to_be_disabled()
            for number in (1,387):
                page.fill("#cc-bulb",str(number))
                page.click("#cc-isolate")
                page.wait_for_function("n=>document.querySelectorAll('#sim-map i')[n-1]?.rgb===16711680",arg=number)
                self.assertEqual(page.locator("#sim-map i").evaluate_all("a=>a.filter(i=>i.rgb).length"),1)
            page.click("#sim-restore")
            expect(page.locator("#sim-restore")).to_be_disabled()
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_controller_controls(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            page.click("#edge-discover")
            page.click("#edge-connect")
            expect(page.locator("#edge-actual")).to_contain_text("Native timer")
            expect(page.locator("#edge-dim")).to_be_disabled()
            page.get_by_text("Controller effects & animations",exact=True).click()
            page.click("#edge-view")
            expect(page.locator("#edge-actual")).to_contain_text("Manual")
            self.assertIn(("view",7),self.api.writes)
            page.fill("#edge-brightness","87")
            page.click("#edge-dim")
            expect(page.locator("#edge-actual")).to_contain_text("brightness 87")
            page.select_option("#edge-animation",index=3)
            page.fill("#edge-speed","122")
            page.fill("#edge-length","9")
            page.check("#edge-reverse")
            page.click("#edge-animate")
            expect(page.locator("#edge-actual")).to_contain_text("Built-in")
            self.assertEqual(self.api.data["currentEffect"]["speed"],122)
            page.click("#edge-off")
            expect(page.locator("#edge-actual")).to_contain_text("Last read: Off")
            page.click("#edge-on")
            expect(page.locator("#edge-actual")).to_contain_text("Manual")
            page.click("#edge-restore")
            expect(page.locator("#edge-actual")).to_contain_text("Native timer")
            go("zones")
            expect(page.locator("#edge-apply")).to_be_disabled()
            page.locator("#edge-zones input[type=checkbox]").first.check()
            expect(page.locator("#edge-apply")).to_be_disabled()
            page.click("#edge-all")
            page.fill("#edge-color","#ff0000")
            page.click("#edge-fill")
            expect(page.locator("#edge-zones input:checked")).to_have_count(18)
            page.click("#edge-apply")
            expect(page.locator("#edge-actual")).to_contain_text("Manual")
            self.assertEqual(fixtures.static_frame(self.api.data["currentEffect"]),[0xff0000]*387)
            page.click("#edge-none")
            expect(page.locator("#edge-dark")).to_be_disabled()
            page.locator("#edge-zones input[type=checkbox]").last.check()
            page.click("#edge-dark")
            expect(page.locator("#edge-dark")).to_be_enabled()
            self.assertEqual(fixtures.static_frame(self.api.data["currentEffect"]),[0xff0000]*377+[0]*10)
            go("home")
            page.click("#edge-forget")
            expect(page.locator("#edge-restore")).to_be_disabled()
            page.click("#edge-timer")
            expect(page.locator("#edge-actual")).to_contain_text("Native timer")
            self.assertEqual(self.api.data["daily"],[dict(enable=True)])
        self.browser(scenario)

    def test_map_controls_portable(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            go("zones")
            first=page.locator("#cc-groups>div").first
            name=first.locator("input").nth(1).input_value()
            with page.expect_download() as event:
                page.click("#cc-map-export")
            archive=event.value.path().read_bytes()
            first.locator("input").nth(3).fill("bad")
            expect(page.locator("#cc-map-export")).to_be_disabled()
            page.click("#cc-undo")
            expect(page.locator("#cc-revert")).to_be_disabled()
            first.locator("button").nth(2).click()
            expect(first.locator("input").nth(1)).not_to_have_value(name)
            page.locator("#cc-groups>div").nth(1).locator("button").nth(1).click()
            expect(first.locator("input").nth(1)).to_have_value(name)
            first.locator("button").last.click()
            expect(page.locator("#cc-save-map")).to_be_disabled()
            page.set_input_files("#cc-map-import",dict(name="zones.json",mimeType="application/json",buffer=archive))
            expect(page.locator("#cc-save-map")).to_be_enabled()
            page.click("#cc-revert")
            first.locator("input").first.check()
            page.click("#cc-use")
            expect(page.locator("#cc-fixed")).to_contain_text("Fixed bulbs")
            page.click("#cc-whole")
            expect(page.locator("#cc-fixed")).to_have_text("Whole house")
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_motion_reuse_filters(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            prompts=iter(["Motion A","Summer variation"])
            page.on("dialog",lambda d:d.accept(next(prompts)) if d.type=="prompt" else d.accept())
            go("designs")
            page.click("#cc-new")
            page.fill("#cc-category","Holiday")
            page.fill("#cc-tags","porch, summer")
            page.check("#cc-star")
            mode=page.locator("#lib-base select").first
            mode.select_option("2")
            speed=page.locator("#lib-base input[type=number]").first
            speed.fill("74")
            page.click("#cc-save-motion")
            expect(page.locator("#cc-notice")).to_contain_text("Animation saved")
            mode.select_option("0")
            speed.fill("36")
            page.click("#cc-apply-motion")
            expect(mode).to_have_value("2")
            expect(speed).to_have_value("74")
            page.get_by_text("Save variation",exact=True).click()
            expect(page.locator("#lib-message")).to_contain_text("Saved locally")
            go("designs")
            page.select_option("#cc-filter","Favorites")
            page.select_option("#cc-category-filter","Holiday")
            page.fill("#cc-search","porch")
            expect(page.locator("#cc-cards article")).to_have_count(1)
            page.select_option("#cc-filter","Static")
            expect(page.locator("#cc-cards article")).to_have_count(0)
            page.select_option("#cc-filter","Animated")
            expect(page.locator("#cc-cards article")).to_contain_text("Summer variation")
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_dst_elapsed_hours(self):
        from trimlight_week import forecast
        plan=dict(owner="native",zone="America/Chicago",rules=[
            dict(enabled=True,identity=self.store.read()["identities"]["Nebraska"],
                 start="00:00",end="04:00",days=[6])])
        for date,hours in (("2026-03-07",3),("2026-10-31",5)):
            events=forecast(plan,date,set(self.store.read()["identities"].values()))
            self.assertEqual([e["minutes"] for e in events if e["identity"]],[hours*60])
            self.assertEqual({e["abbreviation"] for e in events},{"CST","CDT"})

    def test_simulator_tools_and_daily_editor(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            go("preview")
            page.click("#sim-play")
            expect(page.locator("#sim-play")).to_have_text("Pause animation")
            page.select_option("#sim select[aria-label='Preview speed']","2")
            page.locator("#sim").get_by_text("Restart",exact=True).click()
            page.click("#sim-play")
            page.fill("#sim-time","2026-12-15T17:00")
            page.click("#sim-set")
            expect(page.locator("#sim-status")).to_contain_text("2026-12-15 17:00")
            page.click('[data-min="60"]')
            expect(page.locator("#sim-status")).to_contain_text("18:00")
            page.select_option("#sim-target","1")
            page.fill("#sim-color","#ffffff")
            page.click("#sim-apply")
            bulb=page.locator("#sim-map i").first
            expect(bulb).to_have_css("color","rgb(255, 255, 255)")
            page.locator("#sim-level").press("Home")
            expect(bulb).to_have_css("color","rgb(0, 0, 0)")
            page.locator("#sim-level").press("End")
            expect(bulb).to_have_css("color","rgb(255, 255, 255)")
            page.click("#sim-dark")
            expect(bulb).to_have_css("color","rgb(0, 0, 0)")
            go("plans")
            page.locator("#schedule-list button").first.click()
            page.select_option("#edit-effect",index=1)
            page.fill("#edit-start","17:00")
            page.fill("#edit-end","20:30")
            page.select_option("#edit-repeat","2")
            page.check("#edit-enabled")
            page.get_by_text("Review Changes",exact=True).click()
            page.click("#schedule-confirm-button")
            expect(page.locator("#schedule-editor")).to_be_hidden()
            go("preview")
            page.click("#sim-reset")
            expect(page.locator("#sim-status")).not_to_contain_text("2026-12-15 18:00")
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_legacy_edit_and_catalog(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            go("designs")
            page.click("#cc-shortcuts summary")
            page.click("#edit-christmas-animation")
            page.select_option("#christmas-animation-mode",index=2)
            page.locator("#christmas-animation-speed").press("Home")
            page.locator("#christmas-animation-brightness").press("ArrowLeft")
            page.click('[data-action="saveChristmasAnimation"]')
            expect(page.locator("#christmas-animation-message")).to_contain_text("Saved.")
            self.assertEqual(page.locator("#library").get_attribute("data-revision"),lib.revision(self.store.read()))
            go("settings")
            with page.expect_download() as event:
                page.click("#lib-backup")
            self.assertIn("Christmas",event.value.path().read_text(encoding="utf-8"))
            go("studio")
            page.click("#cc-catalog summary")
            page.select_option("#animation-family","fade")
            page.locator("#animation-speed").press("End")
            page.locator("#animation-brightness").press("ArrowLeft")
            page.click("#animation-preview-button")
            expect(page.locator("#animation-restore-button")).to_be_enabled()
            page.click("#animation-restore-button")
            expect(page.locator("#sim-restore")).to_be_disabled()
            page.click("#animation-preview-button")
            expect(page.locator("#sim-discard")).to_be_enabled()
            page.click("#sim-discard")
            expect(page.locator("#sim-discard")).to_be_disabled()
            page.click("#animation-timer-button")
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_evening_handoff_and_conflict(self):
        from playwright.sync_api import expect
        self.api.data.update(switchState=0,daily=[dict(enable=True)])
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            page.click("#edge-discover")
            page.click("#edge-connect")
            expect(page.locator("#edge-actual")).to_contain_text("Last read: Off")
            go("plans")
            expect(page.locator("#edge-handoff")).to_contain_text("1 native daily")
            page.click("#edge-evening")
            page.click("#edge-evening")
            page.click("#edge-save")
            expect(page.locator("#edge-result")).to_contain_text("overlap")
            expect(page.locator("#edge-rules select")).to_have_count(2)
            page.locator("#edge-rules button").last.click()
            page.click("#edge-simulate")
            expect(page.locator("#cc-week-result")).to_contain_text("48 h")
            page.click("#edge-save")
            expect(page.locator("#edge-result")).to_contain_text("Local plan saved")
            expect(page.locator("#cc-plan-next")).to_contain_text("Paused")
            expect(page.locator("#edge-arm")).to_be_disabled()
            plan=self.plans.read(fixtures.KEY)
            self.assertEqual(plan["owner"],"native")
            rule,=plan["rules"]
            self.assertEqual((rule["start"],rule["end"],rule["days"]),("17:00","23:00",list(range(7))))
            self.assertFalse(self.api.writes)
            self.assertEqual(self.api.data["daily"],[dict(enable=True)])
        self.browser(scenario)

    def test_plan_arm_pause_browser(self):
        from playwright.sync_api import expect
        self.api.data.update(switchState=0,daily=[])
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            page.click("#edge-discover")
            page.click("#edge-connect")
            expect(page.locator("#edge-actual")).to_contain_text("Last read: Off")
            go("plans")
            page.select_option("#edge-owner","dashboard")
            page.fill("#edge-tz","America/Chicago")
            page.click("#edge-add")
            page.locator("#edge-rules input").first.check()
            expect(page.locator("#edge-arm")).to_be_disabled()
            page.click("#edge-save")
            expect(page.locator("#edge-arm")).to_be_enabled()
            page.click("#edge-arm")
            expect(page.locator("#edge-pause")).to_be_enabled()
            page.click("#edge-pause")
            expect(page.locator("#edge-arm")).to_be_enabled()
            page.locator("#edge-rules button").first.click()
            page.click("#edge-save")
            expect(page.locator("#edge-result")).to_contain_text("Local plan saved")
            expect(page.locator("#edge-arm")).to_be_disabled()
            self.assertFalse(self.api.writes)
        self.browser(scenario)

    def test_merge_and_wiring(self):
        from playwright.sync_api import expect
        before=self.store.read()
        incoming=lib.change(before["document"],"duplicate",dict(source="Everyday",name="Imported"))
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            go("settings")
            page.set_input_files("#lib-file",dict(name="new.json",mimeType="application/json",buffer=lib.encode(incoming)))
            with page.expect_event("load"):
                page.get_by_text("Merge library file",exact=True).click()
            expect(page.locator("#cc-cards article")).to_have_count(7)
            after=self.store.read()
            for name,uid in before["identities"].items():
                self.assertEqual(after["identities"][name],uid)
            self.assertIn("Imported",after["identities"])
            go("zones")
            page.get_by_text("Wiring names and boundaries",exact=True).click()
            count=page.locator("#lib-house input[type=number]").first
            count.fill("0")
            expect(page.locator("#lib-layout")).to_be_disabled()
            count.fill("20")
            page.locator("#lib-house input").first.fill("North")
            with page.expect_event("load"):
                page.click("#lib-layout")
            self.assertEqual(self.store.read()["document"]["zones"][0]["Name"],"North")
            self.assertEqual(self.store.read()["identities"],after["identities"])
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_preview_shortcuts(self):
        from playwright.sync_api import expect
        def scenario(page,go):
            page.on("dialog",lambda d:d.accept())
            go("designs")
            page.click("#cc-shortcuts summary")
            for name in ("Everyday","Christmas","Nebraska","Halloween","ChristmasMagic","CandyCane"):
                with page.expect_response("**/offline/api/action") as res:
                    page.click('[data-preset="'+name+'"]')
                self.assertEqual(res.value.status,200)
            page.click("#edit-christmas-animation")
            page.click('[data-action="closeChristmasAnimationEditor"]')
            page.click("#cc-shortcuts [data-action=returnToTimer]")
            go("zones")
            page.click("#cc-to-map")
            page.click("#cc-zone-tools summary")
            page.click("#toggle-zones")
            page.select_option("#zone-start-mode","off")
            page.click("#initialize-zones")
            expect(page.locator(".zone-card")).to_have_count(18)
            go("preview")
            page.click("#cc-sim-status summary")
            page.click("#sim [data-mode='0']")
            page.click("#sim [data-mode='2']")
            page.click("#sim [data-min='1440']")
            page.click('#sim-tag a[href="#library"]')
            expect(page.locator("#designs")).to_be_visible()
            go("studio")
            page.select_option("#lib-type","Builtin")
            page.fill("#lib-length","75")
            page.check("#lib-reverse")
            page.click("#lib-preview")
            expect(page.locator("#sim-restore")).to_be_enabled()
            self.assertFalse(self.api.log)
        self.browser(scenario)

    def test_navigation_refresh_and_cancel(self):
        from playwright.sync_api import expect
        self.api.data["effects"].append(dict(fixtures.pattern([321]),name="Second",id=8))
        def scenario(page,go):
            go("preview")
            page.click('#sim-tag a[href="#sim-map"]')
            expect(page.locator("#sim-map i")).to_have_count(387)
            go("plans")
            page.click("#cc-timers summary")
            expect(page.locator("#schedule-list")).to_be_hidden()
            page.click("#cc-timers summary")
            page.locator("#schedule-list button").last.click()
            page.click('[data-action="closeScheduleEditor"]')
            expect(page.locator("#schedule-editor")).to_be_hidden()
            go("studio")
            with page.expect_event("load"):
                page.click("#lib-reload")
            go("home")
            page.click("#edge-discover")
            page.select_option("#edge-device",index=0)
            page.click("#edge-connect")
            expect(page.locator("#edge-actual")).to_contain_text("Native timer")
            page.get_by_text("Controller effects & animations",exact=True).click()
            page.select_option("#edge-native","8")
            expect(page.locator("#edge-view")).to_be_enabled()
            go("designs")
            expect(page.locator('[data-native-id="8"]')).to_have_count(1)
            self.api.data["effects"].pop()
            page.click("#cc-review")
            expect(page.locator('[data-native-id="8"]')).to_have_count(0)
            expect(page.locator("#cc-notice")).to_contain_text("refreshed")
            self.assertFalse(self.api.writes)
        self.browser(scenario)

    def test_center_browser(self):
        self.browser()

    def browser(self,scenario=None,expected_failure=None):
        failures=[]
        from playwright.sync_api import sync_playwright, expect
        errors = []
        client = self.app.test_client()
        def restart():
            nonlocal client
            with patch.object(os,"environ",fixtures.ENV.copy()):
                client=create_companion(store=self.store,plans=self.plans,api=self.api,
                                        pause=lambda _:None,center=True).test_client()
        self.restart_host=restart
        def handle(route):
            request = route.request
            if not request.url.startswith(fixtures.ORIGIN + "/"):
                errors.append("Unexpected network access")
                route.abort()
                return
            headers = {"Authorization": fixtures.AUTH}
            for key in ("x-csrf-token","content-type","origin"):
                if key in request.headers:
                    headers[key] = request.headers[key]
            with patch.object(os, "environ", fixtures.ENV.copy()):
                reply = client.open(request.url[len(fixtures.ORIGIN):], base_url=fixtures.ORIGIN,
                                    headers=headers, method=request.method, data=request.post_data)
            if reply.status_code >= 400 and request.url==fixtures.ORIGIN+str(expected_failure):
                failures.append(reply.status_code)
            elif reply.status_code >= 400:
                errors.append((request.url, reply.status_code, reply.text[:160]))
            route.fulfill(status=reply.status_code, headers=dict(reply.headers), body=reply.data)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"),
                args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            try:
                context = browser.new_context(offline=True,service_workers="block",reduced_motion="reduce")
                context.route("**/*",handle)
                page = context.new_page()
                page.set_default_timeout(5500)
                page.on("pageerror",lambda err:errors.append(str(err)))

                page.goto(fixtures.ORIGIN + "/")
                def go(view):
                    page.click('nav a[href="#'+view+'"]')
                    expect(page.locator("#"+view)).to_be_visible()
                if scenario:
                    scenario(page,go)
                    if expected_failure:self.assertEqual(len(failures),1)
                    self.assertFalse(errors,errors)
                    return
                page.on("dialog",lambda d:d.accept(d.default_value or "Running") if d.type=="prompt" else d.accept())
                expect(page.locator("#cc-cards article")).to_have_count(6)
                expect(page.locator("#cc-hint")).to_contain_text("Sample library")
                go("zones")
                page.click("#cc-add")
                expect(page.locator("#cc-save-map")).to_be_disabled()
                page.click("#cc-undo")
                page.locator("#cc-groups input[type=checkbox]").nth(0).check()
                page.locator("#cc-groups input[type=checkbox]").nth(2).check()
                page.click("#cc-merge")
                expect(page.locator("#cc-groups>div")).to_have_count(17)
                page.click("#cc-undo")
                page.locator("#cc-groups button").first.click()
                expect(page.locator("#cc-groups>div")).to_have_count(19)
                page.locator("#cc-groups input").nth(1).fill("Entry")
                page.locator("#cc-groups input").nth(3).fill("1-12")
                expect(page.locator("#cc-save-map")).to_be_disabled()
                page.locator("#cc-groups input").nth(3).fill("1-10")
                expect(page.locator("#cc-impact")).to_contain_text("CandyCane")
                page.click("#cc-save-map")
                expect(page.locator("#cc-notice")).to_contain_text("Zone map saved")
                png = page.evaluate("document.createElement('canvas').toDataURL().split(',')[1]")
                page.set_input_files('#cc-image', dict(name="test.png", mimeType="image/png",
                                                        buffer=base64.b64decode(png)))
                page.click("#cc-canvas",position=dict(x=10,y=10))
                page.click("#cc-canvas",position=dict(x=120,y=45))
                page.click("#cc-save-photos")
                expect(page.locator("#cc-photo-status")).to_contain_text("Views saved")
                expect(page.locator("#cc-coverage")).to_contain_text("10 / 387")
                go("designs")
                page.click("#cc-new")
                page.fill("#lib-name","Porch")
                page.fill("#cc-tags","summer, weekend")
                page.check("#cc-star")
                page.click("#lib-save")
                expect(page.locator("#lib-message")).to_contain_text("Saved locally")
                go("home")
                page.locator("#cc-favorites button").first.click()
                page.select_option("#lib-base select","1")
                page.fill("#lib-base input[type=number] >> nth=0","99")
                page.click("#lib-preview")
                expect(page.locator("#sim-map i")).to_have_count(387)
                expect(page.locator("#sim-restore")).to_be_enabled()
                page.click("#lib-save")
                expect(page.locator("#lib-message")).to_contain_text("Saved locally")
                self.assertEqual(self.store.read()["document"]["presets"]["Porch"]["Mode"], 1)
                self.assertFalse(self.api.log)
                go("settings")
                with page.expect_event("load"):
                    page.click("#cc-rollback")
                expect(page.locator("#cc-cards article")).to_have_count(7)
                self.assertEqual(int(self.store.read()["document"]["presets"]["Porch"].get("Mode",0)),0)
                with page.expect_event("load"):
                    page.click("#cc-rollback")
                expect(page.locator("#cc-cards article")).to_have_count(7)
                self.assertEqual(self.store.read()["document"]["presets"]["Porch"]["Mode"],1)
                go("home")
                page.click("#edge-discover")
                page.click("#edge-connect")
                expect(page.locator("#edge-actual")).to_contain_text("Native timer")
                page.locator("#cc-favorites button.physical").click()
                expect(page.locator("#edge-restore")).to_be_enabled()
                self.assertEqual(self.api.data["currentEffect"]["speed"],99)
                page.click("#edge-restore")
                expect(page.locator("#edge-actual")).to_contain_text("Native timer")
                page.locator("#cc-favorites button",has_text="Schedule").click()
                expect(page.locator("#edge-rules select")).to_have_count(1)
                page.locator("#edge-rules input[type=checkbox]").first.check()
                writes = deepcopy(self.api.writes)
                page.click("#edge-simulate")
                expect(page.locator("#cc-agenda")).to_contain_text("Porch")
                self.assertEqual(self.api.writes,writes)
                self.assertFalse(self.plans.path.exists())
                page.click("#edge-save")
                expect(page.locator("#edge-result")).to_contain_text("Local plan saved")
                self.assertEqual(self.plans.read(fixtures.KEY)["rules"][0]["identity"],
                                 self.store.read()["identities"]["Porch"])
                self.assertEqual(self.api.data["daily"],[dict(enable=True)])
                self.assertEqual([op for op,_ in self.api.writes],["mode","preview","mode"])
                self.assertFalse(errors,errors)
            finally:
                browser.close()

    def test_private_backup_restore_and_corruption(self):
        import center_backup
        old = self.store.read()
        document = project()
        latest = lib.snapshot(document, old, "import")
        self.store.commit(old, latest)
        plan = self.plans.read(fixtures.KEY)
        revision = lib.revision(plan)
        plan["rules"].append(dict(identity=latest["identities"]["Glow"], enabled=True,
                                  days=[0,1,2,3,4,5,6], start="21:00", end="02:00"))
        self.plans.save(fixtures.KEY, plan, revision)
        file = self.root / "test.tlbackup"
        center_backup.backup(self.root, file)
        restored = self.root / "restored"
        center_backup.restore(file, restored)
        self.assertEqual(center_backup.collect(restored),center_backup.collect(self.root))
        with self.assertRaises(lib.LibraryError):
            center_backup.restore(file, restored)
        file.write_bytes(file.read_bytes().replace(b"Glow",b"Flow"))
        with self.assertRaises(lib.LibraryError):
            center_backup.restore(file, self.root/"invalid")
        self.assertEqual(self.store.read(),latest)

    def test_backup_plans_before_first_library_edit(self):
        import center_backup
        key = fixtures.KEY
        plan = self.plans.read(key)
        revision = lib.revision(plan)
        identity = self.store.read()["identities"]["Everyday"]
        plan["rules"].append(dict(identity=identity, enabled=True, days=[2], start="12:00", end="13:00"))
        self.plans.save(key,plan,revision)
        file = self.root/"example.tlbackup"
        center_backup.backup(self.root,file)
        center_backup.restore(file,self.root/"copy")
        self.assertEqual(center_backup.collect(self.root/"copy")["plans"][key],plan)
        revision = lib.revision(plan)
        plan["rules"][0]["identity"] = "0"*32
        self.plans.save(key,plan,revision)
        with self.assertRaises(lib.LibraryError):
            center_backup.collect(self.root)

    def test_launcher_defaults_to_isolated_preview(self):
        import control_center as center
        with patch.dict(os.environ,{},clear=True), patch.object(center.sys.stdin,"isatty",return_value=True), \
                patch("builtins.input",return_value=""), patch("builtins.print"), \
                patch.object(center,"password",return_value="a"*64), \
                patch.object(center,"load",side_effect=AssertionError("live preferences")), \
                patch("trimlight_offline.create_dashboard") as factory:
            center.main()
            factory.assert_called_once_with(center=True)
            self.assertEqual(os.environ["TRIMLIGHT_OFFLINE"],"1")
            self.assertNotIn("TRIMLIGHT_LIVE",os.environ)
            factory.return_value.run.assert_called_once_with(host="127.0.0.1",port=5002,debug=False,
                                                             use_reloader=False,load_dotenv=False)

    def test_launcher_live_requires_explicit_choice_and_absent_flag(self):
        import control_center as center
        from trimlight_safety import OfflineError
        config = dict(center.DEFAULT,pins=[fixtures.ENV["TRIMLIGHT_EDGE_PINS"]])
        with patch.dict(os.environ,{"TRIMLIGHT_OFFLINE":"0","USERPROFILE":str(self.root),
                                    "HOME":str(self.root)},clear=True), \
                patch.object(center.sys.stdin,"isatty",return_value=True), \
                patch("builtins.input",return_value="2"), patch("builtins.print"), \
                patch.object(center,"password",return_value="a"*64) as password, \
                patch.object(center,"load",return_value=config),patch("companion_app.main") as start:
            with self.assertRaises(OfflineError):
                center.main()
            password.assert_not_called()
            start.assert_not_called()
            del os.environ["TRIMLIGHT_OFFLINE"]
            center.main()
            start.assert_called_once_with()
            self.assertEqual(os.environ["TRIMLIGHT_EDGE_PINS"],config["pins"][0])

    def test_private_preferences(self):
        import control_center as center
        folder = self.root / "settings"
        config = dict(center.DEFAULT, pins=[fixtures.ENV["TRIMLIGHT_EDGE_PINS"]])
        center.save(folder, config)
        self.assertEqual(center.load(folder),config)
        for bad in (dict(password="private"),dict(pins=["fake"]),dict(pins=config["pins"]*2),
                    dict(host="0.0.0.0"),dict(version=True)):
            with self.assertRaises(ValueError):
                center.save(folder,dict(config,**bad))
        self.assertEqual(center.load(folder),config)
        self.assertNotIn(fixtures.TOKEN,(folder/"settings.json").read_text())
