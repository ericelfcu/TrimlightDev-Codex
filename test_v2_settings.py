"""Independent role, persistence and browser protections for private household settings."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import trimlight_library as lib
from v2.engine import Engine
from v2.platform import Simulator
from v2.web import account, create

ORIGIN="http://127.0.0.1:8765"
PASSWORD="synthetic passphrase"
# Synthetic 8 by 6 blank canvas encoded by Chromium.
JPEG="data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUEBAUEAwUFBAUGBgUGCA4JCAcHCBEMDQoOFBEVFBMRExMWGB8bFhceFxMTGyUcHiAhIyMjFRomKSYiKR8iIyL/2wBDAQYGBggHCBAJCRAiFhMWIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiIiL/wAARCAAGAAgDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAj/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFAEBAAAAAAAAAAAAAAAAAAAAAP/EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAMAwEAAhEDEQA/AIyAB//Z"
LAYOUT=[dict(Zone=1,Name="Entry",Start=1,End=8,Count=8)]


class SettingsTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()/"v2"
        self.e=Engine(self.root,Simulator())
        with self.e.session() as s:
            s["users"]={"admin":account(PASSWORD,True),"sam":account(PASSWORD,False)}
            self.e.save(s)
        self.connect()
        self.ok("setup",zones=LAYOUT,zone="UTC")

    def connect(self):
        self.client=create(self.e,"practice").test_client()
        self.rev=0
        self.headers={"Origin":ORIGIN}
        self.login("admin")

    def login(self,name,password=PASSWORD):
        return self.ok("login",name=name,password=password)

    def post(self,op,**items):
        return self.client.post("/api",base_url=ORIGIN,headers=self.headers,json=dict(op=op,revision=self.rev,**items))

    def ok(self,op,**items):
        reply=self.post(op,**items)
        self.assertEqual(reply.status_code,200,reply.get_json())
        value=reply.get_json()
        if isinstance(value,list):
            state,self.headers["X-CSRF"]=value
            self.rev=state["revision"]
            return state
        return value

    def test_family_permissions_preferences(self):
        family=self.login("sam")
        self.assertNotIn("members",family)
        for action in ("shortcut","areas","reset","role","enable","photo","removePhoto","removeShortcut"):
            self.assertEqual(self.post("settings."+action,name="admin",confirm=True).status_code,403)
        self.assertEqual(self.post("settings.preferences",brightness=-1).status_code,400)
        colors=["#ff0011","#000000"]
        saved=self.ok("settings.preferences",theme="light",brightness=130,colors=colors)
        self.assertEqual(saved["preferences"]["colors"],colors)
        self.assertEqual(self.login("admin")["preferences"]["theme"],"system")
        self.e=Engine(self.root,Simulator())
        self.connect()
        self.assertEqual(self.login("sam")["preferences"],saved["preferences"])

    def test_self_password_revocation(self):
        self.login("sam")
        self.assertEqual(self.post("settings.password",current="wrong",password=PASSWORD).status_code,403)
        new=PASSWORD+" revised"
        self.ok("settings.password",current=PASSWORD,password=new)
        self.assertEqual(self.post("state").status_code,401)
        self.assertEqual(self.post("login",name="sam",password=PASSWORD).status_code,401)
        self.assertFalse(self.login("sam",new)["admin"])

    def test_administrator_resets(self):
        old=self.client
        self.login("sam")
        self.connect()
        self.ok("settings.reset",name="sam",password=PASSWORD+" 2",confirm=True)
        self.assertEqual(old.post("/api",base_url=ORIGIN,headers=self.headers,json={"op":"state"}).status_code,401)
        self.ok("disable",name="sam")
        self.assertEqual(self.post("login",name="sam",password=PASSWORD+" 2").status_code,401)
        self.ok("settings.enable",name="sam",confirm=True)
        self.assertEqual(self.post("settings.role",name="admin",admin=False,confirm=True).status_code,403)
        self.ok("settings.role",name="sam",admin=True,confirm=True)
        self.assertTrue(self.login("sam",PASSWORD+" 2")["admin"])

    def test_host_photos_shared_backed_up(self):
        item=dict(name="North",image=JPEG,points=[[[0,0],[10000,10000]]])
        for data in (dict(item,image="data:image/svg+xml;base64,AAAA"),
                     dict(item,points=[[[500,500]]]),
                     dict(item,image="https://invalid.example"),
                     dict(item,points=[[[10001,1],[0,0]]])):
            self.assertEqual(self.post("settings.photo",photo=data).status_code,400)
        self.ok("settings.photo",photo=item)
        self.ok("settings.photo",photo=dict(item,name="South"))
        archive=self.ok("backup")
        self.ok("verify",id=archive["id"])
        self.ok("recover",id=archive["id"],confirm=True)
        self.e=Engine(self.root,Simulator())
        self.connect()
        family=self.login("sam")
        self.assertEqual(family["photos"],[item,dict(item,name="South")])
        self.assertNotIn("backups", family)
        self.assertNotIn("members", family)

    def test_split_merge_and_boundary_review(self):
        self.ok("settings.shortcut",name="Front",groups=[0])
        original=lib.initial_groups(LAYOUT)
        groups=[dict(original[0],ranges=[[1,4]]),dict(original[0],ranges=[[5,8]],name="Entry B")]
        impact=self.ok("settings.areas",groups=groups)
        self.assertEqual(impact["after"],2)
        self.assertEqual(self.ok("state")["record"]["document"]["groups"],original)
        result=self.ok("settings.areas",groups=groups,confirm=True)
        self.assertEqual(result["shortcuts"][0]["groups"],[0,1])
        groups[0]["ranges"]=[[1,5]]
        self.assertEqual(self.post("settings.areas",groups=groups,confirm=True).status_code,400)
        groups[1]["ranges"]=[[6,8]]
        self.ok("settings.areas",groups=groups,confirm=True)
        merged=self.ok("settings.areas",groups=original,confirm=True)
        self.assertEqual(merged["shortcuts"][0]["groups"],[0])
        self.assertEqual(merged["record"]["document"]["zones"],LAYOUT)

    def test_split_cannot_rephase_a_pattern(self):
        draft=dict(whole=False,mode=0,speed=10,brightness=255,areas=[dict(groups=[0],steps=[
            dict(color="#ff0000",count=1),dict(color="#00ff00",count=1)])])
        self.ok("create",name="Test",draft=draft)
        z=lib.initial_groups(LAYOUT)[0]
        split=[dict(z,ranges=[[1,3]]),dict(z,ranges=[[4,8]],name="B")]
        self.assertEqual(self.post("settings.areas",groups=split,confirm=True).status_code,400)
        split[0]["ranges"]=[[1,4]]
        split[1]["ranges"]=[[5,8]]
        saved=self.ok("settings.areas",groups=split,confirm=True)
        self.assertEqual(next(iter(saved["designs"].values()))["areas"][0]["groups"],[0,1])

    def test_phone_maps_photo_and_recovers_a_copy(self):
        import shutil
        from base64 import b64decode
        from playwright.sync_api import sync_playwright, expect
        failures=[]
        client=create(self.e,"practice").test_client()

        def route_request(route):
            req=route.request
            if not req.url.startswith(ORIGIN+"/"):
                failures.append("unexpected network request")
                route.abort()
                return
            if req.post_data and "settings.photo" in req.post_data:print("BODY",req.post_data[:600])
            res=client.open(req.url[len(ORIGIN):],base_url=ORIGIN,method=req.method,data=req.post_data,
                headers={k:v for k,v in req.headers.items() if k in ("content-type","origin","x-csrf")})
            if res.status_code>=400 and res.status_code!=401:
                failures.append((req.url,res.status_code))
            route.fulfill(status=res.status_code,headers=dict(res.headers),body=res.data)
            res.close()

        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("chromium"),
                args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            page=browser.new_page(viewport={"width":360,"height":780},offline=True,service_workers="block")
            page.route("**/*",route_request)
            page.on("pageerror",lambda err:failures.append(str(err)))
            page.on("dialog",lambda d:d.accept())
            page.set_default_timeout(5000)
            page.goto(ORIGIN)
            def click(text):
                page.get_by_role("button",name=text,exact=True).click()
            page.get_by_label("Account").fill("admin")
            page.get_by_label("Password").fill(PASSWORD)
            click("Sign in")
            click("Settings")
            page.get_by_text("House photographs",exact=True).click()
            page.get_by_label("New photograph").set_input_files(
                dict(name="test.jpg",mimeType="image/jpeg",buffer=b64decode(JPEG.split(",")[1])))
            click("Map new photograph")
            page.get_by_label("View name").fill("Front view")
            canvas=page.locator("canvas")
            canvas.click(position={"x":10,"y":10})
            canvas.click(position={"x":100,"y":30})
            click("Save photograph and paths")
            page.wait_for_timeout(300)
            print("DEBUG",failures,page.locator("#error").inner_text())
            expect(page.get_by_role("button",name="Front view",exact=True)).to_be_visible(timeout=500)
            page.get_by_text("Backups and recovery",exact=True).click()
            click("Create backup")
            expect(page.get_by_text("Verified private backup",exact=False)).to_be_visible()
            click("Recover test copy")
            expect(page.get_by_text("Recovered and checked",exact=False)).to_be_visible()
            page.get_by_text("Recent activity",exact=True).click()
            page.get_by_label("Search activity").fill("photo")
            expect(page.locator("ol li").filter(has_text="photo")).to_have_count(1)
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            self.assertEqual(failures,[])
            browser.close()
