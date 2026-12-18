"""App integration tests use no listener, real account, Home Assistant or lighting."""
import io
import json
import os
from pathlib import Path
import re
import shutil
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from werkzeug.test import Client
from werkzeug.wrappers import Response
import center_backup
import trimlight_library as lib
from trimlight_automation import Plans
from ha_home.host import Deployment, migrate
from ha_home.ingress import SUPERVISOR
import test_trimlight_companion as fixtures

ADMIN="a"*32
FAMILY="b"*32
OPTIONS=dict(administrator_ids=[ADMIN],family_ids=[FAMILY],home_address="192.168.22.9",
             home_subnet="192.168.22.0/24",ha_origin="https://192.168.22.9:8123")
BASE="/api/hassio_ingress/"+"s"*48
ORIGIN=OPTIONS["ha_origin"]
HEADERS={"X-Remote-User-Id":ADMIN,"X-Remote-User-Groups":"system-admin",
         "X-Ingress-Path":BASE,"X-Hass-Source":"core.ingress","X-Forwarded-Proto":"https",
         "X-Forwarded-Host":ORIGIN.split("//")[1],"X-Forwarded-For":"192.168.22.31, 172.30.32.1",
         "Origin":ORIGIN}
USER={"X-Remote-User-Id":FAMILY,"X-Remote-User-Groups":"system-users","X-Home":"1"}


class AppTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.folder=self.root/"private"
        self.api=fixtures.Fake()
        self.api.data.update(switchState=2,daily=[dict(enable=True)])
        for guard in (patch.dict(os.environ,dict(TRIMLIGHT_LIVE="1",HOME=str(self.folder),
                                                   USERPROFILE=str(self.folder))),
                      patch("http.client.HTTPSConnection.request",side_effect=AssertionError("No transport")),
                      patch("companion_config.save") ):
            obj=guard.start()
            self.addCleanup(guard.stop)
        self.save=obj
        os.environ.pop("TRIMLIGHT_OFFLINE",None)
        src=self.root/"windows"
        src.mkdir(mode=0o700)
        store=lib.LibraryStore(src/".simulator-data")
        before=store.read()
        document=before["document"]
        for i in range(5):
            document=lib.change(document,"duplicate",dict(name="Variation "+str(i),source="Nebraska"))
        record=lib.snapshot(document,before,"duplicate")
        store.commit(before,record)
        plans=Plans(src/".companion-plans")
        self.plan=dict(zone="America/Chicago",owner="dashboard",rules=[
            dict(days=list(range(7)),start="17:00",end="23:00",enabled=True,
                 priority=i,identity=record["identities"]["Nebraska"]) for i in range(32)])
        plans.save(fixtures.KEY,self.plan,lib.revision(plans.read(fixtures.KEY)))
        self.source=center_backup.collect(src)
        path=self.root/"before.tlbackup"
        center_backup.backup(src,path)
        self.raw=path.read_bytes()
        self.start()

    def start(self):
        self.app=Deployment(self.folder,OPTIONS,api=self.api)
        self.client=Client(self.app,Response)
        self.client.set_cookie("ingress_session","synthetic",domain="192.168.22.9")
        self.csrf=None

    def req(self,path="/",status=200,headers=None,remote=SUPERVISOR,**kw):
        h=dict(HEADERS)
        if self.csrf:
            h["X-CSRF-Token"]=self.csrf
        h.update(headers or {})
        result=self.client.open(path,base_url=ORIGIN,headers=h,environ_overrides={"REMOTE_ADDR":remote},**kw)
        self.assertEqual(result.status_code,status,(path,result.data[:150]))
        return result

    def setup_page(self):
        page=self.req("/manage/").text
        self.csrf=re.search('name="csrf" content="([^"]+)"',page)[1]

    def post(self,path,status=200,headers=None,**data):
        return self.req(path,status,headers,method="POST",json=data)

    def install(self):
        self.setup_page()
        args=dict(method="POST",content_type="application/octet-stream",data=self.raw)
        summary=self.req("/manage/inspect",**args).json
        self.assertEqual([summary[k] for k in ("zones","bulbs","presets","schedules","unmatched")],
                         [18,387,11,32,0])
        self.assertFalse(self.app.root.exists())
        self.req("/manage/restore",409,{"X-Review":"bad"},**args)
        self.req("/manage/restore",headers={"X-Review":summary["digest"]},**args)
        self.req("/manage/restore",409,{"X-Review":summary["digest"]},**args)
        self.start()
        self.setup_page()

    def test_network_role_expiry_and_csrf(self):
        self.req("/manage/",403,remote="192.168.22.10")
        for key,value in (("X-Remote-User-Groups","system-users"),("X-Remote-User-Id","c"*32),
                          ("X-Forwarded-Proto","http"),("X-Forwarded-Host","example.invalid"),
                          ("X-Forwarded-For","192.168.22.3, 10.1.1.1, 172.30.32.1"),
                          ("X-Forwarded-For","192.168.23.5, 172.30.32.1"),("X-Ingress-Path","/../"),
                          ("X-Companion-Gateway","invalid"),("Forwarded","proto=https")):
            self.req("/manage/",403,{key:value})
        self.req("/manage/",403,USER)
        self.setup_page()
        self.post("/manage/pin",403,{"Origin":"https://bad.invalid"})
        self.post("/manage/pin",403,{"X-CSRF-Token":"stale"})
        self.app.gate.clock=lambda:1e12
        self.post("/manage/pin",401)
        self.client.delete_cookie("ingress_session",domain="192.168.22.9")
        self.req("/manage/",403)
        self.assertFalse(self.api.log)

    def test_migration_restart_and_backup(self):
        self.assertRaises(ValueError,migrate,self.raw[:-8],self.app.root)
        self.install()
        self.assertEqual(center_backup.collect(self.app.root),self.source)
        page=self.req().text
        self.assertIn(BASE+"/offline/api/",page)
        self.assertIn(BASE+"/offline/assets/dashboard.js",page)
        self.assertIn("frame-ancestors 'self'",self.req().headers["Content-Security-Policy"])
        self.req("/offline/api/library")
        file=self.root/"export.tlbackup"
        file.write_bytes(self.post("/manage/backup").data)
        if os.name=="posix":
            file.chmod(0o600)
        self.assertEqual(center_backup.read(file),self.source)
        self.assertFalse(self.app.service.armed)
        self.assertFalse(self.api.log)

    def test_single_session_family_pin_and_native_interlock(self):
        self.install()
        self.post("/manage/enroll",client_id="synthetic",client_secret="fixture")
        self.save.assert_called_once()
        self.assertFalse(self.api.log)
        self.post("/manage/enroll",409,client_id="synthetic",client_secret="fixture")
        self.post("/manage/pin",pin="123456")
        ticket=self.post("/manage/discover").json["devices"][0]["ticket"]
        self.post("/manage/approve",ticket=ticket,confirm=True)
        self.start()
        self.app.home.poll()
        self.assertIs(self.app.home.service,self.app.service)
        self.assertIsNone(self.app.service.armed)
        self.setup_page()
        self.req("/",302,USER)
        self.req("/house/",headers=USER).close()
        self.req("/offline/api/library",403,USER)
        self.post("/edge/api/info",403,USER)
        self.post("/house/join",403,USER,pin="999999")
        self.post("/house/join",200,USER,pin="123456")
        # The browser sends the scoped cookie before Supervisor strips the prefix.
        cookie=self.client.get_cookie("tl_ha_family",domain="192.168.22.9",path=BASE+"/house/")
        self.assertTrue(cookie.secure and cookie.http_only)
        self.client.set_cookie(cookie.key,cookie.value,domain=cookie.domain,path="/house/")
        state=self.post("/house/review",200,USER).json
        self.assertTrue(state["timer"])
        self.post("/house/review",401,{"X-Home":"1"})
        live=self.post("/edge/api/status",session=self.app.service.session).json
        self.assertEqual(live["plan"],self.plan)
        self.post("/edge/api/arm",409,confirm=True,**{k:live[k] for k in (
            "session","revision","state","planRevision")})
        self.assertFalse(self.app.service.armed)
        self.assertEqual(self.api.data["daily"],[dict(enable=True)])
        self.assertFalse(self.api.writes)
        self.req("/health")
        self.req("/health",503,remote="192.168.22.5")


