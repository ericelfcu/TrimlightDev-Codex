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
        self.assertFalse(self.engine.running)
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
        self.assertFalse(self.state["authority"])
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
        self.assertFalse(self.engine.running)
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
