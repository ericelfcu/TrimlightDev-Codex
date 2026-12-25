"""Deterministic practice-case acceptance. No credentials, network or wall-time waits."""
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from multiprocessing import get_context
from pathlib import Path
import tempfile
import unittest

from werkzeug.exceptions import Forbidden
from v2 import scheduling as sched
from v2.engine import Engine, digest, events
from v2.platform import Simulator, SIM
import trimlight_library as lib

UTC=timezone.utc


def worker(root,instant):
    Engine(root,Simulator(),clock=lambda:instant).tick()


class ScheduleAcceptance(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()/"db"
        self.clock=datetime(2026,12,20,16,59,tzinfo=UTC)
        self.engine=Engine(self.root,Simulator(),clock=lambda:self.clock)
        record=lib.snapshot(lib.samples())
        self.identity=next(iter(record["identities"].values()))
        self.rule=dict(identity=self.identity,days=list(range(7)),start="17:00",
                       end="23:00",enabled=True,name="Laura 1")
        self.plan=dict(owner="native",zone="UTC",rules=[self.rule])
        with self.engine.session() as s:
            s.update(pin=SIM,plan=self.plan,record=record,
                     users={"alice":{"admin":True},"bob":{"admin":False}},
                     review=digest(s["simulated"]))
            self.engine.save(s)

    def command(self, op="approve", user="alice", mode="practice", **data):
        with self.engine.session() as s:
            return sched.command(self.engine,s,dict(op=op,confirm=True,**data),user,mode)

    def test_practice_ownership_manual_restart_off_and_next_day(self):
        for mode in ("observe","control"):
            with self.assertRaises(Forbidden):
                self.command(mode=mode)
        with self.assertRaises(Forbidden):
            self.command(user="bob")
        self.command()
        with self.assertRaises(sched.ScheduleError):
            self.command()
        self.clock+=timedelta(minutes=1)
        self.engine.tick()
        self.clock+=timedelta(hours=2)
        with self.engine.session() as s:
            self.assertEqual(s["activeIdentity"],self.identity)
            row,data=self.engine.controller.read()
            manual=dict(mode=1,effect=dict(data["currentEffect"],brightness=31))
            self.engine.dispatch(s,manual,None,row,data)
            self.assertEqual(sched.info(self.engine,s,"practice")["next"]["identity"],"off")
        worker(self.root,self.clock+timedelta(hours=3))
        with self.engine.session() as s:
            self.assertEqual(s["playback"],manual)
            self.assertTrue(s["manual"])
        self.clock+=timedelta(hours=4)
        self.engine.tick()
        with self.engine.session() as s:
            self.assertIsNone(s["manual"])
            self.assertEqual(s["playback"]["mode"],0)
        self.clock+=timedelta(hours=18)
        self.engine.tick()
        with self.engine.session() as s:
            self.assertEqual(s["activeIdentity"],self.identity)
        self.command("pause")
        worker(self.root,self.clock+timedelta(hours=6))
        with self.engine.session() as s:
            self.assertFalse(s["authority"])
            self.assertEqual(s["activeIdentity"],self.identity)

    def test_late_manual_cannot_erase_due_event(self):
        self.command()
        self.clock+=timedelta(seconds=61)
        with self.engine.session() as s:
            row,data=self.engine.controller.read()
            with self.assertRaises(sched.ScheduleError):
                self.engine.dispatch(s,dict(mode=0,effect=None),None,row,data)
        self.engine.tick()
        with self.assertRaises(sched.ScheduleError):
            self.command("toggle","bob",index=0,enabled=False)
        with self.engine.session() as s:
            self.assertEqual(s["activeIdentity"],self.identity)

    def test_toggle_logged_and_no_enabled(self):
        self.command("toggle","bob",index=0,enabled=False)
        with self.engine.session() as s:
            self.assertIn("No enabled",sched.info(self.engine,s,"practice")["automationStatus"])
            self.assertIn("bob · Laura 1 · enabled → disabled",s["history"][0][1])
        with self.assertRaises(sched.ScheduleError):
            self.command()

    def test_private_and_conflicting_selection_blocked(self):
        overlap=dict(self.rule,start="19:00",end="21:00")
        candidate=dict(self.plan,rules=[self.rule,overlap])
        self.assertFalse(self.command("validatePlan",plan=candidate)["valid"])
        with self.assertRaises(sched.ScheduleError):
            self.command("plan",plan=candidate)
        with self.engine.session() as s:
            s["private"]={self.identity:True}
            self.engine.save(s)
        self.assertFalse(self.command("validatePlan",plan=self.plan)["valid"])
        with self.assertRaises(sched.ScheduleError):
            self.command()

    def test_year_crossing_seasonal_and_overnight_priority(self):
        event=dict(self.rule,start="20:00",end="01:00",priority=5,first="2025-12-25",
                   last="2026-01-02",annual=True,name="Festival")
        plan=sched.validate(dict(self.plan,rules=[self.rule,event]))
        start=datetime(2026,12,31,16,tzinfo=UTC)
        result=[(t.hour,r.get("name")) for t,r in events(plan,start,start+timedelta(hours=12))]
        self.assertEqual(result,[(17,"Laura 1"),(20,"Festival"),(1,None)])
        self.assertFalse(sched.winner(plan,datetime(2027,1,4,0,tzinfo=UTC)))

    def test_solar_site_and_offsets(self):
        rule=dict(self.rule,startSolar="sunset",startOffset=-15,endSolar="sunrise",endOffset=10)
        plan=dict(self.plan,rules=[rule],zone="America/Chicago")
        with self.assertRaises(sched.ScheduleError):
            sched.validate(plan)
        plan["location"]=dict(latitude=41.88,longitude=-87.63)
        sched.validate(plan)
        day=datetime(2026,6,21,12,tzinfo=UTC)
        changes=list(events(plan,day,day+timedelta(days=1)))
        self.assertEqual(len(changes),2)
        start,stop=[t for t,_ in changes]
        self.assertLess(abs(start-datetime(2026,6,22,1,14,tzinfo=UTC)),timedelta(minutes=5))
        self.assertLess(abs(stop-datetime(2026,6,22,10,25,tzinfo=UTC)),timedelta(minutes=5))
        for v in (1.5,True,-181,181):
            with self.assertRaises(sched.ScheduleError):
                sched.validate(dict(plan,rules=[dict(rule,startOffset=v)]))

    def test_solar_calendar_dst_seasons_and_mixed_boundaries(self):
        from zoneinfo import ZoneInfo
        zone=ZoneInfo("America/Chicago")
        site=dict(latitude=41.88,longitude=-87.63)
        rule=dict(self.rule,startSolar="sunset",startOffset=-17,endSolar="sunrise",endOffset=12)
        plan=dict(self.plan,zone=str(zone),location=site,rules=[rule])
        for month,day,change in [(3,7,1),(10,31,-1)]:
            instant=datetime(2026,month,day,12,tzinfo=UTC)
            windows=sched.week_windows(plan,instant)
            self.assertEqual(len(windows),7)
            first=windows[0]
            a,b=[datetime.fromisoformat(first[k]) for k in ("start","end")]
            self.assertEqual(b.utcoffset()-a.utcoffset(),timedelta(hours=change))
            self.assertEqual(b.date(),a.date()+timedelta(days=1))
            self.assertEqual([t for t,_ in events(plan,a-timedelta(seconds=1),b)],[a,b])
            self.assertEqual(sched.winner(plan,a)[1],0)
            self.assertIsNone(sched.winner(plan,b))
        summer,winter=[sched.solar(datetime(2026,m,21).date(),"sunset",zone,41.88,-87.63).astimezone(zone) for m in (6,12)]
        self.assertGreaterEqual(summer.hour-winter.hour,3)
        for r in [dict(self.rule,startSolar="sunset",startOffset=23),
                  dict(self.rule,endSolar="sunrise",endOffset=-12)]:
            mixed=dict(plan,rules=[r])
            sched.validate(mixed)
            a,b=sched.window(mixed,r,summer.date(),zone)
            self.assertEqual([t for t,_ in events(mixed,a-timedelta(seconds=1),b)],[a,b])
            self.assertEqual((b if "startSolar" in r else a).astimezone(zone).hour,23 if "startSolar" in r else 17)

    def test_concurrent_processes_exactly_one_intent(self):
        self.command()
        instant=self.clock+timedelta(minutes=1)
        with ProcessPoolExecutor(max_workers=3,mp_context=get_context("spawn")) as pool:
            for result in [pool.submit(worker,self.root,instant) for _ in range(3)]:
                result.result(timeout=45)
        with self.engine.session() as s:
            self.assertEqual(sum(msg=="Dispatch intent scheduled" for _,msg in s["history"]),1)
            self.assertEqual(s["activeIdentity"],self.identity)

    def test_physical_lock_blocks_legacy_authority(self):
        self.command()
        controller=Simulator()
        controller.automation_allowed=False
        self.clock+=timedelta(minutes=1)
        engine=Engine(self.root,controller,clock=lambda:self.clock)
        engine.tick()
        with engine.session() as s:
            self.assertFalse(s["authority"])
            self.assertEqual(s["simulated"]["switchState"],0)
            with self.assertRaises(sched.ScheduleError):
                engine.approve(s)
