"""Synthetic, in-process Pi scheduling through the authenticated household API."""
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock
import unittest

import test_v2_live
from v2.engine import Engine
from v2.archives import read_archive


class PiSchedule(unittest.TestCase):
    setUp=test_v2_live.LiveManual.setUp
    step=test_v2_live.LiveManual.step
    post=test_v2_live.LiveManual.post
    login=test_v2_live.LiveManual.login

    def prepare(self):
        self.device.pi_scheduler=True
        self.device.clock_ready=lambda: True
        self.now=datetime(2027,1,1,16,59,tzinfo=timezone.utc)
        self.engine.clock=lambda:self.now
        self.engine.pause=lambda _:None
        self.login("control")
        self.rule=dict(identity=self.ids["CandyCane"],days=list(range(7)),start="17:00",end="23:00",enabled=True)
        self.step("plan",plan=dict(owner="dashboard",zone="UTC",rules=[self.rule]))
        self.device.native_permission=lambda checksum:"accepted"
        self.api.data.update(state=0,currentDatetime=dict(year=27,month=1,day=1,hours=16,minutes=59,seconds=0))
        for rule in self.api.data["daily"]:
            rule.update(effectId=7,repetition=1,startTime=dict(hours=17,minutes=0),endTime=dict(hours=23,minutes=0))
        self.api.data["daily"][0]["enable"]=False
        self.api.data["calendar"]=[]
        self.step("review")
        self.step("timerBackup",confirm=True)
        with self.engine.session() as s:
            copy=read_archive(self.engine.root/"backups"/s["timerBackup"],False)
            self.assertEqual(copy["nativeRules"]["daily"],self.api.data["daily"])
        self.handoff=dict(confirm=True,handoff="PI OWNS LIGHTS")
        self.step("approve",403,confirm=True)
        self.api.data["daily"][0]["enable"]=True
        self.step("review")
        self.step("approve",400,**self.handoff)
        self.api.data["daily"][0]["enable"]=False
        self.step("review")
        self.step("approve",400,**self.handoff)
        self.api.data.update(switchState=0)
        self.api.data["calendar"]=[dict(id=3)]
        self.step("review")
        self.step("approve",400,**self.handoff)
        self.api.data["calendar"]=[]
        self.step("review")
        self.step("approve",**self.handoff)
        self.assertTrue(self.engine.running)
        self.assertFalse(self.api.writes)

    def at(self,h,m=0):
        self.now=self.now.replace(hour=h,minute=m)
        self.engine.tick()
        self.engine.tick()

    def test_live_override_reboot_off_next_day(self):
        self.prepare()
        self.at(17)
        self.assertEqual([x[0] for x in self.api.writes],["mode","preview"])
        self.at(19)
        self.login("control")
        self.step("switch",400,target=2,confirm=True)
        self.step("settings.liveAccess",name="sam",allow=True,confirm=True)
        self.login("control","sam")
        self.step("toggle",403,index=0,enabled=False)
        self.step("pause",403)
        self.step("activate",identity=self.ids["Nebraska"],confirm=True)
        self.engine=Engine(self.engine.root,self.device,lambda:self.now)
        self.at(22)
        self.assertEqual(len(self.api.writes),3)
        with self.engine.session() as s:
            self.assertTrue(s["manual"])
        self.at(23)
        self.assertEqual(self.api.writes[3:],[("mode",0)])
        self.now+=timedelta(days=1)
        self.at(17)
        self.assertEqual([x[0] for x in self.api.writes[4:]],["mode","preview"])

    def test_missed_off(self):
        self.prepare()
        self.at(17)
        self.at(23,2)
        self.assertFalse(self.engine.running)
        self.assertEqual(len(self.api.writes),2)
        with self.engine.session() as s:
            self.assertIn("Missed Off",s["held"])

    def test_outage(self):
        self.prepare()
        self.api.read=Mock(side_effect=TimeoutError)
        self.at(17)
        self.assertEqual(self.api.read.call_count,3)
        self.assertFalse(self.api.writes)
        self.assertFalse(self.engine.running)

    def test_conflict(self):
        self.prepare()
        self.api.data["daily"][0]["enable"]=True
        self.at(17)
        self.assertFalse(self.api.writes)
        self.assertFalse(self.engine.running)

    def test_resume_and_relinquish(self):
        self.prepare()
        self.at(17)
        self.login("control")
        self.step("switch",target=0,confirm=True)
        self.step("resumeNow",400,identity="off",confirm=True)
        self.step("resumeNow",identity=self.rule["identity"],confirm=True)
        self.assertFalse(self.state["manual"])
        self.assertEqual(self.api.writes[-1][0],"preview")
        self.step("pause")
        self.step("switch",target=2,confirm=True)
        self.assertFalse(self.engine.running)
        self.assertEqual(self.api.writes[-1],("mode",2))

    def test_family_grant_and_revocation(self):
        self.prepare()
        self.step("pause")
        self.step("settings.liveAccess",name="sam",allow=True,confirm=True)
        self.step("settings.scheduleAccess",name="sam",allow=True,confirm=True)
        self.login("control","sam")
        self.step("toggle",index=0,enabled=False)
        self.assertFalse(self.state["plan"]["rules"][0]["enabled"])
        self.step("approve",403,**self.handoff)
        self.login("control")
        self.step("settings.liveAccess",name="sam",allow=False,confirm=True)
        self.login("control","sam")
        self.step("toggle",403,index=0,enabled=True)

    def test_uncertain_after_mode_no_repeat(self):
        self.prepare()
        self.api.preview=Mock(side_effect=TimeoutError)
        self.at(17)
        self.assertEqual(self.api.preview.call_count,1)
        self.assertFalse(self.engine.running)
        with self.engine.session() as s:
            self.assertTrue(s["pending"])

    def test_clock_unsynchronized(self):
        self.prepare()
        self.device.clock_ready=lambda:False
        self.at(17)
        self.assertFalse(self.engine.running)
        self.assertFalse(self.api.writes)

    def test_backup_corruption_blocks_reapproval(self):
        self.prepare()
        self.step("pause")
        with self.engine.session() as s:
            (self.engine.root/"backups"/s["timerBackup"]).write_bytes(b"broken")
        self.step("approve",400,**self.handoff)
        self.assertFalse(self.engine.running)
        self.assertFalse(self.api.writes)
