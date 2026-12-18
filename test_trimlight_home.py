"""Isolated virtual LAN, fake account and private synthetic household."""
from contextlib import nullcontext
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import center_backup
import family_host as host
import test_trimlight_companion as fixtures
import trimlight_library as lib
from trimlight_companion import create_companion
from trimlight_edge import EdgeError, fingerprint
from trimlight_home import Household, VoiceAdapter, family_app, network, pin_digest

IP = "192.168.73.10"
ORIGIN = "http://"+IP+":5088"
PEER = "192.168.73.12"
CONFIG = dict(enabled=True,host=IP,range="192.168.73.0/24",salt="ab"*16,digest="")
HEADERS = {"Origin":ORIGIN,"X-Home":"1"}


class HomeTests(unittest.TestCase):
    def test_https_only_has_no_household_listener_or_announcement(self):
        from trimlight_mobile import MobileAccess
        self.service.mobile=MobileAccess(IP,[PEER],"x"*40)
        server=Mock()
        config={key:CONFIG[key] for key in ("host","range")}
        with patch.dict(sys.modules,{"waitress":server}),patch("threading.Thread",
                return_value=Mock(is_alive=Mock(return_value=False))),patch("builtins.print"), \
                patch.object(host,"gateway",return_value=nullcontext()), \
                patch.object(host.lan,"matches",return_value=True), \
                patch.object(host.lan,"advertise") as announce:
            host.serve(self.admin,config,"trusted-caddy")
            announce.assert_not_called()
            self.assertEqual(server.create_server.call_count,1)
            self.assertEqual(server.create_server.call_args.kwargs["host"],"127.0.0.1")
            self.assertIsNone(self.service.family_url)
            self.assertFalse(self.api.writes)

    def test_unified_admin_and_household(self):
        from trimlight_mobile import MobileAccess
        access=MobileAccess(IP,[PEER],"x"*40)
        self.service.mobile=access
        server=Mock()
        with patch.dict(sys.modules,{"waitress":server}),patch("threading.Thread",return_value=Mock(is_alive=Mock(return_value=False))),patch("builtins.print"), \
                patch.object(host,"gateway",return_value=nullcontext()) as gateway, \
                patch.object(host.lan,"matches",return_value=True) as matches, \
                patch.object(host.lan,"show_pairing",return_value=None), \
                patch.object(host.lan,"advertise",return_value=nullcontext()):
            host.serve(self.admin,CONFIG,"trusted-caddy")
            gateway.assert_called_once_with(access,"trusted-caddy")
            self.assertIs(server.create_server.call_args_list[0].args[0],self.admin)
            self.assertEqual(self.service.family_url,ORIGIN+"/")
            matches.return_value=False
            self.assertFalse(access.network_guard(force=True))
            matches.return_value=True
            with self.assertRaises(SystemExit):
                host.serve(self.admin,dict(CONFIG,host="192.168.73.190"),"trusted-caddy")
            self.assertEqual(server.create_server.call_count,2)
        self.assertFalse(self.api.writes)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.store = lib.LibraryStore(self.root/".simulator-data")
        self.api = fixtures.Fake()
        self.api.data.update(switchState=2,daily=[dict(enable=True)])
        for guard in (patch("http.client.HTTPSConnection.request", side_effect=AssertionError("no transport")),
                      patch("trimlight_edge.credentials", side_effect=AssertionError("no keys")),
                      patch.dict(os.environ,dict(fixtures.ENV,TRIMLIGHT_HOME_DATA=str(self.root)))):
            guard.start()
            self.addCleanup(guard.stop)
        os.environ.pop("TRIMLIGHT_OFFLINE",None)
        doc = host.new_house([("Terrace",8),("Steps",5)], "Summer", "#abcdef")
        old = self.store.read()
        self.store.commit(old,lib.snapshot(doc, old,"import"))
        os.environ["TRIMLIGHT_EDGE_PINS"] = fixtures.KEY+":"+lib.revision(doc["zones"])
        self.trusted=Mock(return_value=True)
        self.clock = 0
        self.start()

    def start(self, config=CONFIG):
        self.admin=create_companion(api=self.api,pause=lambda _:None,center=True)
        self.service=self.admin.extensions["companion"]
        self.home=Household(self.service)
        self.app=family_app(self.home,config,now=lambda:self.clock,trusted=self.trusted)
        self.client=self.app.test_client()

    def post(self,path,body=None,status=200,*,headers=HEADERS,peer=PEER,client=None):
        r=(client or self.client).post("/"+path,base_url=ORIGIN,json=body or {},
            headers=headers,environ_overrides={"REMOTE_ADDR":peer})
        self.assertEqual(r.status_code,status,r.text[:180])
        return r.get_json(silent=True)

    def join(self):
        self.post("join",{"pin":""})
        return self.post("review")

    def test_lan_boundaries(self):
        for addr,block in [("0.0.0.0","0.0.0.0/0"),(IP,"192.168.0.0/16"),
                           ("100.64.2.2","100.64.2.0/24"),(IP,"192.168.74.0/24"),
                           ("8.8.8.8","8.8.8.0/24")]:
            with self.assertRaises(ValueError):
                network(addr,block)
        for headers in ({},{"Origin":ORIGIN},dict(HEADERS,Origin="null"),
                dict(HEADERS,Host="evil.example"),dict(HEADERS,Origin="https://other.example"),
                {**HEADERS,"Sec-Fetch-Site":"cross-site"}):
            self.post("join",{"pin":""},403,headers=headers)
        self.post("join",{"pin":""},403,peer="192.168.75.1",headers=dict(HEADERS,**{"X-Forwarded-For":PEER}))
        self.post("review",status=401)
        data=self.join()
        for secret in (fixtures.KEY,fixtures.TOKEN,"mock-device","session","layout","planRevision","generation"):
            self.assertNotIn(secret,json.dumps(data))
        for path in ("edge/api/save","offline/api/library/delete","offline/api/library/house","mobile/login"):
            self.post(path,status=404)
        for action in ("save","forget","resume","arm","delete","import","connect","restore","native"):
            self.post("do",dict(action=action,ticket=self.post("review")["ticket"],confirm=True),409)
        self.post("review",peer="192.168.73.50",status=401)
        self.post("leave")
        self.post("review",status=401)
        self.assertFalse(self.api.writes)

    def test_network_changed_after_open(self):
        state=self.join()
        self.trusted.side_effect=lambda force=False: not force
        self.post("do",dict(ticket=state["ticket"],action="on",confirm=True),403)
        self.assertFalse(self.api.writes)
        self.trusted.side_effect=None
        self.trusted.return_value=False
        self.post("review",status=403)

    def test_code_and_expiration(self):
        self.start(dict(CONFIG,digest=pin_digest("456789",CONFIG["salt"])))
        self.post("join",{"pin":"654321"},403)
        self.post("join",{"pin":"456789"})
        self.clock=1800
        self.post("review",status=401)
        for _ in range(6):
            self.post("join",{"pin":"bad"},403)
        self.post("join",{"pin":"456789"},429)
        self.assertFalse(self.api.log)

    def test_auto_recovery_and_disconnect(self):
        self.api.online=False
        self.home.poll()
        self.assertEqual(self.home.state,"Offline")
        self.api.online=True
        self.home.poll()
        self.assertEqual(self.home.state,"Connected")
        self.api.missing=True
        self.home.poll()
        self.assertIsNone(self.home.latest)
        self.api.missing=False
        self.home.poll()
        self.assertEqual(self.home.state,"Connected")
        self.service.manual_disconnect=True
        self.service.edge.selected=None
        self.home.poll()
        self.assertIsNone(self.home.latest)
        self.assertFalse(self.service.armed)
        self.assertFalse(self.api.writes)

    def test_unapproved_or_ambiguous(self):
        original=self.service.edge.pins.copy()
        self.service.edge.pins[fixtures.KEY]="b"*64
        self.home.poll()
        self.assertIsNone(self.service.edge.selected)
        self.assertFalse(self.api.log)
        other=fingerprint("other")
        self.service.edge.pins={**original,other:original[fixtures.KEY]}
        with patch.object(self.api,"discover",return_value={other:{},fixtures.KEY:{}}):
            self.home.poll()
        self.assertIsNone(self.service.edge.selected)
        os.environ["TRIMLIGHT_OFFLINE"]="0"
        self.home.poll()
        self.assertIsNone(self.home.latest)
        self.assertFalse(self.api.log)

    def test_conflict_and_retry(self):
        first=self.join()
        second=self.app.test_client()
        self.post("join",dict(pin=""),client=second)
        request=dict(action="on",confirm=True,ticket=self.post("review",client=second)["ticket"])
        self.post("do",dict(action="off",ticket=first["ticket"],confirm=True))
        writes=self.api.writes
        self.post("do",request,409,client=second)
        self.assertEqual(writes,self.api.writes)
        ticket=self.post("review")["ticket"]
        with patch.object(self.api,"mode",side_effect=EdgeError("ambiguous")) as mode:
            op=dict(action="on",ticket=ticket,confirm=True)
            self.post("do",op,409)
            self.post("do",op,409)
            self.assertEqual(mode.call_count,1)
        self.assertTrue(self.post("review")["locked"])

    def test_voice_bridge(self):
        uid=self.store.read()["identities"]["Summer"]
        bridge=VoiceAdapter(self.home,{"summer lights":uid})
        original=deepcopy(self.api.data["daily"])
        bridge.directive("on")
        bridge.directive("preset","summer lights")
        bridge.directive("brightness",50)
        self.assertEqual(self.api.data["currentEffect"]["brightness"],128)
        bridge.directive("off")
        bridge.directive("automatic")
        self.assertEqual(self.api.data["switchState"],2)
        self.assertEqual(self.api.data["daily"],original)
        writes=self.api.writes
        for name,value in (("delete",None),("brightness",101),("preset","not mapped")):
            with self.assertRaises((ValueError,KeyError)):
                bridge.directive(name,value)
        self.assertEqual(writes,self.api.writes)

    def test_wizard_migration_and_restart(self):
        folder=self.root/"config"
        for guard in (patch.object(host.lan,"profiles",return_value=[
                dict(host=IP,range=CONFIG["range"],profile="c"*64,label="My home",adapter="Wi-Fi")]),
                      patch.object(host.lan,"firewall")):
            guard.start()
            self.addCleanup(guard.stop)
        other=self.root/"fresh"
        other.mkdir(mode=0o700)
        os.environ["TRIMLIGHT_HOME_DATA"]=str(other)
        answers=["","Atrium","16","Hall","4","Garden","12","","Sky","Blue","SAVE",
                 "y","n","DISCOVER","1","APPROVE","y","1","y"]
        with patch("builtins.input",side_effect=answers),patch.object(host,"getpass",return_value=""), \
                patch("builtins.print"),patch.object(host,"EdgeAPI",return_value=self.api):
            host.wizard(folder,host.center.DEFAULT)
        settings=host.center.load(folder)
        self.assertEqual(host.configuration(folder)["host"],IP)
        os.environ["TRIMLIGHT_EDGE_PINS"]=settings["pins"][0]
        self.start()
        self.assertEqual(self.join()["areas"],["Atrium","Hall","Garden"])
        self.assertEqual(self.service.adapter().zones[-1]["End"],32)
        file=self.root/"cold.tlbackup"
        center_backup.backup(other,file)
        target=self.root/"updated"
        center_backup.restore(file,target)
        os.environ["TRIMLIGHT_HOME_DATA"]=str(target)
        self.start()
        self.assertEqual([p["name"] for p in self.join()["designs"]],["Sky"])
        self.assertFalse(self.service.armed)
        self.assertFalse(self.api.writes)
        with patch("builtins.input",return_value="OFF"),patch("builtins.print"):
            host.wizard(folder,settings)
        with self.assertRaises(SystemExit):
            host.configuration(folder)

    def test_only_explicit_interfaces(self):
        server=Mock()
        with patch.dict(sys.modules,{"waitress": server}),patch("threading.Thread",return_value=Mock(is_alive=Mock(return_value=False))),patch("builtins.print"), \
                patch.object(host.lan,"matches",return_value=True),patch.object(host.lan,"show_pairing",return_value=None), \
                patch.object(host.lan,"advertise",return_value=nullcontext()):
            host.serve(self.admin,CONFIG)
        self.assertEqual([(c.kwargs["host"],c.kwargs["port"]) for c in server.create_server.call_args_list],
                         [("127.0.0.1",5003),(IP,5088)])
        self.assertFalse(self.api.writes)

    def test_native_areas_and_external_changes(self):
        review=self.join()
        self.assertEqual(review["saved"],[dict(name="Native",number=7,preview=True)])
        frame=self.post("do",dict(ticket=review["ticket"],action="preview_saved",number=7))
        self.assertEqual(frame["frame"],[0x123456]*13)
        self.assertFalse(self.api.writes)
        def send(action,**fields):
            ticket=self.post("review")["ticket"]
            self.post("do",dict(action=action,ticket=ticket,confirm=True,**fields))
        send("saved",number=7)
        self.assertIn(("view",7),self.api.writes)
        send("areas",rows=[1],color="#ff0000")
        self.assertEqual(fixtures.static_frame(self.api.data["currentEffect"],13),
                         [0xff0000]*8+[0x123456]*5)
        ticket=self.post("review")["ticket"]
        self.api.data["daily"].append(dict(enable=True))
        before=self.api.writes
        self.post("do",dict(ticket=ticket,action="off",confirm=True),409)
        self.assertEqual(self.api.writes,before)
        self.assertTrue(self.post("review")["locked"])

    def test_no_confirmation_or_admin_escalation(self):
        review=self.join()
        original=self.store.read()
        for fields in (dict(action="off"),dict(action="on",confirm=1),
                       dict(action="preset",name="Summer",confirm=True,identity="forged"),
                       dict(action="create",name="Summer",colors=["Blue"]),
                       dict(action="create",name="New",colors=["Red"],Targets=[[1,4]]),
                       dict(action="create",name="Bad",colors=["not a color"]),
                       dict(action="areas",rows=[1,1],color="Red",confirm=True)):
            self.post("do",dict(ticket=review["ticket"],**fields),409)
            review=self.post("review")
        self.assertEqual(self.store.read(),original)
        self.assertFalse(self.api.writes)

    def test_preset_changes_in_other_session(self):
        review=self.join()
        other=self.app.test_client()
        self.post("join",dict(pin=""),client=other)
        concurrent=self.post("review",client=other)
        self.post("do",dict(action="create",ticket=review["ticket"],name="Reef",colors=["Blue"]))
        self.post("do",dict(action="create",ticket=concurrent["ticket"],name="Other",colors=["Red"]),
                  409,client=other)
        self.assertEqual(set(self.store.read()["document"]["presets"]),{"Summer","Reef"})
        self.assertFalse(self.api.writes)

    def test_manual_ownership_and_voice_restrictions(self):
        sim=self.service.adapter()
        before=self.store.read()
        raw=dict(Colors=["White"],Targets=[[1,4]],Mode=1)
        doc=lib.change(before["document"],"create",dict(name="Experiment",preset=raw))
        self.store.commit(before,lib.snapshot(doc,before,"create"))
        self.start()
        uid=self.store.read()["identities"]["Experiment"]
        rule=dict(identity=sim.record["identities"]["Summer"],days=[5],start="21:00",end="02:00",enabled=True)
        plans=self.service.plans
        plans.save(fixtures.KEY,dict(owner="dashboard",zone="Europe/London",rules=[rule]),
                   lib.revision(plans.read(fixtures.KEY)))
        state=self.join()
        self.assertFalse(state["automatic"])
        self.assertEqual(state["windows"][0]["name"],"Summer")
        self.assertFalse(next(i for i in state["designs"] if i["name"]=="Experiment")["playable"])
        adapter=VoiceAdapter(self.home,dict(wave=uid))
        for action,arg in (("automatic",None),("preset","wave")):
            with self.assertRaises(ValueError):
                adapter.directive(action,arg)
        self.assertFalse(self.api.writes)

    def test_local_alias_and_origin_binding(self):
        self.start(dict(CONFIG,alias="porch.local"))
        for origin,status in (("http://porch.local:5088",200),(ORIGIN,403)):
            reply=self.client.post("/join",json={"pin":""},base_url="http://porch.local:5088",
                headers={"X-Home":"1","Origin":origin},environ_overrides={"REMOTE_ADDR":PEER})
            self.assertEqual(reply.status_code,status)
        with self.assertRaises(ValueError):
            self.start(dict(CONFIG,alias="public.example"))
        self.assertFalse(self.api.log)

    def test_distribution_has_only_application_assets(self):
        import build_home
        from zipfile import ZipFile
        path=self.root/"release.zip"
        build_home.build(path)
        with ZipFile(path) as archive:
            self.assertIsNone(archive.testzip())
            files={name.split("/",1)[1] for name in archive.namelist()}
            self.assertEqual(files,set(build_home.FILES))
            self.assertIn("family/home.js",files)
            self.assertIn("trimlight-home.service",files)
            self.assertEqual([name for name in files if name.endswith(".json")],
                             ["trimlight-web/data/animations.json"])
            for name in files:
                self.assertFalse(name.startswith(".") or name.endswith(".tlbackup"))
        with self.assertRaises(FileExistsError):
            build_home.build(path)

    def test_manual_launcher_remembers_only_verified_existing_folder(self):
        import portable_home as launcher
        folder=self.root/"private"
        settings=dict(pins=[os.environ["TRIMLIGHT_EDGE_PINS"]])
        original=self.store.read()
        with patch("builtins.input",return_value="START"):
            self.assertEqual(launcher.existing(folder,settings),self.root)
        del os.environ["TRIMLIGHT_HOME_DATA"]
        with patch("builtins.input",side_effect=AssertionError("unexpected prompt")):
            self.assertEqual(launcher.existing(folder,settings),self.root)
        with self.assertRaisesRegex(SystemExit,"approval"):
            launcher.existing(folder,dict(pins=[]))
        os.environ["TRIMLIGHT_HOME_DATA"]=str(folder)
        with self.assertRaisesRegex(SystemExit,"differs"):
            launcher.existing(folder,settings)
        with self.assertRaisesRegex(SystemExit,"No saved"):
            launcher.existing(self.root/"other",settings)
        self.assertFalse((folder/".simulator-data").exists())
        self.assertEqual(self.store.read(),original)
        self.assertFalse(self.api.log)

    def test_preview_ticket_no_extension_or_retarget(self):
        with patch("trimlight_home.time.monotonic",return_value=10):
            first=self.join()
        with patch("trimlight_home.time.monotonic",return_value=95):
            frame=self.post("do",dict(action="preview",ticket=first["ticket"],name="Summer"))
        with patch("trimlight_home.time.monotonic",return_value=101):
            result=self.post("do",dict(action="preset",name="Summer",ticket=frame["ticket"],confirm=True),409)
        self.assertIn("expired",result["message"])
        state=self.post("review")
        frame=self.post("do",dict(action="preview_saved",ticket=state["ticket"],number=7))
        self.api.data["effects"][0]["name"]="Replacement"
        result=self.post("do",dict(action="saved",ticket=frame["ticket"],number=7,confirm=True),409)
        self.assertIn("ACT-01",result["message"])
        self.assertFalse(self.api.writes)

    def test_phone_pin_manual_preview_and_failure(self):
        from playwright.sync_api import sync_playwright,expect
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread

        # WebKit route.fulfill can omit Set-Cookie. Exercise actual HTTP cookie
        # handling on an ephemeral loopback port, with a synthetic LAN peer.
        class PhoneFixture(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass

            def do_GET(self):
                headers={k:v for k,v in self.headers.items() if k.lower() in (
                    "origin","content-type","x-home","cookie","sec-fetch-site")}
                body=self.rfile.read(int(self.headers.get("Content-Length","0")))
                with client.open(self.path,method=self.command,base_url=origin,
                        environ_overrides={"REMOTE_ADDR":PEER},headers=headers,data=body) as reply:
                    self.send_response(reply.status_code)
                    for k,v in reply.headers:
                        self.send_header(k,v)
                    self.end_headers()
                    self.wfile.write(reply.data)

            do_POST=do_GET

        server=ThreadingHTTPServer(("127.0.0.1",0),PhoneFixture)
        self.addCleanup(server.server_close)
        authority="127.0.0.1:"+str(server.server_port)
        origin="http://"+authority
        with patch("trimlight_home.hostnames",return_value={authority}):
            self.start(dict(CONFIG,digest=pin_digest("456789",CONFIG["salt"])))
        self.api.data["switchState"]=0
        baseline=self.api.data.pop("currentEffect")
        self.service.edge.pause=lambda _:self.api.data.setdefault("currentEffect",baseline)
        client=self.app.test_client(use_cookies=False)
        Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        errors=[]
        def intercept(route):
            if route.request.url.startswith(origin+"/"):
                route.continue_()
            else:
                errors.append("Unexpected network")
                route.abort()
        with sync_playwright() as pw:
            safari=os.environ.get("TRIMLIGHT_WEBKIT")=="1"
            browser=pw.webkit.launch() if safari else pw.chromium.launch(executable_path=shutil.which("chromium"))
            try:
                device=pw.devices["iPhone 13" if safari else "Pixel 5"]
                ctx=browser.new_context(**device,service_workers="block")
                ctx.route("**/*",intercept)
                p=ctx.new_page()
                p.on("pageerror",lambda e:errors.append(str(e)))
                p.set_default_timeout(6000)
                p.goto(origin+"/")
                p.fill("#pin","456789")
                p.tap("#join button")
                expect(p.locator("#details")).to_contain_text("Lights on first")
                expect(p.locator("#favorites [data-light]")).to_be_disabled()
                p.on("dialog",lambda d:d.accept())
                p.tap("#on")
                expect(p.locator("#favorites [data-light]")).to_be_enabled()
                p.tap("#favorites [data-preview]")
                expect(p.locator("#activate")).to_be_enabled()
                self.assertEqual(self.api.writes,[("mode",1)])
                p.tap("#activate")
                expect(p.locator("#state")).to_have_text("Summer")
                self.assertEqual([w[0] for w in self.api.writes],["mode","preview"])
                p.tap("#off")
                expect(p.locator("#state")).to_have_text("Lights off")
                with patch.object(self.api,"mode",side_effect=EdgeError("private-detail")) as mode:
                    p.tap("#on")
                    expect(p.locator("#notice")).to_contain_text("ACT-02")
                    expect(p.locator("#notice")).not_to_contain_text("private-detail")
                    p.tap("#refresh")
                    expect(p.locator("#details")).to_contain_text("Playback recovery")
                    expect(p.locator("#on")).to_be_disabled()
                    mode.assert_called_once()
                self.assertEqual(self.api.data["daily"],[dict(enable=True)])
                self.assertFalse(errors)
            finally:
                browser.close()

    def test_phone(self):
        from playwright.sync_api import sync_playwright,expect
        failures=[]
        def intercept(route):
            req=route.request
            if not req.url.startswith(ORIGIN+"/"):
                failures.append("Unexpected network")
                route.abort()
                return
            headers={k:v for k,v in req.headers.items() if k in ("origin","content-type","x-home")}
            r=self.client.open(req.url[len(ORIGIN):],method=req.method,base_url=ORIGIN,
                environ_overrides={"REMOTE_ADDR":PEER},headers=headers,data=req.post_data)
            if r.status_code>=400:
                failures.append((req.url,r.status_code))
            route.fulfill(status=r.status_code,headers=dict(r.headers),body=r.data)
            r.close()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("chromium"),
                args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            try:
                ctx=browser.new_context(offline=True,service_workers="block",has_touch=True,
                                         viewport={"width":360,"height":800})
                ctx.route("**/*",intercept)
                p=ctx.new_page()
                p.set_default_timeout(5000)
                p.on("pageerror",lambda e:failures.append(str(e)))
                p.goto(ORIGIN+"/")
                for width,height in [(360,800),(390,844),(430,932)]:
                    p.set_viewport_size(dict(width=width,height=height))
                    p.tap("#shortcut summary")
                    expect(p.locator("#shortcut")).to_contain_text("Android · Chrome")
                    expect(p.locator("#shortcut")).to_contain_text("iPhone · Safari")
                    expect(p.locator("#shortcut h2").last).to_be_visible()
                    self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),width)
                    p.tap("#shortcut summary")
                p.tap("#join button")
                expect(p.locator("#status")).to_have_text("Connected")
                for width in (320,390,768,1200):
                    p.set_viewport_size(dict(width=width,height=800))
                    self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),width)
                p.set_viewport_size(dict(width=360,height=800))
                p.tap("#favorites [data-preview]")
                expect(p.locator("#sample")).to_be_visible()
                p.tap("#close")
                self.assertFalse(self.api.writes)
                p.once("dialog",lambda d:d.dismiss())
                p.tap("#favorites [data-light]")
                self.assertFalse(self.api.writes)
                p.on("dialog",lambda d:d.accept())
                p.tap("#favorites [data-light]")
                expect(p.locator("#state")).to_have_text("Summer")
                p.locator("#brightness").press("Home")
                p.locator("#brightness").press("ArrowRight")
                p.tap("#dim")
                expect(p.locator("#details")).to_contain_text("1%")
                p.tap("#automatic")
                expect(p.locator("#state")).to_have_text("Automatic schedule")
                writes=self.api.writes
                p.fill("#name","Porch party")
                p.tap("#save")
                expect(p.locator("#favorites")).to_contain_text("Porch party")
                self.assertEqual(self.api.writes,writes)
                self.assertEqual(self.api.data["daily"],[dict(enable=True)])
                self.assertFalse(failures,failures)
            finally:
                browser.close()
        self.start()
        self.assertIn("Porch party",self.service.adapter().document["presets"])