class Packaging(unittest.TestCase):
    def test_ingress_dashboard_browser(self):
        from playwright.sync_api import sync_playwright,expect
        browser_env=os.environ.copy()
        test=AppTests("test_migration_restart_and_backup")
        test.setUp()
        self.addCleanup(test.doCleanups)
        test.install()
        test.post("/manage/pin",pin="123456")
        test.start()
        errors=[]
        prefix=ORIGIN+BASE
        def intercept(route):
            req=route.request
            if not req.url.startswith(prefix+"/"):
                errors.append("Request outside Ingress")
                route.abort()
                return
            headers=dict(HEADERS)
            headers.pop("Origin")
            for name in ("x-csrf-token","x-home","content-type","origin"):
                if name in req.headers:
                    headers[name]=req.headers[name]
            response=test.client.open(req.url[len(prefix):],method=req.method,base_url=ORIGIN,
                        headers=headers,data=req.post_data_buffer,environ_overrides={"REMOTE_ADDR":SUPERVISOR})
            if response.status_code>=400:
                errors.append((req.url[len(prefix):],response.status_code))
            route.fulfill(status=response.status_code,headers=dict(response.headers),body=response.data)
            response.close()
        for key in ("HOME","USERPROFILE"):
            if key in browser_env:
                os.environ[key]=browser_env[key]
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("chromium"),
                args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            try:
                ctx=browser.new_context(offline=True,service_workers="block",viewport={"width":390,"height":844})
                ctx.route("**/*",intercept)
                page=ctx.new_page()
                page.set_default_timeout(5500)
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto(prefix+"/")
                page.click('nav a[href="#designs"]')
                expect(page.locator("#cc-cards article")).to_have_count(11)
                page.get_by_text("Home Assistant setup",exact=True).click()
                expect(page.locator("#backup")).to_be_visible()
                page.goto(prefix+"/house/")
                expect(page.locator("#pin")).to_be_visible()
                self.assertEqual(errors,[])
                self.assertFalse(test.api.log)
            finally:
                browser.close()

    def test_private_arm_bundle(self):
        import build_ha
        config=json.loads((build_ha.ROOT/"ha_home/config.yaml").read_text())
        self.assertEqual(config["arch"],["aarch64"])
        self.assertTrue(config["ingress"])
        self.assertFalse(any(config.get(k) for k in ("ports","host_network","hassio_api","homeassistant_api","privileged","map")))
        def files(raw):
            with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
                return {m.name:archive.extractfile(m).read() for m in archive}
        self.assertEqual(files(build_ha.bundle()),files(build_ha.BUNDLE.read_bytes()))
