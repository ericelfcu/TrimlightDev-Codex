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
        import shutil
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
            browser=pw.chromium.launch(executable_path=shutil.which("chromium"),
                args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            page=browser.new_page(offline=True,service_workers="block",viewport={"width":390,"height":844})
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
            expect(button("Apply Preset")).to_have_count(0)
            page.once("dialog",lambda d:d.dismiss())
            button("Switch to Manual").click()
            self.assertFalse(self.api.writes)
            page.on("dialog",lambda d:d.accept())
            button("Switch to Manual").click()
            expect(button("Apply Preset")).to_be_visible()
            self.assertEqual(self.api.writes,[("mode",1)])
            page.get_by_label("Choose preset").select_option(label="CandyCane")
            button("Apply Preset").click()
            expect(page.locator("main")).to_contain_text("Active · CandyCane")
            button("Return to Native Timer").click()
            expect(button("Switch to Manual")).to_be_visible()
            self.assertEqual([w[0] for w in self.api.writes],["mode","preview","mode"])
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
