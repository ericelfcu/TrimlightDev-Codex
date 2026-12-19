import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock
from v2.engine import Engine, events, digest, safe
from v2.platform import Simulator, SIM, migrate
import trimlight_library as lib


class ClockTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "instance"
        self.t = datetime(2026,1,1,15,59,55,tzinfo=timezone.utc)
        self.sim = Simulator()
        self.engine = Engine(self.root,self.sim,lambda:self.t,lambda _:None)
        self.record = lib.snapshot(lib.samples())
        self.rule = dict(start="16:00",end="20:00",identity=next(iter(self.record["identities"].values())),
                         enabled=True,days=list(range(7)))
        self.plan = dict(zone="UTC",owner="dashboard",rules=[self.rule])

    def start(self):
        with self.engine.session() as s:
            s.update(pin=SIM,review=digest(self.sim.read()[1]),record=self.record,plan=self.plan)
            self.engine.approve(s)
        self.t += timedelta(seconds=5)

    def test_restart_manual_then_off(self):
        self.start()
        self.engine.tick()
        with self.engine.session() as s:
            row, data = self.sim.read()
            self.assertEqual(data["switchState"],1)
            self.engine.dispatch(s,dict(mode=1,effect=dict(data["currentEffect"],brightness=23)),None,row,data)
        engine = Engine(self.root,Simulator(),lambda:self.t)
        self.t += timedelta(hours=1)
        engine.tick()
        with engine.session() as s:
            self.assertEqual(s["playback"]["effect"]["brightness"],23)
            self.assertTrue(s["manual"])
        self.t += timedelta(hours=3)
        engine.tick()
        engine.tick()
        with engine.session() as s:
            self.assertEqual(s["playback"]["mode"],0)
            self.assertIsNone(s["manual"])
            self.assertEqual(sum(msg=="Readback matched Off" for _,msg in s["history"]),1)

    def test_uncertain_no_retry(self):
        self.start()
        self.sim.apply = Mock(side_effect=TimeoutError())
        self.engine.tick()
        self.engine.tick()
        self.sim.apply.assert_called_once()
        with Engine(self.root, Simulator()).session() as s:
            self.assertIsNotNone(s["pending"])
            self.assertFalse(s["authority"])

    def test_late(self):
        self.start()
        self.t += timedelta(minutes=2)
        self.engine.tick()
        with self.engine.session() as s:
            self.assertFalse(s["authority"])
            self.assertEqual(s["simulated"]["switchState"],0)

    def test_native_unknown(self):
        self.start()
        with self.engine.session() as s:
            data=s["simulated"]
            for v in (None,{},[{}]):
                self.assertFalse(safe(dict(data,calendar=v)))
            data["daily"][0]["enable"]=True
            self.assertFalse(safe(data))
            self.engine.save(s)
        self.engine.tick()
        with self.engine.session() as s:
            self.assertFalse(s["authority"])

    def test_dst(self):
        self.plan["zone"]="America/Chicago"
        for month,day,start,expected in [(3,8,"02:15",8),(11,1,"01:15",6)]:
            self.rule.update(start=start,end="04:00")
            a=datetime(2026,month,day,tzinfo=timezone.utc)
            changes=list(events(self.plan,a,a+timedelta(days=1)))
            self.assertEqual(len(changes),2)
            self.assertEqual(changes[0][0].hour,expected)

    def test_migration(self):
        file=self.root/"archive"
        payload=dict(version=1,current=self.record,previous=self.record,plans={SIM:self.plan})
        file.write_bytes(lib.encode(dict(payload=payload,checksum=lib.revision(payload))))
        file.chmod(0o600)
        migrate(self.engine,file,SIM)
        with self.engine.session() as s:
            self.assertEqual(s["archive"],payload)
            self.assertFalse(s["authority"])
        with self.assertRaises(ValueError):
            migrate(self.engine,file,SIM)

    def test_trusted_backup_never_resumes(self):
        from v2.platform import backup,restore_household
        self.start()
        self.engine.tick()
        file=self.root/"v2.archive"
        backup(self.engine,file)
        with self.assertRaises(FileExistsError):
            backup(self.engine,file)
        other=Engine(self.root/"other",Simulator())
        restore_household(other,file)
        with other.session() as s:
            self.assertEqual(s["record"],self.record)
            self.assertFalse(s["authority"])
            self.assertIsNone(s["review"])
        with self.assertRaises(ValueError):
            restore_household(other,file)

    def test_read_budget(self):
        self.start()
        self.sim.read=Mock(side_effect=TimeoutError())
        self.engine.tick()
        self.assertEqual(self.sim.read.call_count,3)

    def test_fake_edge(self):
        from test_trimlight_companion import Fake,KEY
        from v2.platform import Physical
        api=Fake()
        api.data.update(daily=[dict(id=i,enable=False) for i in range(2)],calendar=[])
        edge=Physical(api,True,simulated=True)
        edge.pause=lambda _:None
        engine=Engine(self.root,edge,lambda:self.t)
        with engine.session() as s:
            s.update(record=self.record,pin=KEY,plan=self.plan,review=digest(api.data))
            engine.save(s)
        with engine.session() as s:
            engine.approve(s)
        self.t+=timedelta(seconds=5)
        engine.tick()
        engine.tick()
        self.assertEqual([item[0] for item in api.writes],["mode","preview"])
        self.t+=timedelta(hours=4)
        engine.tick()
        self.assertEqual(api.writes[-1],("mode",0))
