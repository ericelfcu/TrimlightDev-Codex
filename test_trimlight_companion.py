"""No server or controller is used. All device I/O is an injected fake."""
from base64 import b64encode
from copy import deepcopy
from datetime import datetime, timezone
import hmac
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

import trimlight_automation as automation
import trimlight_library as lib
from trimlight_companion import create_companion
from trimlight_edge import (Controller, EdgeAPI, EdgeError, clean_effect, compile_live, fingerprint,
                            paint, playback, static_frame)
from trimlight_safety import OfflineError
from trimlight_simulator import pattern

ORIGIN = "http://127.0.0.1:5003"
KEY = fingerprint("mock-device")
TOKEN = "fixture"*7
AUTH = "Basic " + b64encode(("companion:"+TOKEN).encode()).decode()
ENV = dict(TRIMLIGHT_LIVE="1", TRIMLIGHT_COMPANION_TOKEN=TOKEN,
           TRIMLIGHT_EDGE_PINS=KEY+":"+lib.revision(lib.samples()["zones"]))


class Fake:
    def __init__(self):
        self.log = []
        self.online = True
        self.missing = False
        self.data = dict(switchState=0, daily=[], currentEffect=pattern([123]),
                         effects=[dict(pattern([0x123456]), name="Native", id=7)])

    def discover(self):
        self.log.append("read")
        if self.missing:
            return {}
        return {KEY:dict(id="mock-device", name="Mock <b>Edge</b>", firmware="demo", online=self.online)}

    def read(self, device):
        assert device == "mock-device"
        self.log.append("read")
        return deepcopy(self.data)

    def mode(self, device, mode):
        self.log.append(("mode", mode))
        self.data["switchState"] = mode

    def preview(self, device, effect):
        self.log.append(("preview", effect))
        self.data["currentEffect"] = deepcopy(effect)

    def view(self, device, number):
        self.log.append(("view", number))
        self.data["currentEffect"] = self.data["effects"][0]

    @property
    def writes(self):
        return [v for v in self.log if v != "read"]


class TransportTests(unittest.TestCase):
    def setUp(self):
        env = patch.object(os, "environ", ENV.copy())
        env.start()
        self.addCleanup(env.stop)
        self.connection = Mock()
        self.response = self.connection.return_value.getresponse.return_value
        self.response.status = 200
        self.keys = Mock(return_value=("fixture", "synthetic"))
        self.api = EdgeAPI(self.keys, self.connection)

    def test_signature_headers_paths_envelope_and_fresh_timestamp(self):
        self.response.read.return_value = lib.encode(dict(code=0,payload=dict(data=[
            dict(deviceId="mock-device", connectivity=1),dict(deviceId=2, connectivity=0)])))
        with patch("trimlight_edge.time.time_ns",side_effect=[1000000,2000000]):
            devices = self.api.discover()
            self.assertTrue(devices[KEY]["online"])
            self.assertFalse(devices[fingerprint(2)]["online"])
            self.api.read("mock-device")
        calls = self.connection.return_value.request.call_args_list
        self.connection.assert_called_with("trimlight.ledhue.com", timeout=12)
        self.assertEqual(calls[0].args, ("GET","/trimlight/v1/oauth/resources/devices"))
        self.assertEqual(calls[0].kwargs["headers"], {"S-Timestamp":"1","S-ClientId":"fixture",
            "Authorization":b64encode(hmac.digest(b"synthetic",b"Trimlight|fixture|1","sha256")).decode()})
        self.assertEqual(calls[1].kwargs["headers"]["S-Timestamp"],"2")
        self.api.mode("mock-device",1)
        self.api.preview("mock-device",pattern([42]))
        self.api.view("mock-device",7)
        expected = [("get",{}),("update",{"switchState":1}),("effect/preview",pattern([42])),("effect/view",{"id":7})]
        for call,(endpoint,payload) in zip(self.connection.return_value.request.call_args_list[1:],expected):
            self.assertEqual(call.args, ("POST","/trimlight/v1/oauth/resources/device/"+endpoint))
            self.assertEqual(json.loads(call.kwargs["body"]),dict(deviceId="mock-device",payload=payload))

    def test_no_redirect_or_retry_and_error_redaction(self):
        for status in (302,401,403,500):
            self.response.status = status
            with self.assertRaises(EdgeError):
                self.api.discover()
        self.assertEqual(self.connection.call_count,4)
        self.response.status=200
        for raw in (b'{"code":true}',b'{"code":401,"desc":"private"}',b'{"code":0,"code":0}', b'bad'):
            self.response.read.return_value=raw
            with self.assertRaises(EdgeError) as error:
                self.api.discover()
            self.assertNotIn("private",str(error.exception))
        self.connection.return_value.request.side_effect=TimeoutError()
        with self.assertRaises(EdgeError):
            self.api.mode("mock-device",0)

    def test_dispatch_boundary_and_safe_transport_category(self):
        edge = Controller(self.api, {KEY})
        data = dict(Fake().data, switchState=1)
        target = dict(mode=1, effect=pattern([42]))
        def activate():
            edge.apply(dict(id="mock-device"), data, target)

        self.keys.side_effect = PermissionError("private")
        with self.assertRaisesRegex(EdgeError, "ACT-05 preview / OSError.*No lighting command sent"):
            activate()
        self.connection.assert_not_called()
        self.keys.side_effect = None
        request = self.connection.return_value.request
        request.side_effect = TimeoutError("private")
        with self.assertRaisesRegex(EdgeError, "ACT-05 preview / TimeoutError.*uncertain") as caught:
            activate()
        request.assert_called_once()
        self.assertNotIn("private", str(caught.exception))

    def test_identity_and_offline_guard(self):
        self.response.read.return_value=lib.encode(dict(code=0,payload=dict(deviceId="unexpected")))
        with self.assertRaises(EdgeError):
            self.api.read("mock-device")
        self.response.read.return_value=lib.encode(dict(code=0,payload=dict(data=[dict(deviceId=1)]*2)))
        with self.assertRaises(EdgeError):
            self.api.discover()
        self.keys.reset_mock()
        for flag in ("","false","0","1"):
            os.environ["TRIMLIGHT_OFFLINE"]=flag
            with self.assertRaises(OfflineError):
                self.api.discover()
            with self.assertRaises(OfflineError):
                create_companion(api=self.api)
        self.keys.assert_not_called()


