"""Exercise the actual production workflow through HTTP with no controller transport."""
from copy import deepcopy
from datetime import timedelta
import unittest
from unittest.mock import Mock
import test_v2_native
from v2 import production
from v2.engine import Engine


class Production(unittest.TestCase):
    login=test_v2_native.NativeTests.login
    step=test_v2_native.NativeTests.step
    post=test_v2_native.NativeTests.post
    write=test_v2_native.NativeTests.write
    boundary=test_v2_native.NativeTests.boundary

    def setUp(self):
        test_v2_native.NativeTests.setUp(self)
        with self.engine.session() as s:
            s["hostApproval"]="board"
            s["users"]["sam"].update(liveAccess=True,scheduleAccess=True)
            self.engine.save(s)
        self.login("control")
        self.step("review")
        self.api.log.clear()
        self.plan=deepcopy(self.state["plan"])

    def test_parity_manual_override_restart(self):
        self.step("plan",plan=self.plan,automatic=True)
        self.assertTrue(self.state["authority"])
        self.assertFalse(self.api.writes)
        self.boundary(17)
        self.assertEqual([x[0] for x in self.api.writes],["mode","preview"])
        self.login("control","sam")
        self.step("activate",confirm=True,identity=self.ids["Nebraska"])
        self.engine=Engine(self.engine.root,self.device,lambda:self.now)
        production.maintain(self.engine,True)
        self.boundary(19)
        self.assertEqual(len(self.api.writes),3)
        self.boundary(23)
        self.assertEqual(self.api.writes[-1],("mode",0))
        self.assertEqual(self.api.data["daily"],self.original["daily"])
        self.api._request.assert_not_called()

    def test_timer_native_direct_and_adjust(self):
        self.step("switch",target=2,confirm=True)
        self.login("control","sam")
        native=self.state["native"][0]
        self.assertEqual(native["preview"]["pixels"][0]["color"],0x123456)
        self.step("activate",identity=native["scheduleID"],confirm=True)
        self.assertEqual(self.api.writes[-2:],[("mode",1),("view",7)])
        self.step("activate",adjust=True,movement=5,brightness=130,speed=90,confirm=True)
        self.assertEqual(self.api.writes[-1][1]["mode"],5)
        self.step("create",playback=True,name="New version",shared=False)
        self.assertEqual(self.state["record"]["document"]["presets"]["New version"]["Speed"],90)
        self.assertEqual(self.api.data["effects"],self.original["effects"])
        self.step("switch",403,target=2,confirm=True)
        self.step("automatic",403,confirm=True)
        self.assertNotIn("diagnostics",self.state)

    def test_reconnect_current(self):
        self.step("automatic",confirm=True)
        self.api.online=False
        self.boundary(17)
        self.assertTrue(self.engine.running)
        self.assertFalse(self.api.writes)
        self.api.online=True
        self.now+=timedelta(minutes=12)
        self.engine.tick()
        self.assertEqual([x[0] for x in self.api.writes],["mode","preview"])
        self.login("control")
        self.assertEqual(self.state["connection"],"Connected")

    def test_reconnect_after_end(self):
        self.step("automatic",confirm=True)
        self.api.data["switchState"]=1
        self.api.online=False
        self.boundary(17)
        self.api.online=True
        self.boundary(23)
        self.assertEqual(self.api.writes,[("mode",0)])

    def test_active_edit_and_toggle(self):
        self.step("automatic",confirm=True)
        self.boundary(17)
        self.login("control")
        self.plan["rules"][0]["identity"]=self.ids["Nebraska"]
        self.step("plan",plan=self.plan)
        self.assertEqual(len(self.api.writes),3)
        self.login("control","sam")
        self.step("toggle",index=0,enabled=False)
        self.assertEqual(self.api.writes[-1],("mode",0))
        self.step("toggle",index=0,enabled=True)
        self.assertEqual(len(self.api.writes),6)
        self.step("plan",403,plan=self.plan)

    def test_timer_reclaim(self):
        self.step("automatic",confirm=True)
        self.step("returnTimer",confirm=True)
        self.assertFalse(self.state["authority"])
        self.step("activate",identity=self.ids["Nebraska"],confirm=True)
        self.assertTrue(self.state["authority"])
        self.assertEqual(self.api.writes[-2],("mode",1))

    def test_match_after_ambiguous_preview(self):
        self.step("automatic",confirm=True)
        send=self.api.preview
        def lost(*args):
            send(*args)
            raise TimeoutError("never export")
        self.api.preview=Mock(side_effect=lost)
        self.boundary(17)
        self.assertTrue(self.engine.running)
        production.maintain(self.engine)
        self.login("control")
        self.assertTrue(self.state["authority"])
        self.assertFalse(self.state["pending"])
        self.assertNotIn("never export",str(self.state["diagnostics"]))
        self.api.preview.assert_called_once()

    def test_ambiguous_mode_no_effect(self):
        self.step("automatic",confirm=True)
        self.api.mode=Mock(side_effect=TimeoutError())
        self.boundary(17)
        production.maintain(self.engine)
        self.login("control")
        self.assertTrue(self.state["pending"])
        self.assertTrue(self.state["authority"])
        self.assertTrue(self.state["pending"])
        self.api.mode.assert_called_once()
        self.assertFalse(self.api.writes)

    def test_delayed_mode_read_only_recovery(self):
        self.step("automatic",confirm=True)
        read=self.api.read
        def offline(device):
            if self.api.writes:
                raise TimeoutError("synthetic")
            return read(device)
        self.api.read=offline
        self.boundary(17)
        self.assertEqual(self.api.writes,[("mode",1)])
        self.api.read=read
        self.now+=timedelta(minutes=12)
        production.maintain(self.engine)
        self.engine.tick()
        self.assertEqual([w[0] for w in self.api.writes],["mode","preview"])
        self.assertTrue(self.engine.running)

    def test_changed_playback_blocks_continuation(self):
        self.step("automatic",confirm=True)
        read=self.api.read
        def offline(device):
            if self.api.writes:
                raise TimeoutError()
            return read(device)
        self.api.read=offline
        self.boundary(17)
        self.api.read=read
        self.api.data["currentEffect"]["brightness"]-=1
        production.maintain(self.engine)
        self.engine.tick()
        self.assertTrue(self.engine.running)
        self.login("control")
        self.assertTrue(self.state["pending"])
        self.assertEqual(self.api.writes,[("mode",1)])

    def test_active_definition_and_unrelated_edits(self):
        self.step("automatic",confirm=True)
        self.boundary(17)
        self.login("control")
        self.step("activate",confirm=True,identity=self.ids["Nebraska"])
        self.plan["rules"].append(dict(self.plan["rules"][0],start="01:00",end="02:00"))
        self.step("plan",plan=self.plan)
        self.assertEqual(len(self.api.writes),3)
        self.assertTrue(self.state["manual"])
        raw=self.state["record"]["document"]["presets"]["CandyCane"]
        self.step("edit",source="CandyCane",name="CandyCane",shared=True,
                  definition=dict(raw,Brightness=140),confirmSchedule=True)
        self.assertEqual(self.api.writes[-1][1]["brightness"],140)
        self.assertFalse(self.state["manual"])
        self.assertEqual(len(self.api.writes),4)

    def test_coincident_timer_boundary_and_restart(self):
        self.step("switch",target=2,confirm=True)
        self.step("automatic",confirm=True)
        self.api.log.clear()
        self.boundary(17)
        self.assertEqual([w[0] for w in self.api.writes],["mode","preview"])
        self.engine=Engine(self.engine.root,self.device,lambda:self.now)
        production.maintain(self.engine,True)
        self.engine.tick()
        self.assertEqual(len(self.api.writes),2)
        self.assertTrue(self.engine.running)
        self.assertEqual(self.api.data["daily"],self.original["daily"])

    def test_external_stale_relative_change_and_fresh_absolute(self):
        self.step("activate",identity=self.ids["Nebraska"],confirm=True)
        self.api.data["currentEffect"]["brightness"]=80
        self.step("activate",400,adjust=True,brightness=150,confirm=True)
        self.assertEqual(len(self.api.writes),2)
        self.step("activate",identity=self.ids["CandyCane"],confirm=True)
        self.assertEqual(len(self.api.writes),3)
        self.api.data["daily"][0]["enable"]=False
        self.step("activate",400,identity=self.ids["Nebraska"],confirm=True)
        self.assertEqual(len(self.api.writes),3)

    def test_stale_concurrent_plan(self):
        self.step("automatic",confirm=True)
        rev=self.state["revision"]
        self.step("toggle",index=0,enabled=False)
        response=self.post("plan",plan=self.plan,revision=rev)
        self.assertEqual(response.status_code,409)
        self.assertFalse(self.state["plan"]["rules"][0]["enabled"])
        self.boundary(17)
        self.assertFalse(self.api.writes)

    def test_expired_window_recovery_after_restart(self):
        self.step("automatic",confirm=True)
        self.api.online=False
        self.boundary(17)
        self.engine=Engine(self.engine.root,self.device,lambda:self.now)
        self.api.online=True
        self.api.data.update(switchState=1)
        self.boundary(23)
        self.assertEqual(self.api.writes,[("mode",0)])
        self.assertTrue(self.engine.running)

    def test_incomplete_native_preview(self):
        self.api.data["effects"].append(dict(name="Partial",id=8,category=1))
        self.step("review")
        entry=next(x for x in self.state["native"] if x["id"]==8)
        self.assertFalse(entry["playable"])
        self.assertNotIn("preview",entry)
        self.assertFalse(self.api.writes)

    def test_background_1750_off_to_preset(self):
        from concurrent.futures import ThreadPoolExecutor
        self.plan["rules"][0].update(start="17:50",end="18:00",name="Synthetic window")
        self.step("plan",plan=self.plan,automatic=True)
        self.now=self.now.replace(hour=17,minute=50)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _:self.engine.tick(),range(2)))
        self.assertEqual([w[0] for w in self.api.writes],["mode","preview"])
        self.assertEqual(self.api.data["daily"],self.original["daily"])
        self.login("control")
        self.assertNotIn("Synthetic window",str(self.state["diagnostics"]))
        self.assertTrue(self.state["authority"])

    def test_rename_does_not_replace_override(self):
        self.step("automatic",confirm=True)
        self.boundary(17)
        self.login("control")
        self.step("activate",confirm=True,identity=self.ids["Nebraska"])
        self.plan["rules"][0]["name"]="Updated label"
        self.step("plan",plan=self.plan)
        self.assertTrue(self.state["manual"])
        self.assertEqual(len(self.api.writes),3)

    def test_december_21_production_sequence(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from v2.engine import UTC
        def at(h,m=0,day=21):
            self.now=datetime(2026,12,day,h,m,tzinfo=ZoneInfo("America/Chicago")).astimezone(UTC)
        at(6,50)
        with self.engine.session() as s:
            s["cursor"]=self.now.timestamp()
            self.engine.save(s)
        self.login("control")
        self.step("switch",target=1,confirm=True)
        self.plan["zone"]="America/Chicago"
        self.plan["rules"].append(dict(self.plan["rules"][0],start="06:53",end="06:55"))
        self.step("plan",plan=self.plan,automatic=True)
        self.api.log.clear()
        at(6,53)
        self.engine.tick()
        at(6,55)
        self.engine.tick()
        self.assertEqual([x[0] for x in self.api.writes],["preview","mode"])
        self.login("control")
        at(9,10)
        self.step("activate",identity=self.ids["Nebraska"],confirm=True)
        at(9,12)
        self.step("switch",target=0,confirm=True)
        self.step("plan",plan=self.plan)
        mode=self.api.mode
        self.api.mode=Mock()
        self.api.log.clear()
        at(17)
        self.engine.tick()
        for minute in (1,3,5,7):
            at(17,minute)
            production.maintain(self.engine)
            self.engine.tick()
        # Two independently reviewed attempts, then waiting for backoff.
        self.assertEqual(self.api.mode.call_count,2)
        self.assertFalse(self.api.writes)
        self.api.mode=mode
        self.login("control")
        self.assertTrue(self.state["authority"])
        self.assertFalse(self.state["pending"])
        self.assertIn("unchanged prior mode",str(self.state["history"]))
        at(17,46)
        self.step("switch",target=1,confirm=True)
        self.step("activate",identity=self.ids["Nebraska"],confirm=True)
        self.step("activate",adjust=True,brightness=120,confirm=True)
        self.step("activate",adjust=True,movement=5,speed=60,confirm=True)
        self.assertTrue(self.state["manual"])
        self.assertIn("Manual override",str(self.state["diagnostics"]))
        self.engine=Engine(self.engine.root,self.device,lambda:self.now)
        production.maintain(self.engine,True)
        at(23)
        self.engine.tick()
        self.assertEqual(self.api.writes[-1],("mode",0))
        at(6,53,22)
        self.engine.tick()
        self.assertEqual([x[0] for x in self.api.writes[-2:]],["mode","preview"])
        self.assertEqual(self.original["daily"],self.api.data["daily"])

    def area_preview(self,areas,movement=0):
        res=self.post("areaPreview",areas=areas,movement=movement,revision=self.state["revision"])
        self.assertEqual(res.status_code,200,res.get_json())
        return res.get_json()

    def test_family_areas_exact_multi_reset_save_and_expiry(self):
        self.step("automatic",confirm=True)
        self.boundary(17)
        self.login("control","sam")
        native=self.state["native"][0]["scheduleID"]
        self.step("activate",identity=native,confirm=True)
        doc=deepcopy(self.state["record"]["document"])
        first=[dict(count=3,color="#ff0000"),dict(count=2,color="#000000")]
        patches={"0":first,"1":[dict(count=1,color="#0000ff")]}
        frame=self.area_preview(patches)
        self.assertTrue(frame["compatible"])
        zones=doc["zones"]
        expected=[0x123456]*387
        for i in range(zones[0]["Count"]):
            expected[i]=0xff0000 if i%5<3 else 0
        for i in range(zones[1]["Start"]-1,zones[1]["End"]):
            expected[i]=255
        self.assertEqual(frame["baseFrame"],expected)
        self.step("areaApply",areas=patches,movement=0,confirm=True)
        self.assertTrue(self.state["authority"])
        self.assertTrue(self.state["manual"])
        self.assertEqual(self.state["areaChanges"],patches)
        from v2.designer import decode_static
        self.assertEqual(decode_static(self.api.data["currentEffect"],387),expected)
        self.step("areaSave",areas=patches,movement=0,name="Peaks")
        self.assertIn("Peaks",self.state["record"]["document"]["presets"])
        self.step("areaApply",areas={"1":patches["1"]},movement=1,confirm=True)
        self.assertEqual(self.api.data["currentEffect"]["mode"],1)
        self.assertEqual(self.api.data["currentEffect"]["pixels"][0]["color"],0x123456)
        self.step("areaApply",areas={},movement=0,confirm=True)
        self.assertEqual(self.state["areaChanges"],{})
        self.assertEqual(self.api.data["currentEffect"]["pixels"][0]["color"],0x123456)
        self.step("areaApply",areas=patches,movement=0,confirm=True)
        self.boundary(23)
        self.login("control","sam")
        self.assertEqual(self.state["areaChanges"],{})
        self.assertEqual(self.api.data["switchState"],0)
        self.assertEqual(self.api.data["effects"],self.original["effects"])
        self.assertEqual(self.state["record"]["document"]["presets"]["CandyCane"],doc["presets"]["CandyCane"])

    def test_complex_candycane_no_approximation(self):
        self.step("activate",identity=self.ids["CandyCane"],confirm=True)
        self.api.log.clear()
        patches={str(i):[dict(count=1,color="#000000"),dict(count=1,color="#00ffff")] for i in (0,1,2,17)}
        result=self.area_preview(patches)
        self.assertGreater(result["segments"],30)
        self.assertFalse(result["compatible"])
        self.step("areaApply",400,areas=patches,movement=0,confirm=True)
        self.step("areaSave",areas=patches,movement=0,name="Preview peaks")
        self.assertIn(self.state["record"]["identities"]["Preview peaks"],self.state["simulationOnly"])
        self.assertFalse(self.api.writes)
        self.step("areaApply",403,areas={},movement=0,confirm=False)
        self.step("areaApply",400,areas={"-1":patches["17"]},movement=0,confirm=True)
        self.login("observe")
        self.step("areaApply",403,areas={},movement=0,confirm=True)

    def test_boundary_reassesses_unresolved_manual(self):
        self.step("automatic",confirm=True)
        self.boundary(17)
        self.login("control")
        self.api.preview=Mock(side_effect=TimeoutError())
        self.step("activate",identity=self.ids["Nebraska"],confirm=True)
        self.assertTrue(self.state["pending"])
        self.assertTrue(self.state["scheduler"]["authorized"])
        self.assertNotEqual(self.state["scheduler"]["health"],"Active")
        self.boundary(23)
        self.api.preview.assert_called_once()
        self.assertEqual(self.api.writes[-1],("mode",0))
        self.login("control")
        self.assertEqual(self.state["scheduler"]["health"],"Active")
        self.assertFalse(self.state["pending"])

    def test_grant_after_reconcile_and_explicit_pause(self):
        self.step("automatic",confirm=True)
        self.api.mode=Mock(side_effect=TimeoutError())
        self.boundary(17)
        self.login("control")
        self.step("review")
        self.step("reconcile",confirm=True)
        self.assertTrue(self.state["authority"])
        # bd1add5 reconciled playback but dropped only the run flag.
        with self.engine.session() as s:
            s["authority"]=False
            self.engine.save(s)
        self.engine=Engine(self.engine.root,self.device,lambda:self.now)
        self.assertTrue(self.engine.running)
        self.login("control")
        self.step("pause")
        self.engine=Engine(self.engine.root,self.device,lambda:self.now)
        self.boundary(23)
        self.assertFalse(self.engine.running)
        self.login("control")
        self.assertFalse(self.state["scheduler"]["authorized"])

    def test_heartbeat_and_safe_diagnostics(self):
        self.step("automatic",confirm=True)
        self.boundary(17)
        self.login("control")
        self.step("activate",identity=self.ids["Nebraska"],confirm=True)
        info=self.state["scheduler"]
        self.assertEqual(info["health"],"Active")
        self.assertEqual(info["enabled"],1)
        self.assertEqual(info["overrideUntil"],self.state["next"]["time"])
        self.assertEqual(info["next"]["action"],"Off")
        self.assertIn("API accepted",str(self.state["diagnostics"]))
        self.assertNotIn("mock-device",str(info))
        self.now+=timedelta(minutes=3)
        self.login("control")
        self.assertEqual(self.state["scheduler"]["health"],"Worker heartbeat missing")

    def test_solar_restart_edit_override_and_end(self):
        from datetime import datetime
        from v2.engine import UTC
        self.now=datetime(2027,1,1,20,tzinfo=UTC)
        self.plan.update(zone="America/Chicago",location=dict(latitude=41.88,longitude=-87.63))
        rule=self.plan["rules"][0]
        rule.update(startSolar="sunset",startOffset=-17,endSolar="sunrise",endOffset=8)
        self.step("plan",plan=self.plan,automatic=True)
        window=self.state["weekWindows"][0]
        self.assertEqual(self.state["next"]["time"],window["start"])
        self.now=datetime.fromisoformat(window["start"]).astimezone(UTC)
        self.engine.tick()
        self.login("control")
        self.assertEqual(self.state["activeIdentity"],rule["identity"])
        rule.update(identity=self.ids["Nebraska"],startOffset=-22)
        self.step("plan",plan=self.plan)
        self.assertEqual(self.state["activeIdentity"],rule["identity"])
        self.assertEqual(self.state["next"]["time"],window["end"])
        self.login("control","sam")
        self.assertNotIn("location",self.state["plan"])
        self.step("activate",identity=self.ids["CandyCane"],confirm=True)
        self.assertEqual(self.state["scheduler"]["overrideUntil"],window["end"])
        self.api.log.clear()
        self.engine=Engine(self.engine.root,self.device,lambda:self.now)
        production.maintain(self.engine,True)
        self.now+=timedelta(hours=2)
        self.engine.tick()
        self.assertFalse(self.api.writes)
        self.now=datetime.fromisoformat(window["end"]).astimezone(UTC)
        self.engine.tick()
        self.assertEqual(self.api.writes,[("mode",0)])
        self.login("control")
        self.assertTrue(self.state["scheduler"]["authorized"])
        self.assertEqual(self.state["plan"]["location"],self.plan["location"])

    def test_family_reusable_groups_from_off_and_next_boundary(self):
        self.step("automatic",confirm=True)
        self.step("settings.shortcut",name="Peaks",groups=[0,2])
        self.step("settings.shortcut",name="Lower",groups=[1,2])
        self.login("control","sam")
        self.assertTrue(self.state["authority"])
        areas={str(i):[dict(color="#0000ff",count=1)] for i in self.state["shortcuts"][0]["groups"]}
        self.step("areaApply",400,areas={},movement=0,confirm=True)
        self.assertFalse(self.api.writes)
        preview=self.area_preview(areas)
        self.step("areaApply",areas=areas,movement=0,confirm=True)
        self.assertEqual([w[0] for w in self.api.writes],["mode","preview"])
        self.assertTrue(self.state["scheduler"]["override"])
        self.assertEqual(preview["frame"][:49],[255]*20+[0]*29)
        self.boundary(17)
        self.login("control")
        self.assertEqual(self.state["areaChanges"],{})
        self.assertEqual(self.state["activeIdentity"],self.ids["CandyCane"])
        self.assertTrue(self.state["authority"])
        self.assertEqual(self.original["daily"],self.api.data["daily"])

    def cycle(self,minutes=1,startup=False):
        self.now+=timedelta(minutes=minutes)
        if startup:
            self.engine=Engine(self.engine.root,self.device,lambda:self.now,pause=lambda _:None)
        production.maintain(self.engine,startup)
        self.engine.tick()

    def test_autonomous_dec22_without_browser(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from v2.engine import UTC
        zone=ZoneInfo("America/Chicago")
        self.now=datetime(2026,12,22,4,7,tzinfo=zone).astimezone(UTC)
        with self.engine.session() as s:
            s["cursor"]=self.now.timestamp()
            self.engine.save(s)
        self.login("control")
        self.step("switch",target=1,confirm=True)
        self.plan.update(zone=str(zone),rules=[dict(self.plan["rules"][0],start=start,end=end)
            for start,end in [("04:08","04:10"),("06:50","07:00"),("07:12","07:15"),("07:16","07:30")]])
        self.step("plan",plan=self.plan,automatic=True)
        self.api.log.clear()
        mode=self.api.mode
        starts=[]
        def accept(device,n):
            if n:
                starts.append(self.now.astimezone(zone).strftime("%H:%M"))
                if starts[-1] in ("06:50","07:12","07:16"):
                    return
            mode(device,n)
        self.api.mode=accept
        for h,m in [(4,8),(4,10),(6,50),(7,12),(7,16)]:
            self.now=datetime(2026,12,22,h,m,tzinfo=zone).astimezone(UTC)
            self.cycle(0)
            if h==4:
                self.assertEqual(self.api.writes[-1][0],"preview" if m==8 else "mode")
                continue
            with self.engine.session() as s:
                op=s["pending"]["operation"]
                reads=[t for _,i,t in s["diagnostics"] if i==op and "unchanged prior mode" in t and "ACT-03 read " in t]
                self.assertEqual(len(reads),6)
            self.cycle()
            self.assertEqual(self.api.data["switchState"],0)
            self.cycle(startup=h==6)
            self.assertEqual(self.api.data["switchState"],1)
            self.assertEqual(self.api.writes[-1][0],"preview")
            self.cycle(8 if h==6 else 1 if m==12 else 12)
            self.assertEqual(self.api.writes[-1],("mode",0))
        self.assertEqual(starts,["06:50","06:52","07:12","07:14","07:16","07:18"])
        self.assertEqual(self.original["daily"],self.api.data["daily"])

    def test_bounded_persistent_backoff_and_later_off(self):
        self.step("automatic",confirm=True)
        attempts=[]
        self.api.mode=Mock(side_effect=lambda *_:attempts.append((self.now.hour,self.now.minute)))
        self.boundary(17)
        for minute in range(1,26):
            self.cycle(startup=minute in (4,16))
        self.assertEqual(attempts,[(17,0),(17,2),(17,7),(17,22)])
        self.login("control")
        self.assertEqual(self.state["scheduler"]["health"],"Action required")
        self.assertTrue(self.state["authority"])
        self.assertFalse(self.state["pending"])
        self.assertFalse(self.api.writes)
        self.api.data["switchState"]=1
        self.api.mode=type(self.api).mode.__get__(self.api)
        self.boundary(23)
        self.assertEqual(self.api.writes,[("mode",0)])

    def test_delayed_original_during_backoff_only_previews(self):
        self.step("automatic",confirm=True)
        self.api.mode=Mock()
        self.boundary(17)
        for _ in range(4):
            self.cycle()
        self.api.data["switchState"]=1
        self.cycle(3,startup=True)
        self.assertEqual(self.api.mode.call_count,2)
        self.assertEqual([w[0] for w in self.api.writes],["preview"])

    def test_expired_start_and_late_manual_corrected_to_off(self):
        self.plan["rules"][0]["end"]="17:02"
        self.step("plan",plan=self.plan,automatic=True)
        mode=self.api.mode
        self.api.mode=Mock()
        self.boundary(17)
        self.cycle()
        self.cycle()
        self.api.mode.assert_called_once()
        self.assertFalse(self.api.writes)
        self.api.mode=mode
        self.api.data["switchState"]=1
        self.cycle(startup=True)
        self.assertEqual(self.api.writes,[("mode",0)])

    def test_uncertain_delivery_never_resent_and_pause_revokes(self):
        self.step("automatic",confirm=True)
        self.api.mode=Mock(side_effect=TimeoutError())
        self.boundary(17)
        for _ in range(8):
            self.cycle()
        self.api.mode.assert_called_once()
        self.login("control")
        self.step("pause")
        self.cycle(startup=True)
        self.assertFalse(self.engine.running)
        self.api.mode.assert_called_once()

    def test_changed_native_plan_during_correction_blocks_write(self):
        self.step("automatic",confirm=True)
        self.api.mode=Mock()
        self.boundary(17)
        self.cycle()
        self.api.data["daily"][0]["enable"]=not self.api.data["daily"][0]["enable"]
        self.cycle()
        self.api.mode.assert_called_once()
        self.login("control")
        self.assertEqual(self.state["scheduler"]["health"],"Action required")
        self.assertFalse(self.api.writes)

    def test_off_recovery_and_connectivity(self):
        self.step("automatic",confirm=True)
        self.boundary(17)
        mode=self.api.mode
        self.api.mode=Mock()
        self.boundary(23)
        self.api.online=False
        self.cycle()
        self.login("control")
        self.assertEqual(self.state["scheduler"]["health"],"Controller unavailable")
        self.api.online=True
        self.cycle(2)
        self.api.mode.assert_called_once()
        self.api.mode=mode
        self.cycle()
        self.assertEqual(self.api.writes[-1],("mode",0))
        self.assertTrue(self.engine.running)

    def test_solar_group_recovery_and_manual_override(self):
        from datetime import datetime,timezone
        self.now=datetime(2027,1,1,20,tzinfo=timezone.utc)
        draft=dict(whole=False,mode=6,speed=80,brightness=200,areas=[
            dict(name="Peaks",groups=[0,1],offset=3,steps=[
                dict(count=5,color="#ff0000"),dict(count=4,color="#000000")]),
            dict(name="Lower",groups=[2],steps=[dict(count=1,color="#00ff00")])])
        self.step("create",name="Dusk",draft=draft,shared=True)
        key=self.state["record"]["identities"]["Dusk"]
        self.plan.update(zone="America/Chicago",location=dict(latitude=41.88,longitude=-87.63))
        self.plan["rules"][0].update(startSolar="sunset",endSolar="sunrise",identity=key)
        self.step("plan",plan=self.plan,automatic=True)
        window=self.state["weekWindows"][0]
        self.now=datetime.fromisoformat(window["start"]).astimezone(timezone.utc)
        mode=self.api.mode
        self.api.mode=Mock()
        self.cycle(0)
        self.cycle()
        self.api.mode=mode
        self.cycle()
        self.login("control","sam")
        self.assertEqual(self.state["activeIdentity"],key)
        self.assertEqual(self.api.writes[-1][1]["mode"],6)
        self.step("activate",adjust=True,brightness=94,confirm=True)
        self.api.log.clear()
        self.cycle(5,startup=True)
        self.assertFalse(self.api.writes)
        self.now=datetime.fromisoformat(window["end"]).astimezone(timezone.utc)
        self.cycle(0)
        self.assertEqual(self.api.writes,[("mode",0)])

    def test_backoff_cancelled_by_manual_and_pause(self):
        self.step("automatic",confirm=True)
        mode=self.api.mode
        self.api.mode=Mock()
        self.boundary(17)
        for _ in range(4):
            self.cycle()
        self.login("control","sam")
        self.assertEqual(self.state["scheduler"]["health"],"Scheduled action delayed")
        self.api.mode=mode
        self.step("activate",identity=self.ids["Nebraska"],confirm=True)
        self.api.log.clear()
        self.cycle(4,startup=True)
        self.assertFalse(self.api.writes)
        self.boundary(23)
        self.assertEqual(self.api.writes,[("mode",0)])

    def test_dec22_manual_second_read_cancels_correction(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from v2.engine import UTC
        zone=ZoneInfo("America/Chicago")
        self.now=datetime(2026,12,22,7,15,tzinfo=zone).astimezone(UTC)
        with self.engine.session() as s:
            s["cursor"]=self.now.timestamp()
            self.engine.save(s)
        self.login("control")
        self.plan["zone"]="America/Chicago"
        self.plan["rules"][0].update(start="07:16",end="07:30")
        self.step("plan",plan=self.plan,automatic=True)
        mode=self.api.mode
        self.api.mode=Mock()
        self.cycle()
        self.cycle()
        # Review/accept is still available if an administrator chooses to
        # intervene before the autonomous review completes.
        self.login("control")
        self.step("review")
        self.step("reconcile",confirm=True)
        self.assertFalse(self.api.writes)
        self.api.mode.assert_called_once()
        self.api.mode=mode
        read=self.api.read
        def delayed(device):
            data=read(device)
            if self.api.writes==[("mode",1)]:
                data["switchState"]=0
                self.api.read=read
            return data
        self.api.read=delayed
        self.now+=timedelta(minutes=2)
        self.step("activate",identity=self.ids["Nebraska"],confirm=True)
        self.assertIn("ACT-03 read 2 · verified mode 1",str(self.state["diagnostics"]))
        self.cycle(11)
        self.assertEqual([x[0] for x in self.api.writes],["mode","preview","mode"])
        self.assertEqual(self.api.writes[-1],("mode",0))

    def test_pause_during_approved_backoff_cancels_repair(self):
        self.step("automatic",confirm=True)
        self.api.mode=Mock()
        self.boundary(17)
        for _ in range(4):
            self.cycle()
        self.login("control")
        self.assertEqual(self.state["scheduler"]["correction"],2)
        self.step("pause")
        self.cycle(30,startup=True)
        self.assertFalse(self.engine.running)
        self.assertEqual(self.api.mode.call_count,2)
        self.assertFalse(self.api.writes)
