import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from v2.engine import Engine
from v2.platform import Simulator
from v2.web import create,account

ORIGIN="http://127.0.0.1:8765"
PASSWORD="fictional-test-only"


class HouseholdTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.e=Engine(Path(tmp.name).resolve()/"web",Simulator())
        with self.e.session() as s:
            s["users"]={"admin":account(PASSWORD,True),"sam":account(PASSWORD,False)}
            self.e.save(s)
        self.app=create(self.e,"practice")
        self.client=self.app.test_client()
        self.headers={"Origin":ORIGIN}

    def post(self,op,**kw):
        return self.client.post("/api",base_url=ORIGIN,json=dict(op=op,**kw),headers=self.headers)

    def login(self,name):
        state,csrf=self.post("login",name=name,password=PASSWORD).get_json()
        self.headers["X-CSRF"]=csrf
        return state["revision"]

    def test_roles_and_session(self):
        self.assertEqual(self.post("state").status_code,401)
        self.assertEqual(self.post("login",name="sam",password="invalid").status_code,401)
        rev=self.login("sam")
        for op in ("plan","user","approve","pause","setup","discover","select","review","reconcile"):
            self.assertEqual(self.post(op,revision=rev).status_code,403)
        self.assertNotIn("history",self.post("state").get_json()[0])
        self.assertEqual(self.post("logout").status_code,200)
        self.assertEqual(self.post("state").status_code,401)

    def test_expiry(self):
        with patch("v2.web.time.monotonic",return_value=0):
            self.login("admin")
        with patch("v2.web.time.monotonic",return_value=3601):
            self.assertEqual(self.post("state").status_code,401)

    def test_csrf_origin(self):
        rev=self.login("admin")
        for h in ({"Origin":ORIGIN},{"Origin":"https://bad"},dict(self.headers,Forwarded="for=bad")):
            self.headers=h
            self.assertEqual(self.post("pause",revision=rev).status_code,403)

    def test_two_clients(self):
        first=self.client
        rev=self.login("sam")
        headers=self.headers.copy()
        self.client=self.app.test_client()
        self.login("admin")
        self.assertEqual(self.post("pause",revision=rev).status_code,200)
        self.client,self.headers=first,headers
        self.assertEqual(self.post("activate",revision=rev,identity="off",confirm=True).status_code,409)

    def test_household_workflow(self):
        rev=self.login("admin")
        response=self.post("setup",revision=rev,zone="America/Chicago",zones=[
            dict(Zone=1,Name="Eaves",Start=1,End=9,Count=9)])
        self.assertEqual(response.status_code,200)
        rev=self.login("sam")
        draft=dict(whole=True,mode=0,speed=80,brightness=255,areas=[
            dict(groups=[],steps=[dict(color="#ff0000",count=3),dict(color="#ffffff",count=3)])])
        self.assertEqual(len(self.post("preview",revision=rev,draft=draft).get_json()["frame"]),9)
        state=self.post("create",revision=rev,name="Candy",draft=draft).get_json()[0]
        identity=state["record"]["identities"]["Candy"]
        draft["mode"]=1
        state=self.post("edit",name="Candy",source="Candy",revision=state["revision"],draft=draft).get_json()[0]
        self.assertEqual(state["record"]["identities"]["Candy"],identity)
        state=self.post("activate",identity=identity,confirm=True,revision=state["revision"]).get_json()[0]
        self.assertEqual(state["playback"]["effect"]["mode"],1)
        rev=self.login("admin")
        self.post("user",name="bob",password=PASSWORD,admin=False,revision=rev)
        rev=self.login("bob")
        self.assertEqual(self.post("delete",revision=rev,source="Candy",name="Candy",confirm="Candy").status_code,403)
        self.assertEqual(self.post("edit",revision=rev,source="Candy",name="Candy",draft=draft).status_code,403)

    def test_browser(self):
        import shutil
        from playwright.sync_api import sync_playwright, expect
        errors=[]
        def handle(route):
            req=route.request
            if not req.url.startswith(ORIGIN+"/"):
                errors.append("network")
                route.abort()
                return
            res=self.client.open(req.url[len(ORIGIN):],base_url=ORIGIN,method=req.method,data=req.post_data,
                headers={k:v for k,v in req.headers.items() if k in ("content-type","origin","x-csrf")})
            if res.status_code>=400 and res.status_code!=401:
                errors.append((req.url,res.status_code))
            route.fulfill(status=res.status_code,headers=dict(res.headers),body=res.data)
            res.close()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("chromium"),
                args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            page=browser.new_page(viewport={"width":360,"height":780},offline=True,service_workers="block")
            page.on("pageerror",lambda err:errors.append(str(err)))
            page.on("dialog",lambda d:d.accept())
            page.route("**/*",handle)
            page.set_default_timeout(5000)
            page.goto(ORIGIN)
            def click(text):
                page.get_by_role("button",name=text,exact=True).click()
            page.get_by_label("Account").fill("admin")
            page.get_by_label("Password").fill(PASSWORD)
            click("Sign in")
            page.get_by_label("Installed bulbs").fill("24")
            page.get_by_label("Zone name").fill("Front")
            page.get_by_label("Bulbs",exact=True).fill("24")
            click("Save layout")
            click("Create")
            page.get_by_label("Preset name").fill("Winter")
            click("Add color")
            expect(page.get_by_text("24 bulbs",exact=False)).to_be_visible()
            click("Save preset")
            click("Edit")
            page.get_by_label("Movement").select_option("1")
            expect(page.get_by_text("Motion sketch only",exact=False)).to_be_visible()
            click("Save Changes")
            click("Activate")
            expect(page.get_by_text("Brightness 128 / 255 · Mode 1")).to_be_visible()
            click("Schedules")
            click("Add window")
            click("Save window")
            expect(page.get_by_role("button",name="Disable",exact=True)).to_be_visible()
            page.set_viewport_size({"width":360,"height":820})
            page.get_by_text("Household location",exact=False).first.click()
            page.get_by_label("Household latitude").fill("41.88")
            page.get_by_label("Household longitude").fill("-87.63")
            click("Save household location")
            expect(page.get_by_text("Household location · configured")).to_be_visible()
            click("Edit")
            page.get_by_label("Start",exact=True).select_option("sunset")
            page.get_by_label("Start timing").select_option("-1")
            page.get_by_label("Start offset in minutes").fill("17")
            page.get_by_label("End",exact=True).select_option("sunrise")
            page.get_by_label("End timing").select_option("1")
            page.get_by_label("End offset in minutes").fill("9")
            click("Save window")
            expect(page.get_by_text("Sunset −17 min – Sunrise +9 min")).to_be_visible()
            expect(page.locator(".window-times")).to_have_count(7)
            click("Edit")
            expect(page.get_by_label("Start offset in minutes")).to_have_value("17")
            page.get_by_label("End",exact=True).select_option(label="Fixed Time")
            click("Save window")
            expect(page.get_by_text("Sunset −17 min – 11:00 PM")).to_be_visible()
            for width in (360,390,768,1280):
                page.set_viewport_size({"width":width,"height":820})
                for name in ("Home","Presets","Create","Schedules","Settings"):
                    click(name)
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"),(width,name))
            self.assertEqual(errors,[])
            browser.close()

    def test_secure_proxy(self):
        import os
        key="test-proxy-"*4
        origin="https://home.invalid"
        with patch.dict(os.environ,{"V2_ORIGIN":origin,"V2_PROXY_KEY":key}):
            c=create(self.e,"practice").test_client()
        body=dict(op="login",name="admin",password=PASSWORD)
        def post(**headers):
            return c.post("/api",base_url=origin,json=body,headers={"Origin":origin,**headers})
        self.assertEqual(post().status_code,403)
        headers={"X-V2-Proxy":key}
        self.assertEqual(post(**headers,**{"X-Forwarded-For":"127.0.0.1"}).status_code,403)
        result=post(**headers)
        self.assertEqual(result.status_code,200)
        for item in ("Secure","HttpOnly","SameSite=Strict","__Host-v2"):
            self.assertIn(item,result.headers["Set-Cookie"])

    def test_family_toggle(self):
        rev=self.login("admin")
        state=self.post("setup",revision=rev,zone="UTC",zones=[
            dict(Zone=1,Name="Entry",Start=1,End=8,Count=8)]).get_json()[0]
        plan=dict(zone="UTC",owner="dashboard",rules=[
            dict(start="16:00",end="18:00",enabled=False,identity="off",days=[0])])
        self.assertEqual(self.post("plan",plan=plan,revision=state["revision"]).status_code,200)
        rev=self.login("sam")
        state=self.post("toggle",index=0,enabled=True,revision=rev).get_json()[0]
        self.assertTrue(state["plan"]["rules"][0]["enabled"])
        state=self.post("activate",zone=0,level=255,color="#ff0000",confirm=True,
                        revision=state["revision"]).get_json()[0]
        self.assertEqual(state["playback"]["effect"]["pixels"][0]["color"],0xff0000)