class CompilerTests(unittest.TestCase):
    def test_nonuniform_layout_and_all_bulbs(self):
        layout=lib.samples()["zones"]
        layout[0].update(Count=23,End=23)
        layout[1].update(Start=24,Count=26)
        raw=dict(Colors=["Blue","Red"],BulbsPerColor="7")
        self.assertEqual(static_frame(compile_live(raw,layout)),[(255,0xff0000)[i//7%2] for i in range(387)])
        overrides={"02":dict(Colors=["Blue"],Brightness=17),"018":dict(Colors=["Green"])}
        effect=compile_live(dict(Colors=["Red"],ZoneEffects=overrides),layout)
        self.assertEqual(static_frame(effect),[0xff0000]*23+[17]*26+[0xff0000]*328+[0xff00]*10)
        edited=paint(dict(mode=1,effect=effect),layout,[dict(zone=1,color="Off",brightness=255),
                                                      dict(zone=18,color="#ffffff",brightness=16)])
        self.assertEqual(static_frame(edited),[0]*23+[17]*26+[0xff0000]*328+[0x101010]*10)

    def test_unsupported_mixed_motion_and_segment_overflow(self):
        layout=lib.samples()["zones"]
        with self.assertRaises(EdgeError):
            compile_live(dict(Colors=["Red"], ZoneEffects={"1":dict(Colors=["Blue"],Mode=1)}),layout)
        with self.assertRaises(EdgeError):
            paint(dict(mode=1,effect=pattern([1,2])),layout,[dict(zone=2,color="Off",brightness=255)])
        effect=pattern([1])
        padded=deepcopy(effect)
        padded["pixels"].append(dict(index=1,color=0,count=0,disable=False))
        self.assertEqual(clean_effect(padded),effect)


class CompanionTests(unittest.TestCase):
    def test_schedule_stops_on_lost_home_network(self):
        self.connect()
        self.send("save",plan=self.plan())
        self.service.trusted=Mock(side_effect=[True,False])
        self.send("arm")
        self.service.tick(datetime(2026,1,5,7,tzinfo=timezone.utc))
        self.assertFalse(self.api.writes)
        self.assertIsNone(self.service.armed)
        self.assertIn("network changed",self.service.note)

    def test_native_schedule_identity_and_off_priority(self):
        state=self.connect()
        native=state["native"][0]["scheduleID"]
        plan=self.plan()
        base=plan["rules"][0]
        plan["rules"]=[dict(base,identity=native),
                       dict(base,identity="off",priority=1,start="23:00",end="23:59")]
        self.send("save",plan=plan)
        self.send("arm")
        self.service.tick(datetime(2026,1,5,4,tzinfo=timezone.utc))
        self.assertIn(("view",7),self.api.writes)
        self.service.tick(datetime(2026,1,5,5,tzinfo=timezone.utc))
        self.assertEqual(self.api.writes[-1],("mode",0))
        self.post("pause")
        self.api.data["effects"][0]["name"]="Replacement"
        self.send("arm",409)
        self.assertFalse(self.service.armed)

    def test_holiday_schedule_persistence_and_priority(self):
        self.connect()
        plan=self.plan()
        rule=plan["rules"][0]
        plan["rules"]=[dict(rule,first="2026-12-24",last="2027-01-01",annual=True,
                            days=list(range(7)),priority=i,brightness=100+i) for i in range(24)]
        self.send("save",plan=plan)
        self.start()
        self.assertEqual(self.connect()["plan"],plan)
        now=datetime(2029,1,2,7,tzinfo=timezone.utc)
        self.service.tick(now)
        self.assertFalse(self.api.writes)
        self.send("arm")
        self.service.tick(now)
        self.assertEqual(self.api.writes[-1][1]["brightness"],123)
        self.service.tick(now)
        self.assertEqual(len(self.api.writes),2)
        self.service.tick(now.replace(hour=8))
        self.assertEqual(self.api.writes[-1],("mode",0))
        self.start()
        self.assertIn("verified · Off",self.connect()["executions"][0]["message"])
        self.assertFalse(self.service.armed)

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve()
        self.store=lib.LibraryStore(root/"library")
        self.plans=automation.Plans(root/"plans")
        self.api=Fake()
        self.original_env=os.environ
        env=patch.object(os,"environ",ENV.copy())
        env.start()
        self.addCleanup(env.stop)
        for target in ("http.client.HTTPSConnection.request","trimlight_safety.load_live_cli","trimlight_safety.read_credentials"):
            guard=patch(target,side_effect=AssertionError(target))
            guard.start()
            self.addCleanup(guard.stop)
        self.start()

    def start(self):
        self.app=create_companion(store=self.store,plans=self.plans,api=self.api,pause=lambda _:None)
        self.app.testing=True
        self.service=self.app.extensions["companion"]
        self.client=self.app.test_client()
        self.client.environ_base.update(HTTP_AUTHORIZATION=AUTH,HTTP_ORIGIN=ORIGIN)
        page=self.client.get("/",base_url=ORIGIN).text
        self.client.environ_base["HTTP_X_CSRF_TOKEN"]=re.search('name="csrf-token" content="([^"]+)"',page)[1]
        self.session=self.post("info")["session"]

    def post(self,op,code=200,**data):
        if op!="info":
            data.setdefault("session",self.session)
        reply=self.client.post("/edge/api/"+op,base_url=ORIGIN,json=data)
        self.assertEqual(reply.status_code,code,reply.data)
        return reply.json

    def connect(self):
        data=self.post("connect",key=KEY)
        self.session=data["session"]
        return data

    def send(self,op,code=200,actual=None,**data):
        state=actual or self.post("status")
        return self.post(op,code,confirm=True,**{k:state[k] for k in ("state","revision","planRevision")},**data)

    def studio(self,op,**body):
        res=self.client.post("/offline/api/library/"+op,base_url=ORIGIN,
                             json=dict(revision=lib.revision(self.store.read()),**body))
        self.assertEqual(res.status_code,200,res.data)

    def test_native_collection_roundtrip_and_unsupported(self):
        name = "Christmas " + "A"*85
        custom = dict(pattern([255,0xff0000],brightness=22,mode=4,speed=10),id=0,name=name)
        for pixel in custom["pixels"]:
            pixel["count"] = 3
        builtin = dict(category=0,mode=179,pixelLen=6,reverse=False,speed=0,brightness=41,id=255,name=name)
        unknown = dict(custom,id=12,futureParameter="omit")
        missing = dict(custom,id=13)
        del missing["speed"]
        self.api.data["effects"] = [custom,builtin,unknown,missing]
        reviewed = self.connect()
        entries = reviewed["native"]
        self.assertEqual([entry["id"] for entry in entries],[0,255,12,13])
        self.assertTrue(all(entry["name"] == name for entry in entries))
        for entry,source in zip(entries,[custom,builtin]):
            self.assertEqual(compile_live(entry["local"],lib.samples()["zones"]),clean_effect(source))
        self.assertEqual(entries[0]["local"]["BulbsPerColor"],3)
        self.assertTrue(entries[2]["playable"])
        self.assertIsNone(entries[2]["local"])
        self.assertNotIn("futureParameter",json.dumps(entries))
        self.assertFalse(entries[3]["playable"])
        self.assertIsNone(entries[3]["local"])
        self.send("native",409,id=13,actual=reviewed)
        self.assertFalse(self.api.writes)

    def test_native_count_discrepancy(self):
        self.api.data["effects"]=[dict(pattern([1]),id=i,name="Winter") for i in range(23)]
        self.api.data["effects"].append(dict(id="23",name="Winter"))
        result=self.connect()
        self.assertEqual(result["reported"],24)
        self.assertEqual(len(result["native"]),23)
        self.assertEqual(result["references"][0]["id"],"23")
        self.assertFalse(result["references"][0]["playable"])
        self.assertFalse(self.api.writes)

    def test_native_changed_between_review_and_activation(self):
        reviewed = self.connect()
        self.api.data["effects"][0]["pixels"][0]["color"] = 99
        self.send("native",409,id=7,actual=reviewed)
        self.assertFalse(self.api.writes)
        updated = self.post("status")
        self.assertEqual(updated["native"][0]["local"]["Colors"],["#000063"])
        self.api.data["effects"] *= 2
        self.post("status",409)
        self.assertFalse(self.api.writes)

    def test_no_startup_access_session_and_security(self):
        self.service.tick()
        self.assertFalse(self.api.log)
        url="/edge/api/discover"
        self.assertEqual(self.app.test_client().post(url,base_url=ORIGIN).status_code,401)
        for options in (dict(headers={"Origin":"http://127.0.0.1:5002"}),dict(headers={"X-CSRF-Token":"invalid"}),
                        dict(environ_overrides={"REMOTE_ADDR":"192.0.2.1"}),dict(headers={"Host":"127.0.0.1:5002"})):
            self.assertEqual(self.client.post(url,base_url=ORIGIN,json={},**options).status_code,403)
        for body in ('{"session":1,"session":1}', '{"session":NaN}', '{"session":true,"id":4}'):
            self.assertEqual(self.client.post(url,base_url=ORIGIN,data=body,content_type="application/json").status_code,400)
        self.assertFalse(self.api.log)
        self.assertEqual(self.client.post("/api/action",base_url=ORIGIN).status_code,404)
        self.assertEqual(self.client.post("/offline/api/power",base_url=ORIGIN,json={"mode":1}).status_code,200)
        self.assertFalse(self.api.log)
        old=self.session
        self.connect()
        self.post("status",409,session=old)
        os.environ["TRIMLIGHT_OFFLINE"]="false"
        self.post("status",503)
        del os.environ["TRIMLIGHT_OFFLINE"]
        self.post("status",503)
        self.assertFalse(self.api.writes)

    def test_discovery_pins_and_disconnect(self):
        self.post("connect",409,key="bad")
        self.api.online=False
        self.post("connect",409,key=KEY)
        self.api.online=True
        info=self.post("discover")
        self.assertNotIn("mock-device",json.dumps(info))
        self.connect()
        self.api.missing=True
        self.post("status",409)
        self.api.missing=False
        self.service.edge.pins[KEY]="invalid"
        self.send("mode",409,mode=1)
        self.post("disconnect")
        self.service.tick()
        self.assertFalse(self.api.writes)

    def test_all_presets_crud_readback_manual_restore(self):
        self.connect()
        self.studio("create",name="Test Blue",preset=dict(Colors=["Blue"]))
        self.studio("duplicate",name="Copy",source="Test Blue")
        self.studio("edit",name="Copy",source="Copy",preset=dict(Colors=["Red"]))
        self.studio("delete",name="Copy",confirm="Copy")
        record=self.store.read()
        self.assertEqual(len(record["identities"]),7)
        for name,identity in record["identities"].items():
            self.send("preset",identity=identity)
            self.assertEqual(self.api.data["currentEffect"],compile_live(record["document"]["presets"][name],
                              lib.zones(record["document"]["zones"])))
        self.send("restore")
        self.assertEqual(self.api.data["switchState"],0)
        self.send("native",id=7)
        self.send("brightness",brightness=26)
        self.assertEqual(self.api.data["currentEffect"]["brightness"],26)
        self.send("forget")
        before=playback(self.api.data)
        self.send("builtin",mode=3,speed=5,brightness=90,pixelLen=8,reverse=True)
        self.send("restore")
        self.assertEqual(playback(self.api.data),before)

    def test_stale_selection_invalid_json_external_change_and_uncertain_write(self):
        data=self.connect()
        fields=dict(state=data["state"],revision=data["revision"],planRevision=data["planRevision"])
        self.post("mode",400,mode=1,**fields)
        self.post("mode",409,mode=1,confirm=False,**fields)
        self.send("mode",400,mode=True)
        self.send("preset",409,identity="missing")
        self.studio("create",name="Test",preset=dict(Colors=["Blue"]))
        self.send("mode",409,actual=data,mode=1)
        self.assertFalse(self.api.writes)
        self.send("mode",mode=1)
        before=self.post("status")
        self.api.data["currentEffect"]=pattern([99])
        self.send("restore",409,actual=before)
        self.send("restore",409)
        self.assertEqual(len(self.api.writes),1)
        self.send("forget")
        with patch.object(self.api,"preview",side_effect=TimeoutError("private")) as preview:
            reply=self.send("brightness",409,brightness=22)
            self.assertNotIn("private",reply["error"])
            preview.assert_called_once()
        self.assertFalse(self.post("status")["canRestore"])

    def plan(self):
        return dict(zone="America/Chicago",owner="dashboard",rules=[dict(
            days=[6],start="22:00",end="02:00",enabled=True,identity=self.store.read()["identities"]["Everyday"])])

    def test_schedule_restart_reconnect_and_app_override(self):
        self.connect()
        plan=self.plan()
        self.send("save",plan=plan)
        self.start()
        self.assertEqual(self.connect()["plan"],plan)
        now=datetime(2026,1,5,7,tzinfo=timezone.utc)
        self.service.tick(now)
        self.assertFalse(self.api.writes)
        self.send("arm")
        self.assertFalse(self.api.writes)
        self.api.online=False
        self.service.tick(now)
        self.assertFalse(self.api.writes)
        self.api.online=True
        self.service.tick(now)
        self.service.tick(now)
        self.assertEqual(len(self.api.writes),2)
        self.api.data["currentEffect"]=pattern([88])
        self.service.tick(now)
        self.assertIsNone(self.service.armed)
        self.assertEqual(len(self.api.writes),2)

    def test_conflicts_native_ownership_and_end(self):
        self.connect()
        plan=self.plan()
        overlap=dict(plan["rules"][0],days=[0],start="01:00")
        self.send("save",409,plan=dict(plan,rules=plan["rules"]+[overlap]))
        self.send("save",plan=plan)
        self.api.data["daily"]=[dict(enable=True)]
        self.send("arm",409)
        self.api.data["daily"]=[dict(enable=False)]
        self.send("arm")
        self.service.tick(datetime(2026,1,5,6,tzinfo=timezone.utc))
        self.service.tick(datetime(2026,1,5,8,tzinfo=timezone.utc))
        self.assertEqual(self.api.writes[-1],("mode",0))
        self.post("pause")
        self.assertFalse(self.service.armed)

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "Requires Playwright")
    def test_browser_live_session_with_fake_controller(self):
        from playwright.sync_api import sync_playwright, expect
        failures = []
        app_client = self.app.test_client()

        def intercept(route):
            req = route.request
            if not req.url.startswith(ORIGIN + "/"):
                failures.append("Unexpected network access")
                route.abort()
                return
            headers = {"Authorization": AUTH}
            for key in ("origin","content-type","x-csrf-token"):
                if key in req.headers:
                    headers[key] = req.headers[key]
            with patch.object(os, "environ", ENV.copy()):
                reply = app_client.open(req.url[len(ORIGIN):], base_url=ORIGIN, headers=headers,
                                        method=req.method, data=req.post_data)
            if reply.status_code != 200:
                failures.append((req.url, reply.status_code, reply.data[:150]))
            route.fulfill(status=reply.status_code, headers=dict(reply.headers), body=reply.data)

        with patch.object(os,"environ",self.original_env), sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"), headless=True,
                args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND"])
            try:
                context=browser.new_context(offline=True,service_workers="block",reduced_motion="reduce")
                context.route("**/*",intercept)
                page=context.new_page()
                page.set_default_timeout(6000)
                page.on("pageerror",lambda error:failures.append(str(error)))
                page.on("dialog",lambda dialog:dialog.accept())
                page.goto(ORIGIN+"/")
                expect(page.locator("#edge-status")).to_contain_text("No controller selected")
                self.assertFalse(self.api.log)
                page.click("#edge-discover")
                expect(page.locator("#edge-device")).to_contain_text("Mock <b>Edge</b>")
                page.click("#edge-connect")
                expect(page.locator("#edge-send")).to_be_enabled()
                self.assertFalse(self.api.writes)
                page.click("#lib-new")
                page.fill("#lib-name","Test Blue")
                page.fill("#lib-base .lib-colors input","Blue")
                page.click("#lib-preview")
                expect(page.locator("#sim-map i").first).to_have_css("color","rgb(0, 0, 255)")
                page.click("#lib-save")
                expect(page.locator("#lib-message")).to_contain_text("Saved locally")
                self.assertFalse(self.api.writes)
                page.click("#edge-refresh")
                page.select_option("#edge-preset",label="Test Blue")
                page.click("#edge-send")
                expect(page.locator("#edge-result")).to_contain_text("readback verified")
                expect(page.locator("#edge-restore")).to_be_enabled()
                self.assertEqual(static_frame(self.api.data["currentEffect"]),[255]*387)
                page.click("#edge-restore")
                expect(page.locator("#edge-actual")).to_contain_text("Off")
                page.locator("#edge summary").nth(1).click()
                expect(page.locator("#edge-zones input[type=checkbox]")).to_have_count(18)
                page.locator("#edge-zones input[type=checkbox]").last.check()
                page.click("#edge-apply")
                expect(page.locator("#edge-actual")).to_contain_text("Manual")
                self.assertEqual(static_frame(self.api.data["currentEffect"]),[0]*377+[0x007aff]*10)
                page.locator("#edge summary").last.click()
                page.click("#edge-add")
                page.click("#edge-save")
                expect(page.locator("#edge-result")).to_contain_text("Local plan saved")
                page.click("#edge-timer")
                expect(page.locator("#edge-actual")).to_contain_text("Native timer")
                self.service.edge.pause = lambda _: self.api.data.update(currentEffect=pattern([123]))
                previous = len(self.api.writes)
                page.click("#edge-send")
                expect(page.locator("#edge-result")).to_contain_text("ACT-04 P4-1 playback")
                expect(page.locator("#edge-result")).to_contain_text("Effect not sent")
                self.assertEqual(len(failures), 1, failures)
                self.assertEqual(failures.pop()[:2], (ORIGIN + "/edge/api/preset", 409))
                expect(page.locator("#edge-send")).to_be_disabled()
                page.click("#edge-refresh")
                expect(page.locator("#edge-actual")).to_contain_text("Manual")
                expect(page.locator("#edge-restore")).to_be_disabled()
                self.assertEqual(self.api.writes[previous:], [("mode", 1)])
                expect(page.locator("#edge-send")).to_be_disabled()
                expect(page.locator("#edge-recovery")).to_contain_text("Original playback: Off")
                page.click("#edge-resume")
                expect(page.locator("#edge-restore")).to_be_enabled()
                expect(page.locator("#edge-send")).to_be_enabled()
                self.assertEqual(self.api.writes[previous:], [("mode", 1)])
                page.click("#edge-restore")
                expect(page.locator("#edge-actual")).to_contain_text("Off")
                expect(page.locator("#edge-playback")).to_be_hidden()
                self.service.edge.pause = lambda seconds: (
                    self.api.data.update(currentEffect=pattern([456])) if seconds == 1 else None)
                page.click("#edge-send")
                expect(page.locator("#edge-result")).to_contain_text("ACT-07")
                expect(page.locator("#edge-result")).to_contain_text("colors or pixel assignments")
                self.assertEqual(len(failures), 1, failures)
                self.assertEqual(failures.pop()[:2], (ORIGIN + "/edge/api/preset", 409))
                page.click("#edge-stop")
                expect(page.locator("#edge-connected")).to_be_hidden()
                self.assertIsNone(self.service.edge.selected)
                self.assertFalse(failures,failures)
            finally:
                browser.close()

    def test_activation_diagnostics_and_native_timer_preservation(self):
        self.api.data.update(switchState=2, daily=[dict(enable=True)])
        initial = deepcopy(self.api.data)
        self.connect()
        for number, expected, phrase in (
                (1, [], "No lighting command sent"),
                (2, ["mode"], "Mode outcome uncertain"),
                (3, ["mode"], "No effect sent"),
                (4, ["mode"], "Effect not sent"),
                (5, ["mode", "preview"], "Effect outcome uncertain"),
                (6, ["mode", "preview"], "Effect outcome uncertain"),
                (7, ["mode", "preview"], "Playback uncertain")):
            with self.subTest(stage=number):
                self.api.data = deepcopy(initial)
                self.api.log.clear()
                before = self.post("status")
                reads = 0

                def read(device):
                    nonlocal reads
                    reads += 1
                    if (number, reads) in ((1, 1), (3, 2), (6, 3)):
                        raise TimeoutError("private mock-device Authorization")
                    if (number, reads) in ((4, 2), (7, 3)):
                        self.api.data["currentEffect"] = pattern([999])
                    return deepcopy(self.api.data)

                def write(original, fail_at):
                    def call(device, value):
                        original(device, value)
                        if number == fail_at:
                            raise TimeoutError("private mock-device Authorization")
                    return call

                with patch.object(self.api, "read", read), \
                     patch.object(self.api, "mode", write(self.api.mode, 2)), \
                     patch.object(self.api, "preview", write(self.api.preview, 5)):
                    reply = self.send("preset", 409, actual=before,
                                      identity=self.store.read()["identities"]["Everyday"])
                message = reply["error"]
                self.assertIn(f"ACT-0{number}", message)
                self.assertIn(phrase, message)
                self.assertIn("EdgeError" if number in (4, 7) else "TimeoutError", message)
                self.assertNotRegex(message, "private|mock-device|Authorization|fixture|Everyday")
                self.assertEqual([op for op, _ in self.api.writes], expected)
                self.assertEqual(self.api.data["daily"], initial["daily"])
                self.assertEqual(self.api.data["effects"], initial["effects"])
                self.assertEqual(self.service.backup is not None, number != 1)
                self.assertFalse(self.post("status")["canRestore"])
                self.send("forget")

    def test_custom_patterns_delayed_then_padded_and_restore_timer(self):
        self.api.data.update(switchState=2, daily=[dict(enable=True)])
        initial = deepcopy(self.api.data)
        self.connect()
        for name, width in (("CandyCane", 3), ("Nebraska", 1)):
            self.studio("edit", source=name, name=name,
                        preset=dict(Colors=["#ff0000", "#ffffff"], BulbsPerColor=width))
        identities = self.store.read()["identities"]
        for name, width in (("CandyCane", 3), ("Nebraska", 1)):
            prior = deepcopy(self.api.data["currentEffect"])
            original = self.api.read
            count = 0
            writes = len(self.api.writes)

            def delayed(device):
                nonlocal count
                result = original(device)
                if any(op == "preview" for op, _ in self.api.writes[writes:]):
                    count += 1
                    if count < 3:
                        result["currentEffect"] = prior
                    else:
                        effect = self.api.data["currentEffect"]
                        effect["name"] = "fixture"
                        effect["pixels"].append(dict(index=2, color=0, count=0, disable=False))
                        result = original(device)
                return result

            with patch.object(self.api, "read", delayed):
                self.send("preset", identity=identities[name])
            self.assertEqual(count, 3)
            expected = [0xff0000] * width + [0xffffff] * width
            self.assertEqual(static_frame(self.post("status")["effect"]), (expected * 387)[:387])
            self.assertTrue(self.post("status")["canRestore"])
            self.assertEqual(self.service.backup, playback(initial))
        self.send("restore")
        self.assertEqual([op for op, _ in self.api.writes], ["mode", "preview", "preview", "mode"])
        for key in ("switchState", "daily", "effects"):
            self.assertEqual(self.api.data[key], initial[key])

    def test_stale_custom_readback_exhaustion_and_review(self):
        self.api.data["switchState"] = 1
        state = self.connect()
        stale = deepcopy(self.api.data)
        with patch.object(self.api, "read", return_value=stale) as reads:
            reply = self.send("brightness", 409, actual=state, brightness=42)
        self.assertEqual(reads.call_count, 4)  # preflight and three readbacks
        self.assertIn("ACT-07", reply["error"])
        self.assertIn("Previous playback still reported", reply["error"])
        self.assertIn("brightness", reply["error"])
        self.assertFalse(self.post("status")["canRestore"])
        self.session = self.send("resume")["session"]
        self.assertEqual(len(self.api.writes), 1)
        self.send("restore")
        self.assertEqual(playback(self.api.data), playback(stale))

    def test_delayed_preview_read_failure_stops_at_act06(self):
        self.api.data["switchState"] = 1
        state = self.connect()
        old = deepcopy(self.api.data)
        with patch.object(self.api, "read", side_effect=[old, old, TimeoutError("private")]) as reads:
            reply = self.send("brightness", 409, actual=state, brightness=42)
        self.assertEqual(reads.call_count, 3)
        self.assertIn("ACT-06", reply["error"])
        self.assertIn("TimeoutError", reply["error"])
        self.assertNotIn("private", reply["error"])
        self.assertEqual(len(self.api.writes), 1)
        self.assertFalse(self.post("status")["canRestore"])

    def test_custom_readback_conflicts_stop_before_later_match(self):
        api = Fake()
        api.data.update(switchState=1, daily=[dict(enable=True)])
        edge = Controller(api, {KEY}, lambda _: None)
        edge.selected = KEY
        row, initial = edge.read()
        target = pattern([0xff0000, 0xffffff])
        matching = dict(initial, currentEffect=target)
        def pixels(**change):
            value = deepcopy(target)
            value["pixels"][0].update(change)
            return dict(initial, currentEffect=value)

        for conflict, diagnosis in (
                (dict(matching, switchState=2), "Operating mode"),
                (dict(matching, daily=[]), "Native settings"),
                (dict(matching, effects=[]), "Native settings"),
                (dict(matching, currentEffect=None), "Incomplete"),
                (dict(matching, currentEffect=dict(category=1, mode=0, brightness=255)), "Incomplete"),
                (dict(matching, currentEffect=dict(target, speed=None)), "Incomplete"),
                (dict(matching, currentEffect=dict(category=0, brightness=255, mode=0, speed=127,
                                                   reverse=False, pixelLen=10)), "Effect type"),
                (dict(matching, currentEffect=dict(target, brightness=42)), "brightness"),
                (dict(matching, currentEffect=dict(target, mode=1)), "animation parameters"),
                (dict(matching, currentEffect=dict(target, speed=42)), "animation parameters"),
                (pixels(color=0x123456), "colors or pixel assignments"),
                (pixels(count=3), "colors or pixel assignments"),
                (pixels(disable=True), "colors or pixel assignments"),
                (pixels(index=1), "Incomplete"),
                (dict(initial, currentEffect=dict(initial["currentEffect"], name="private")), "colors")):
            with self.subTest(diagnosis=diagnosis):
                api.log.clear()
                with patch.object(api, "read", side_effect=[initial, conflict, matching]) as reads:
                    with self.assertRaises(EdgeError) as caught:
                        edge.apply(row, initial, dict(mode=1, effect=target))
                message = str(caught.exception)
                self.assertIn("ACT-07", message)
                self.assertIn(diagnosis, message)
                self.assertNotRegex(message, "private|mock-device|1193046|Native settings.*enable")
                self.assertEqual(reads.call_count, 2)
                self.assertEqual(api.writes, [("preview", target)])

    def test_delayed_timer_to_manual_consecutive_presets_and_restore(self):
        self.api.data.update(switchState=2, daily=[dict(enable=True)])
        initial = deepcopy(self.api.data)
        self.connect()
        record = self.store.read()
        delays = []
        self.service.edge.pause = delays.append
        original = self.api.read
        def delayed(device):
            if self.api.writes and len(delays) < 3:
                return deepcopy(initial)
            return original(device)

        with patch.object(self.api, "read", delayed):
            self.send("preset", identity=record["identities"]["CandyCane"])
        self.assertEqual(delays, [2, 1, 1, 1])
        self.assertEqual([op for op, _ in self.api.writes], ["mode", "preview"])
        for name in ("Everyday", "CandyCane"):
            self.send("preset", identity=record["identities"][name])
            expected = compile_live(record["document"]["presets"][name], lib.zones(record["document"]["zones"]))
            self.assertEqual(playback(self.api.data), dict(mode=1, effect=expected))
            self.assertTrue(self.post("status")["canRestore"])
            self.assertEqual(self.service.backup, playback(initial))
        for mode in (2, 0, 1):
            self.send("mode", mode=mode)
            self.assertEqual(self.api.data["switchState"], mode)
        self.send("restore")
        self.assertFalse(self.post("status")["backup"])
        for key in ("switchState", "daily", "effects"):
            self.assertEqual(self.api.data[key], initial[key])

    def test_exhausted_mode_reads_then_confirmed_recovery(self):
        self.api.data.update(switchState=2, daily=[dict(enable=True)])
        old = deepcopy(self.api.data)
        state = self.connect()
        with patch.object(self.api, "read", return_value=old) as reads:
            error = self.send("preset", 409, actual=state, identity=self.store.read()["identities"]["CandyCane"])
        self.assertIn("ACT-03", error["error"])
        self.assertEqual(reads.call_count, 4)  # one preflight plus three status checks
        reviewed = self.post("status")
        self.assertTrue(reviewed["canResume"])
        self.assertFalse(reviewed["canRestore"])
        self.send("mode", 409, mode=0)
        self.send("restore", 409)
        previous = self.session
        self.session = self.send("resume", actual=reviewed)["session"]
        self.post("status", 409, session=previous)
        self.assertEqual(self.api.writes, [("mode", 1)])
        self.send("preset", identity=self.store.read()["identities"]["CandyCane"])
        self.send("restore")
        self.assertEqual([op for op, _ in self.api.writes], ["mode", "preview", "mode"])
        self.assertEqual(self.api.data["switchState"], 2)
        self.assertEqual(self.api.data["daily"], old["daily"])

    def test_intermediate_conflict_never_polled_away(self):
        self.api.data["switchState"] = 2
        initial = deepcopy(self.api.data)
        state = self.connect()
        for change in (dict(currentEffect=pattern([99])), dict(switchState=0),
                       dict(daily=[dict(enable=True)]), dict(effects=[])):
            with self.subTest(change=change):
                conflict = dict(initial, **change)
                with patch.object(self.api, "read", side_effect=[initial, initial, conflict,
                                  dict(initial, switchState=1)]) as reads:
                    error = self.send("native", 409, actual=state, id=7)
                self.assertIn("ACT-03", error["error"])
                self.assertEqual(reads.call_count, 3)
                self.assertEqual(self.api.writes, [("mode", 1)])
                self.api.data = deepcopy(initial)
                self.send("forget")
                self.api.log.clear()

    def test_recovery_checks_reviewed_state_and_native_settings(self):
        self.connect()
        self.send("mode", mode=1)
        self.api.data["currentEffect"] = pattern([555])
        stale = self.post("status")
        self.send("restore", 409)
        self.send("brightness", 409, brightness=80)
        self.api.data["currentEffect"] = pattern([777])
        self.send("resume", 409, actual=stale)
        for key in ("daily", "effects"):
            saved = self.api.data[key]
            self.api.data[key] = [dict(enable=True)]
            self.assertFalse(self.post("status")["canResume"])
            self.send("resume", 409)
            self.api.data[key] = saved
        self.assertEqual(self.api.writes, [("mode", 1)])
        self.assertEqual(self.service.backup, dict(mode=0, effect=None))

    def test_ambiguous_preview_recovery_does_not_resend(self):
        self.connect()
        self.send("mode", mode=1)
        preview = self.api.preview
        def timeout_after_delivery(device, effect):
            preview(device, effect)
            raise TimeoutError("private")
        with patch.object(self.api, "preview", timeout_after_delivery):
            error = self.send("brightness", 409, brightness=42)
        self.assertIn("ACT-05", error["error"])
        self.send("brightness", 409, brightness=42)
        self.session = self.send("resume")["session"]
        self.assertTrue(self.post("status")["canRestore"])
        self.assertEqual([op for op, _ in self.api.writes], ["mode", "preview"])
        self.send("restore")
        self.assertEqual(self.api.data["switchState"], 0)

    def test_transition_interference_stops_both_effect_routes(self):
        for mode in (0, 2):
            for native in (None, 7):
                for field, value in (("currentEffect", pattern([0xff0000])),
                                     ("currentEffect", None), ("switchState", mode),
                                     ("daily", [dict(enable=True)]), ("effects", [])):
                    with self.subTest(mode=mode, native=native, field=field, value=value):
                        api = Fake()
                        api.data["switchState"] = mode
                        def compete(seconds):
                            if seconds == 2:
                                api.data[field] = value
                        edge = Controller(api, {KEY}, compete)
                        edge.selected = KEY
                        row, data = edge.read()
                        target = dict(mode=1, effect=pattern([0x123456 if native else 255]))
                        with self.assertRaises(EdgeError):
                            edge.apply(row, data, target, native)
                        self.assertEqual(api.writes, [("mode", 1)])
                        self.assertEqual(api.data[field], value)

    def test_manual_restore_and_native_transition(self):
        self.api.data["switchState"] = 1
        initial = playback(self.api.data)
        self.connect()
        for mode in (0, 2):
            self.send("mode", mode=mode)
            self.send("restore")
            self.assertEqual(playback(self.api.data), initial)
        self.send("mode", mode=2)
        self.send("native", id=7)
        self.assertEqual(self.api.writes[-2:], [("mode", 1), ("view", 7)])

    def test_missing_transition_baseline_requires_separate_manual_on(self):
        self.connect()
        for field in ("currentEffect", "daily", "effects"):
            value = self.api.data.pop(field)
            self.send("preset", 409, identity=self.store.read()["identities"]["Everyday"])
            self.assertEqual(self.api.writes, [])
            self.assertIsNone(self.service.backup)
            self.api.data[field] = value
        del self.api.data["currentEffect"]
        self.service.edge.pause = lambda _: self.api.data.update(currentEffect=pattern([1]))
        self.send("mode", mode=1)
        self.assertEqual(self.api.writes, [("mode", 1)])

    def test_external_change_during_restore_blocks_replay(self):
        self.api.data["switchState"] = 1
        self.connect()
        self.send("mode", mode=0)
        self.service.edge.pause = lambda _: self.api.data.update(currentEffect=pattern([888]))
        self.send("restore", 409)
        self.send("restore", 409)
        self.assertEqual(self.api.writes, [("mode", 0), ("mode", 1)])
        self.assertEqual(self.api.data["currentEffect"], pattern([888]))

    def test_scheduler_never_retries_interrupted_transition(self):
        self.connect()
        self.send("save", plan=self.plan())
        self.send("arm")
        self.service.edge.pause = lambda _: self.api.data.update(currentEffect=pattern([888]))
        now = datetime(2026, 1, 5, 7, tzinfo=timezone.utc)
        self.service.tick(now)
        self.service.tick(now)
        self.assertIsNone(self.service.armed)
        self.assertEqual(self.api.writes, [("mode", 1)])

    def test_final_readback_rejects_native_drift(self):
        self.api.data["switchState"] = 1
        self.connect()
        self.service.edge.pause = lambda _: self.api.data.update(daily=[dict(enable=True)])
        self.send("native", 409, id=7)
        self.assertEqual(self.api.writes, [("view", 7)])
        self.assertFalse(self.post("status")["canRestore"])

    def test_controller_change_between_mode_and_preview(self):
        self.connect()
        original = self.api.mode
        def concurrent_change(device, mode):
            original(device, mode)
            self.api.data["daily"] = [dict(enable=True)]
        with patch.object(self.api, "mode", side_effect=concurrent_change):
            self.send("preset",409,identity=self.store.read()["identities"]["Everyday"])
        self.assertEqual(self.api.writes,[("mode",1)])
        self.assertFalse(self.post("status")["canRestore"])

    def test_pause_if_schedule_write_fails_and_no_automatic_replay(self):
        self.connect()
        self.send("save",plan=self.plan())
        self.send("arm")
        now=datetime(2026,1,5,7,tzinfo=timezone.utc)
        with patch.object(self.api,"preview",side_effect=TimeoutError()) as attempted:
            self.service.tick(now)
            self.service.tick(now)
            attempted.assert_called_once()
        self.assertIsNone(self.service.armed)
        self.assertIn("uncertain",self.service.note)

    def test_recovery_blocks_edge_and_rejects_stale_plans(self):
        self.connect()
        before=self.post("status")
        self.send("save",plan=self.plan())
        self.send("save",409,actual=before,plan=self.plan())
        self.studio("create",name="New",preset=dict(Colors=["Green"]))
        (self.store.directory/(lib.revision(self.store.read())+".json")).unlink()
        self.start()
        self.api.log.clear()
        self.post("discover",409)
        self.assertFalse(self.api.log)


class EnrollmentTests(unittest.TestCase):
    def test_private_synthetic_enrollment_and_rotation(self):
        from companion_config import save
        from trimlight_edge import credentials
        from contextlib import ExitStack
        with ExitStack() as stack:
            stack.enter_context(patch.object(os,"environ",ENV.copy()))
            if os.name == "nt":
                vault=stack.enter_context(patch("keyring.backends.Windows.WinVaultKeyring")).return_value
                vault.get_password.side_effect=lambda *args:vault.set_password.call_args.args[2]
            else:
                root=Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
                stack.enter_context(patch.object(Path,"home",return_value=root))
            for value in ("synthetic-a","synthetic-b"):
                save(json.dumps(dict(client_id="fixture",client_secret=value)))
                self.assertEqual(credentials(),("fixture",value))
            if os.name != "nt":
                file=root/".config"/"trimlight-companion"/"edge.json"
                self.assertEqual(file.stat().st_mode & 0o777,0o600)
                file.chmod(0o644)
                with self.assertRaises(EdgeError):
                    credentials()
            os.environ["TRIMLIGHT_OFFLINE"]="0"
            with self.assertRaises(OfflineError):
                credentials()
