"""No transport. Exercise the production household API with synthetic Edge data."""
from copy import deepcopy
from datetime import datetime, timezone
import unittest
from unittest.mock import Mock, patch
import test_v2_live
from v2 import native, pi
from v2.engine import Engine


class NativeTests(unittest.TestCase):
    step=test_v2_live.LiveManual.step
    login=test_v2_live.LiveManual.login
    post=test_v2_live.LiveManual.post

    def setUp(self):
        test_v2_live.LiveManual.setUp(self)
        self.window=None
        self.device.pi_scheduler=True
        self.device.clock_ready=lambda:True
        self.device.native_permission=lambda checksum:self.window
        self.now=datetime(2027,1,1,16,59,tzinfo=timezone.utc)
        self.engine.clock=lambda:self.now
        self.engine.pause=lambda _:None
        self.api.data.update(state=0,currentDatetime=dict(year=27,month=1,day=1,hours=16,minutes=59,seconds=0),calendar=[])
        for r in self.api.data["daily"]:
            r.update(effectId=7,repetition=1,startTime=dict(hours=17,minutes=0),endTime=dict(hours=23,minutes=0))
        self.original=deepcopy(self.api.data)
        self.api._request=Mock(side_effect=self.write)
        self.login("control")
        self.step("review")
        self.step("plan",plan=dict(owner="dashboard",zone="UTC",rules=[dict(identity=self.ids["CandyCane"],
                  days=list(range(7)),start="17:00",end="23:00",enabled=True)]))
        self.step("timerBackup",confirm=True)
        self.step("switch",target=0,confirm=True)
        self.handoff=dict(confirm=True,handoff="PI OWNS LIGHTS")

    def write(self,endpoint,device,body):
        self.assertEqual((endpoint,device),("device/daily/save","mock-device"))
        row=deepcopy(body)
        self.assertEqual(row.pop("currentDate"),dict(month=1,day=1))
        self.api.data["daily"][row["id"]]=row

    def proposal(self,slot=0):
        r=self.post("nativePreview",slot=slot,revision=self.state["revision"])
        self.assertEqual(r.status_code,200,r.get_json())
        p=r.get_json()
        before=self.api.data["daily"][slot]
        self.assertEqual(p["body"],dict(before,enable=not before["enable"],currentDate=dict(month=1,day=1)))
        return dict(slot=slot,confirm=p["phrase"],token=p["token"])

    def change(self,slot=0):
        self.step("nativeApply",**self.proposal(slot))
        self.step("review")

    def test_round_trip_and_ownership(self):
        self.step("nativePreview",400,slot=0)
        self.window="accepted"
        self.step("nativePreview",400,slot=0)
        self.window="test"
        self.change()
        self.step("switch",403,target=2,confirm=True)
        self.step("timerBackup",409,confirm=True)
        self.step("nativePreview",400,slot=1)
        self.window="accepted"
        self.step("approve",400,**self.handoff)
        self.window="test"
        self.change()
        self.assertEqual(self.state["timers"]["proof"],[0])
        self.assertEqual(self.api.data["daily"],self.original["daily"])
        self.window="accepted"
        self.change()
        self.step("approve",**self.handoff)
        self.assertEqual(self.state["ownership"],"Raspberry Pi")
        self.step("nativePreview",400,slot=0)
        self.step("pause")
        self.change()
        self.step("switch",target=2,confirm=True)
        self.step("review")
        self.step("nativeFinish",confirm=True)
        self.assertEqual(self.state["ownership"],"Native Controller")
        self.assertEqual(self.api.data,self.original)
        self.assertEqual(self.api._request.call_count,4)

    def test_disabled_slot_and_stale_proposal(self):
        self.window="test"
        p=self.proposal(1)
        self.step("review")
        self.step("nativeApply",400,**p)
        self.api._request.assert_not_called()
        self.change(1)
        self.assertTrue(self.api.data["daily"][1]["enable"])
        self.change(1)
        self.assertEqual(self.api.data["daily"],self.original["daily"])

    def test_ambiguous_after_delivery_restart(self):
        self.window="test"
        def lost(*args):
            self.write(*args)
            raise TimeoutError
        self.api._request.side_effect=lost
        self.change()
        self.engine=Engine(self.engine.root,self.device,lambda:self.now,lambda _:None)
        self.login("control")
        self.assertEqual(self.state["ownership"],"Recovery Required")
        self.step("nativePreview",400,slot=0)
        self.step("switch",409,target=1,confirm=True)
        self.step("nativeResolve",confirm="CHECKED INDEPENDENTLY")
        self.assertEqual(self.api._request.call_count,1)
        self.api._request.side_effect=self.write
        self.step("review")
        self.change()
        self.assertEqual(self.state["timers"]["proof"],[])

    def test_ack_without_change(self):
        self.window="test"
        self.api._request.side_effect=None
        self.change()
        self.assertTrue(self.state["timers"]["pending"])
        self.step("nativeResolve",400,confirm=True)
        self.step("nativeResolve",confirm="CHECKED INDEPENDENTLY")
        self.assertFalse(self.state["timers"]["changed"])
        self.assertEqual(self.api._request.call_count,1)

    def test_external_change(self):
        self.window="test"
        def drift(*args):
            self.write(*args)
            self.api.data["daily"][1]["repetition"]=2
        self.api._request.side_effect=drift
        self.change()
        self.step("nativeResolve",400,confirm="CHECKED INDEPENDENTLY")
        self.assertTrue(self.state["timers"]["pending"])
        self.assertEqual(self.api._request.call_count,1)

    def test_family_observation_and_clock(self):
        self.window="test"
        self.login("control","sam")
        self.assertNotIn("timers",self.state)
        for op in ("nativePreview","nativeApply","nativeResolve","nativeFinish","timerBackup"):
            self.step(op,403,slot=0)
        self.login("observe")
        self.step("nativePreview",403,slot=0)
        self.login("control")
        self.device.clock_ready=lambda:False
        self.step("nativePreview",400,slot=0)
        self.device.clock_ready=lambda:True
        self.api.data["currentDatetime"]["hours"]=15
        self.step("nativePreview",400,slot=0)
        self.api._request.assert_not_called()

    def test_calendar_unknown_field_and_identity(self):
        self.window="test"
        p=self.proposal()
        with patch.object(self.api,"discover",return_value={}):
            self.step("nativeApply",400,**p)
        self.api.data["calendar"]=[dict(id=0)]
        self.step("review")
        self.step("nativePreview",400,slot=0)
        self.api.data["calendar"]=[]
        self.api.data["daily"][0]["extra"]=1
        self.step("review")
        self.step("nativePreview",400,slot=0)
        self.api._request.assert_not_called()

    def test_backup_and_time_window(self):
        self.window="test"
        file=self.engine.root/"backups"/self.state["timers"]["backup"]
        with patch.object(pi,"ROOT",self.engine.root.parent),patch("builtins.print") as out:
            pi.main(["native-export"])
            self.assertEqual(out.call_args.args[0],file)
        with patch.object(native,"WINDOW") as window,patch("time.time",return_value=1800):
            window.lstat.return_value=Mock(st_mode=0o100640,st_uid=0,st_mtime=1000)
            window.read_text.return_value="test key"
            self.assertEqual(native.permission("key"),"test" if native.os.name=="posix" else None)
            window.lstat.return_value.st_mtime=900
            self.assertIsNone(native.permission("key"))
        file.write_text("{}")
        self.step("nativePreview",400,slot=0)
        self.api._request.assert_not_called()

    if native.os.name=="posix":
        def test_private_recovery_missing_file_only(self):
            import io
            import trimlight_library as lib
            file=self.engine.root/"backups"/self.state["timers"]["backup"]
            original=file.read_bytes()
            root=self.engine.root.parent
            with self.assertRaises(lib.LibraryError):
                pi.recover_native_file(root,io.BytesIO(original))
            file.unlink()
            with self.assertRaises(lib.LibraryError):
                pi.recover_native_file(root,io.BytesIO(b"{}"))
            self.assertFalse(file.exists())
            pi.recover_native_file(root,io.BytesIO(original))
            self.assertEqual(file.read_bytes(),original)
            self.api._request.assert_not_called()

    def test_competing_admin_requests(self):
        from concurrent.futures import ThreadPoolExecutor
        self.window="test"
        revision=self.state["revision"]
        proposal=self.proposal()
        clients=[]
        for _ in range(2):
            self.login("control")
            clients.append((self.client,self.headers))
        def apply(pair):
            client,headers=pair
            return client.post("/api",base_url=test_v2_live.ORIGIN,headers=headers,
                    json=dict(op="nativeApply",revision=revision,**proposal)).status_code
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(apply,clients)),[200,409])
        self.assertEqual(self.api._request.call_count,1)

    def test_local_midnight_and_zone(self):
        data=deepcopy(self.original)
        data["currentDatetime"].update(year=26,month=12,day=31,hours=23,minutes=59)
        utc=self.now.replace(hour=5)
        self.assertEqual(native.payload(data,0,False,utc,"America/Chicago")["currentDate"],dict(month=12,day=31))
        with self.assertRaises(ValueError):
            native.payload(data,0,False,utc.replace(hour=6,minute=0),"America/Chicago")

    def enable_primary(self):
        self.step("switch",target=2,confirm=True)
        self.step("review")
        self.consent=dict(confirm=True,handoff="ISOLATION VERIFIED")
        self.step("primary",400,**self.consent)
        with self.engine.session() as s:
            s["hostApproval"]="synthetic-pi"
            self.engine.save(s)
        self.login("control")
        self.step("primary",400,**self.handoff)
        self.step("primary",**self.consent)
        self.assertTrue(self.engine.running)
        self.api.log.clear()

    def boundary(self,hour):
        self.now=self.now.replace(hour=hour,minute=0)
        self.engine.tick()
        self.engine.tick()

    def test_primary_timer_override_reboot_and_return(self):
        from datetime import timedelta
        self.enable_primary()
        start=len(self.api.writes)
        self.boundary(17)
        self.assertEqual([w[0] for w in self.api.writes[start:]],["mode","preview"])
        self.boundary(19)
        self.login("control")
        self.step("settings.liveAccess",name="sam",allow=True,confirm=True)
        self.login("control","sam")
        self.step("returnTimer",403,confirm=True)
        self.step("activate",identity=self.ids["Nebraska"],confirm=True)
        self.engine=Engine(self.engine.root,self.device,lambda:self.now,lambda _:None)
        self.boundary(22)
        self.assertEqual(len(self.api.writes),start+3)
        self.boundary(23)
        self.assertEqual(self.api.writes[-1],("mode",0))
        self.now+=timedelta(days=1)
        self.api.data["switchState"]=2
        self.login("control")
        self.step("review")
        self.assertTrue(self.state["authority"])
        self.boundary(17)
        self.assertEqual([w[0] for w in self.api.writes[-2:]],["mode","preview"])
        self.login("control")
        self.step("returnTimer",confirm=True)
        self.assertFalse(self.engine.running)
        self.assertEqual(self.api.writes[-1],("mode",2))
        self.boundary(23)
        self.assertEqual(self.api.writes[-1],("mode",2))
        self.assertEqual(self.api.data["daily"],self.original["daily"])
        self.api._request.assert_not_called()

    def test_primary_drift_pauses(self):
        self.enable_primary()
        before=deepcopy(self.api.writes)
        self.api.data["daily"][0]["enable"]=False
        self.boundary(17)
        self.assertFalse(self.engine.running)
        self.assertEqual(self.api.writes,before)

    def test_primary_ambiguous_no_retry(self):
        self.enable_primary()
        self.api.mode=Mock(side_effect=TimeoutError)
        self.boundary(17)
        self.engine=Engine(self.engine.root,self.device,lambda:self.now,lambda _:None)
        self.boundary(23)
        self.assertFalse(self.engine.running)
        self.api.mode.assert_called_once()
        self.login("control")
        self.assertTrue(self.state["pending"])

    def test_primary_pause_resume_and_timer_off(self):
        self.enable_primary()
        self.step("pause")
        self.step("primary",**self.consent)
        self.boundary(17)
        self.api.data["switchState"]=2
        self.boundary(23)
        self.assertEqual(self.api.writes[-1],("mode",0))
        self.assertTrue(self.engine.running)
        self.api._request.assert_not_called()

    def test_failed_release_cannot_reclaim(self):
        self.enable_primary()
        self.boundary(17)
        self.login("control")
        self.api.mode=Mock(side_effect=TimeoutError)
        self.step("returnTimer",confirm=True)
        self.assertTrue(self.state["pending"])
        self.assertFalse(self.state["authority"])
        self.engine=Engine(self.engine.root,self.device,lambda:self.now,lambda _:None)
        self.boundary(23)
        self.api.mode.assert_called_once()

    def test_racing_manual_transition(self):
        self.enable_primary()
        def race(device,mode):
            self.api.data.update(switchState=mode)
            self.api.data["currentEffect"]["brightness"]=77
        self.api.mode=Mock(side_effect=race)
        self.api.preview=Mock()
        self.boundary(17)
        self.api.preview.assert_not_called()
        self.api.mode.assert_called_once()
        self.assertFalse(self.engine.running)

    def test_primary_second_read_and_stale_resume(self):
        self.enable_primary()
        self.api.data["switchState"]=0
        self.step("resumeNow",400,identity="off",confirm=True)
        first=deepcopy(self.api.data)
        self.api.read=Mock(side_effect=[first,dict(first,switchState=2)])
        self.boundary(17)
        self.assertFalse(self.engine.running)
        self.assertFalse(self.api.writes)

    def test_primary_offline_missed_off(self):
        self.enable_primary()
        self.boundary(17)
        self.api.read=Mock(side_effect=TimeoutError)
        self.boundary(23)
        self.assertEqual(self.api.read.call_count,3)
        self.login("control")
        self.assertIn("Off unconfirmed",self.state["scheduleFault"])
        self.assertFalse(self.engine.running)
