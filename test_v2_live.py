"""No server, credential access or transport. All controller operations use Fake."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import trimlight_library as lib
from test_trimlight_companion import Fake, KEY
from test_v2_web import PASSWORD, ORIGIN
from v2.engine import Engine
from v2.platform import Physical, Simulator, prepare_live, backup, SIM
from v2.web import account, create


class LiveManual(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve()
        practice=Engine(root/"practice",Simulator())
        record=lib.snapshot(lib.samples())
        self.ids=record["identities"]
        with practice.session() as s:
            s.update(users={"admin":account(PASSWORD,True),"sam":account(PASSWORD,False)},
                     record=record,pin=SIM,authority=True,review="old")
            s["users"]["admin"]["favorites"]=[self.ids["CandyCane"]]
            practice.save(s)
        archive=root/"practice.json"
        backup(practice,archive)
        with patch("v2.platform.vault",side_effect=AssertionError):
            prepare_live(root,archive)
            with self.assertRaises(FileExistsError):
                prepare_live(root,archive)
        self.api=Fake()
        self.api.data.update(switchState=2,daily=[dict(id=0,enable=True),dict(id=1,enable=False)],
                             calendar=[dict(id=3)],ports=[dict(id=i,start=1,end=600) for i in range(1,5)])
        self.saved=deepcopy(self.api.data)
        self.device=Physical(self.api,True)
        self.device.pause=lambda _:None
        self.engine=Engine(root/"edge",self.device)
        self.login("observe")
        self.assertFalse(self.state["authority"])
        self.assertIsNone(self.state["pin"])
        self.assertEqual(self.state["favorites"],[self.ids["CandyCane"]])
        self.assertEqual(self.state["record"]["document"],record["document"])
        self.step("discover")
        self.step("select",pin=KEY,confirm=True)
        self.step("review")
        self.step("verifyController",pin=KEY,confirm=True)
        self.assertTrue(self.state["verified"])
        self.assertFalse(self.api.writes)

    def login(self,mode,user="admin"):
        self.client=create(self.engine,mode).test_client()
        self.headers={"Origin":ORIGIN}
        self.state,self.headers["X-CSRF"]=self.post("login",name=user,password=PASSWORD).get_json()

    def post(self,op,**kw):
        return self.client.post("/api",base_url=ORIGIN,json=dict(op=op,**kw),headers=self.headers)

    def step(self,op,expected=200,**kw):
        res=self.post(op,revision=self.state["revision"],**kw)
        self.assertEqual(res.status_code,expected,res.get_json())
        if expected==200:
            self.state=res.get_json()[0]

    def test_native_copy_edit_never_calls_controller(self):
        self.login("control")
        entry=self.state["native"][0]
        self.step("create",native=entry["scheduleID"],name="Deck Lighting")
        doc=self.state["record"]["document"]
        self.assertEqual(doc["presets"]["Deck Lighting"],entry["local"])
        changed=dict(entry["local"],Colors=["#ffeecc"])
        self.step("edit",source="Deck Lighting",name="Deck Lighting",definition=changed)
        self.assertEqual(self.state["record"]["document"]["presets"]["Deck Lighting"],changed)
        self.assertEqual(self.api.data,self.saved)
        self.assertFalse(self.api.writes)

    def test_manual_timer_and_native(self):
        self.step("switch",403,target=1,confirm=True)
        self.login("control","sam")
        self.step("switch",403,target=1,confirm=True)
        self.login("control")
        self.step("approve",403,confirm=True)
        self.step("activate",400,identity=self.ids["CandyCane"],confirm=True)
        self.step("switch",403,target=1,confirm=False)
        self.assertFalse(self.api.writes)
        self.step("switch",target=1,confirm=True)
        self.assertEqual(self.api.writes,[("mode",1)])
        self.step("activate",identity=self.ids["CandyCane"],confirm=True)
        self.step("activate",adjust=True,brightness=123,confirm=True)
        self.assertEqual(self.api.writes[-1][1]["brightness"],123)
        self.step("activate",identity=self.state["native"][0]["scheduleID"],confirm=True)
        self.assertEqual(self.api.writes[-1],("view",7))
        self.step("activate",zone=0,color="#00ff00",level=255,confirm=True)
        self.assertEqual(self.api.writes[-1][1]["pixels"][0]["color"],0xff00)
        self.step("switch",target=0,confirm=True)
        self.step("switch",target=2,confirm=True)
        self.engine.tick()
        self.assertEqual(self.api.writes[-2:],[("mode",0),("mode",2)])
        for field in ("daily","calendar","effects","ports"):
            self.assertEqual(self.api.data[field],self.saved[field])
        self.assertFalse(self.state["authority"])

    def test_stale_wiring_and_speed(self):
        self.login("control")
        self.api.data["switchState"]=1
        self.api.data["currentEffect"]["mode"]=1
        self.step("switch",400,target=0,confirm=True)
        self.step("review")
        self.step("activate",adjust=True,speed=90,confirm=True)
        self.assertEqual(self.api.writes[-1][1]["speed"],90)
        self.api.data["ports"][0]["end"]=500
        self.step("review")
        self.assertFalse(self.state["verified"])
        self.step("switch",400,target=0,confirm=True)
        self.assertEqual(len(self.api.writes),1)

    def test_uncertain_no_repeat(self):
        self.login("control")
        self.device.api.mode=lambda _,mode:self.api.log.append(("mode",mode))
        self.step("switch",target=1,confirm=True)
        self.assertTrue(self.state["pending"])
        self.step("switch",400,target=1,confirm=True)
        self.engine.tick()
        self.assertEqual(self.api.writes,[("mode",1)])

        self.step("review")
        self.step("reconcile",confirm=True)
        self.assertFalse(self.state["pending"])
        self.assertFalse(self.state["authority"])
        self.assertEqual(self.api.writes,[("mode",1)])

    def test_phone_confirmation(self):
        self.device.pi_scheduler=True
        self.device.clock_ready=lambda: True
        from datetime import datetime,timezone
        self.engine.clock=lambda:datetime(2027,1,1,16,0,tzinfo=timezone.utc)
        self.api.data.update(state=0,currentDatetime=dict(year=27,month=1,day=1,hours=16,minutes=0,seconds=0))
        self.api.data["calendar"]=[]
        self.api.data["daily"][0].update(startTime=dict(hours=17,minutes=0),endTime=dict(hours=23,minutes=0))
        self.step("review")
        with self.engine.session() as s:
            s.update(shortcuts=[dict(name="House peaks",groups=[0,1])],hostApproval="demo",plan=dict(owner="dashboard",zone="UTC",rules=[
                dict(identity=self.ids["CandyCane"],days=list(range(7)),start="16:03",end="16:07",enabled=True)]))
            self.engine.save(s)
        import shutil,os
        from playwright.sync_api import sync_playwright, expect
        client=create(self.engine,"control").test_client()
        errors=[]
        def route(r):
            req=r.request
            if not req.url.startswith(ORIGIN+"/"):
                errors.append("Unexpected network request")
                return r.abort()
            res=client.open(req.url[len(ORIGIN):],base_url=ORIGIN,method=req.method,
                            headers={k:v for k,v in req.headers.items() if k in ("origin","content-type","x-csrf")},
                            data=req.post_data)
            r.fulfill(status=res.status_code,headers=dict(res.headers),body=res.data)
            res.close()
        with sync_playwright() as pw:
            browser_name=os.environ.get("V2_BROWSER","chromium")
            options={} if browser_name!="chromium" else dict(executable_path=shutil.which("chromium"),
                args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            browser=getattr(pw,browser_name).launch(**options)
            page=browser.new_page(offline=browser_name!="firefox",service_workers="block",viewport={"width":390,"height":844})
            page.set_default_timeout(5000)
            page.context.route("**/*",route)
            page.on("pageerror",lambda err:errors.append(str(err)))
            page.goto(ORIGIN)
            def button(label):
                return page.get_by_role("button",name=label,exact=True)
            page.get_by_label("Account").fill("admin")
            page.get_by_label("Password").fill(PASSWORD)
            button("Sign in").click()
            expect(page.locator("#mode")).to_contain_text("LIVE")
            expect(button("Activate preset")).to_be_visible()
            expect(button("Switch to Manual")).to_have_count(0)
            self.assertFalse(self.api.writes)
            page.on("dialog",lambda d:d.accept("SUPERVISE ONCE") if d.type=="prompt" else d.accept())
            page.get_by_label("Choose preset").select_option(label="CandyCane")
            button("Activate preset").click()
            expect(page.locator("main")).to_contain_text("Active · CandyCane")
            self.assertEqual([w[0] for w in self.api.writes],["mode","preview"])
            page.get_by_label("Movement",exact=False).first.select_option("5")
            page.locator("input[type=range]").first.evaluate("""el=>{
              for(let i=80;i<=140;i++){ el.value=i;el.dispatchEvent(new Event('input')); }
            }""")
            expect(page.locator("main")).to_contain_text("55% brightness")
            self.assertEqual(len(self.api.writes),3)
            self.assertEqual(self.api.writes[-1][1]["mode"],5)
            page.get_by_label("Speed",exact=False).first.fill("101")
            expect(page.locator("main")).to_contain_text("Updating lighting")
            expect(page.locator("main")).not_to_contain_text("Updating lighting")
            self.assertEqual(self.api.writes[-1][1]["speed"],101)
            button("Presets").click()
            expect(page.get_by_label("Native · native pattern")).to_be_visible()
            self.assertEqual(len(self.api.writes),4)
            button("Schedules").click()
            page.get_by_text("Advanced · Native schedule details",exact=False).click()
            expect(page.get_by_text("Daily slot 0",exact=True)).to_be_visible()
            button("Back up native timers").click()
            expect(button("Create new baseline")).to_be_visible()
            expect(button("Approve Pi scheduling")).to_be_disabled()
            expect(button("Review disable")).to_have_count(0)
            page.get_by_text("Advanced scheduling and diagnostics",exact=True).click()
            button("Start supervised test").click()
            expect(page.locator("main")).to_contain_text("Supervised test only")
            button("Pause Application Scheduling").click()
            button("Use application schedules").click()
            expect(button("Add window")).to_be_visible()
            page.get_by_text("Maintenance",exact=True).click()
            button("Pause Application Scheduling").click()
            button("Use application schedules").click()
            page.get_by_text("Advanced scheduling and diagnostics",exact=True).click()
            button("Return to Native Timer").click()
            expect(button("Use application schedules")).to_be_visible()
            self.assertEqual(len(self.api.writes),5)
            button("Settings").click()
            page.get_by_text("Household members",exact=True).click()
            button("Allow live control").click()
            expect(button("Revoke live control")).to_be_visible()
            button("Sign out").click()
            page.get_by_label("Account").fill("sam")
            page.get_by_label("Password").fill(PASSWORD)
            button("Sign in").click()
            expect(button("Activate preset")).to_be_visible()
            page.get_by_label("Choose preset").select_option(label="Native · Controller 7")
            button("Activate preset").click()
            expect(page.locator("main")).to_contain_text("Active · Native")
            page.get_by_text("Individual areas",exact=True).click()
            button("House peaks").click()
            expect(page.locator(".areaChoices input:checked")).to_have_count(2)
            button("Set selected areas").click()
            expect(button("Apply combined lighting")).to_be_enabled()
            button("Apply combined lighting").click()
            expect(button("Reset all areas")).to_be_visible()
            expect(page.get_by_label("Movement").first).to_be_visible()
            button("Turn off").click()
            expect(button("Turn on")).to_be_visible()
            self.assertEqual(self.api.writes[-4:-2],[("mode",1),("view",7)])
            self.assertEqual(self.api.writes[-2][0],"preview")
            self.assertEqual(self.api.writes[-1],("mode",0))
            button("Settings").click()
            expect(page.get_by_text("Household members",exact=True)).to_have_count(0)
            button("Schedules").click()
            expect(button("Back up native timers")).to_have_count(0)
            expect(page.get_by_text("Daily slot 0",exact=True)).to_have_count(0)
            self.assertFalse(errors)
            browser.close()
    def test_restart_and_missing_native_settings(self):
        from v2.platform import open_engine
        with patch("v2.platform.require_live"), patch("v2.platform.vault",side_effect=AssertionError):
            with patch.dict("os.environ",{"SSLKEYLOGFILE":""}):
                restarted=open_engine(self.engine.root.parent,"control")
            with restarted.session() as s:
                self.assertIsNone(s["review"])
                self.assertFalse(s["authority"])
        self.login("control")
        self.step("switch",400,target=1,confirm=True)
        self.api.data.pop("calendar")
        self.step("review")
        self.assertTrue(self.state["conflict"])
        self.step("switch",400,target=1,confirm=True)
        self.assertFalse(self.api.writes)

    def test_unknown_manual_effect_allows_timer_recovery_only_or_off(self):
        self.login("control")
        self.api.data.update(switchState=1,currentEffect={"category":1,"mode":99})
        self.step("review")
        self.assertTrue(self.state["playback"]["unknown"])
        self.step("activate",400,identity=self.ids["CandyCane"],confirm=True)
        self.step("switch",target=2,confirm=True)
        self.assertEqual(self.api.writes,[("mode",2)])

    def grant(self):
        self.login("control")
        self.step("settings.liveAccess",name="sam",allow=True,confirm=True)
        self.login("control","sam")
        self.assertTrue(self.state["liveAccess"])
        for key in ("pin","devices","members","history","backups","accounts"):
            self.assertNotIn(key,self.state)

    def test_exact_or_no_activation(self):
        from test_v2_optimizer import accent
        from v2.designer import decode_static
        self.grant()
        self.step("review")
        self.step("switch",target=1,confirm=True)
        self.step("create",name="Accent Override Test",draft=accent())
        key=self.state["record"]["identities"]["Accent Override Test"]
        self.step("activate",422,identity=key,confirm=True)
        self.assertEqual(self.api.writes,[("mode",1)])
        repeated=[[a+n,b+n,c] for n in range(0,387,16) for a,b,c in accent()["overrides"]]
        self.step("create",name="Repeated detail",draft=dict(accent(),overrides=repeated))
        key=self.state["record"]["identities"]["Repeated detail"]
        self.step("activate",identity=key,confirm=True)
        action,effect=self.api.writes[-1]
        self.assertEqual(action,"preview")
        self.assertEqual(len(effect["pixels"]),10)
        self.assertEqual(effect["brightness"],128)
        expected=[0,0xff0000,0xffe0a0,0]+[0xffe0a0,0,0,0]*3
        self.assertEqual(decode_static(effect,387),(expected*25)[:387])
        self.assertEqual(self.api.data["daily"],self.saved["daily"])
        self.assertFalse(self.state["authority"])

    def test_family_controls_and_boundaries(self):
        self.grant()
        for op in ("settings.liveAccess","settings.role","settings.photo","settings.reset",
                   "approve","pause","toggle","reconcile","plan","discover","select","verifyController",
                   "user","disable","recover","backup","groups"):
            self.step(op,403,confirm=True)
        self.step("review")
        self.step("switch",403,target=1,confirm=False)
        self.step("switch",target=1,confirm=True)
        self.step("activate",identity=self.ids["CandyCane"],confirm=True)
        self.step("activate",adjust=True,brightness=97,confirm=True)
        self.assertEqual(self.api.writes[-1][1]["brightness"],97)
        self.step("activate",identity=self.state["native"][0]["scheduleID"],confirm=True)
        self.assertEqual(self.api.writes[-1],("view",7))
        self.step("activate",zone=0,color="#ff0000",level=255,confirm=True)
        self.assertEqual(self.api.writes[-1][1]["pixels"][0]["color"],0xff0000)
        draft=dict(whole=True,speed=40,brightness=170,mode=1,areas=[
            dict(groups=[],steps=[dict(color="#00ff00",count=2)])])
        self.step("create",name="Personal",draft=draft)
        key=self.state["record"]["identities"]["Personal"]
        self.step("favorite",identity=key)
        self.step("activate",identity=self.state["favorites"][0],confirm=True)
        self.step("activate",adjust=True,speed=95,confirm=True)
        self.assertEqual(self.api.writes[-1][1]["speed"],95)
        self.step("switch",target=0,confirm=True)
        self.step("switch",target=1,confirm=True)
        self.login("control")
        self.assertEqual(self.state["playback"],{"mode":1,"personal":True})
        self.login("control","sam")
        self.step("switch",target=2,confirm=True)
        self.assertEqual(self.api.writes[-3:],[("mode",0),("mode",1),("mode",2)])
        self.assertFalse(self.state["authority"])
        for field in ("daily","calendar","effects","ports"):
            self.assertEqual(self.api.data[field],self.saved[field])

    def test_family_session_revocation_and_stale_review(self):
        self.grant()
        self.api.data["calendar"].append(dict(id=4))
        self.step("switch",400,target=1,confirm=True)
        self.step("review")
        family=self.client,self.headers,self.state
        self.login("control")
        self.step("settings.liveAccess",name="sam",allow=False,confirm=True)
        self.client,self.headers,self.state=family
        self.step("switch",401,target=1,confirm=True)
        self.login("control","sam")
        self.step("switch",403,target=1,confirm=True)
        self.step("review",403)
        self.assertFalse(self.api.writes)

    def test_family_pending_blocks_recovery(self):
        self.grant()
        self.api.mode=lambda _,mode:self.api.log.append(("mode",mode))
        self.step("switch",target=1,confirm=True)
        self.assertTrue(self.state["pending"])
        self.step("switch",403,target=1,confirm=True)
        self.step("reconcile",403,confirm=True)
        self.assertEqual(self.api.writes,[("mode",1)])

    def test_desktop_and_verified_rollback(self):
        from v2 import desktop, platform
        from unittest.mock import Mock
        import os
        root=self.engine.root.parent
        dest=root/"before.json"
        with patch.object(desktop,"check_port"),patch.object(platform,"vault",side_effect=AssertionError):
            self.grant()
            db=self.engine.path.read_bytes()
            desktop.cold_backup(root,dest)
            self.assertEqual(db,self.engine.path.read_bytes())
            with self.assertRaises(FileExistsError):
                desktop.cold_backup(root,dest)
            copy=Engine(root/"rollback"/"edge",Physical(None))
            platform.restore_household(copy,dest)
            with copy.session() as saved, self.engine.session() as original:
                for key in ("users","record","plan","pin","approvedWiring","owners"):
                    self.assertEqual(saved[key],original[key])
                self.assertFalse(saved["authority"])
                self.assertIsNone(saved["review"])
            with patch.dict(os.environ,{},clear=False),patch.object(desktop,"open_engine",return_value=self.engine):
                os.environ.pop("TRIMLIGHT_OFFLINE",None)
                server=Mock()
                factory=Mock(return_value=server)
                browser=Mock()
                self.api.log.clear()
                desktop.launch(root,factory,browser)
                browser.assert_called_once_with("http://127.0.0.1:8765/")
                self.assertEqual(factory.call_args.kwargs,dict(host="127.0.0.1",port=8765))
                server.run.assert_called_once()
                server.close.assert_called_once()
                self.assertEqual(self.api.log,[])
                os.environ["TRIMLIGHT_OFFLINE"]="1"
                with self.assertRaises(desktop.StartupError):
                    desktop.launch(root,factory,browser)
                factory.assert_called_once()

    def test_launcher_rejects_occupied_port(self):
        from v2 import desktop
        with patch.object(desktop.socket,"socket") as sock:
            sock.return_value.__enter__.return_value.bind.side_effect=OSError
            with self.assertRaisesRegex(desktop.StartupError,"already"):
                desktop.check_port()
