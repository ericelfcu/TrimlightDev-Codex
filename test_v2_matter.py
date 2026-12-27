"""No real devices, credentials or network connections."""
from datetime import timedelta
import unittest
import os
import socket
from werkzeug.exceptions import Forbidden

import test_v2_production
import trimlight_library as lib
from v2 import matter
from v2.engine import Engine


class MatterTests(unittest.TestCase):
    def setUp(self):
        f=self.f=test_v2_production.Production("test_parity_manual_override_restart")
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.e=f.engine
        self.g=self.e.matter=matter.Gateway(self.e)
        self.key="preset-"+f.ids["Nebraska"]
        f.step("automatic",confirm=True)
        with self.e.session() as s:
            self.area=next(k for k in matter.catalog(s) if k.startswith("area-"))
            self.g.admin(s,dict(op="matter.enable",selected=[self.key,self.area],colors=["FF0000"]),"admin")

    def rpc(self,b):
        with self.e.session() as s:
            return self.g.handle(s,b)

    def poll(self):
        return self.rpc(dict(op="poll"))

    def command(self,key,action="on",value=None):
        p=self.rpc(dict(op="poll",fabrics=1,epoch=self.poll()["epoch"]))
        return dict(op="command",ticket=p["ticket"],revision=p["revision"],key=key,action=action,value=value)

    def test_schedule(self):
        f=self.f
        f.boundary(17)
        self.assertTrue(self.poll()["state"]["house"]["on"])
        f.boundary(19)
        self.rpc(self.command(self.key))
        f.boundary(20)
        result=self.rpc(self.command("house","level",120))
        self.assertEqual(result["state"]["house"]["level"],120)
        self.assertNotIn("color",result["state"]["house"])
        with self.e.session() as s:
            self.assertTrue(s["manual"] and s["authority"])
        f.boundary(23)
        self.assertEqual(f.api.writes[-1],("mode",0))
        f.now+=timedelta(days=1)
        f.boundary(17)
        self.assertTrue(self.poll()["state"]["house"]["on"])
        self.assertEqual(f.api.data["daily"],f.original["daily"])

    def test_replay_stale_and_private(self):
        b=self.command(self.key)
        with self.e.session() as s:
            self.e.save(s)
        with self.assertRaises(lib.LibraryError):
            self.rpc(b)
        with self.e.session() as s:
            s.setdefault("private",{})[self.key[7:]]=True
            self.e.save(s)
        self.assertNotIn(self.key,self.poll()["endpoints"])
        with self.assertRaises(lib.LibraryError):
            self.rpc(self.command(self.key))
        self.assertFalse(self.f.api.writes)
        b=self.command("rgb-FF0000")
        self.rpc(b)
        self.assertEqual(self.f.api.writes[-1][1]["pixels"][0]["color"],0xff0000)
        with self.assertRaises(lib.LibraryError):
            self.rpc(b)

    def test_area_and_off(self):
        self.rpc(self.command(self.area))
        effect=self.f.api.writes[-1][1]
        self.assertEqual(matter.static_frame(effect,387),[0xffffff]*20+[0]*367)
        self.rpc(self.command("house","off"))
        self.assertFalse(self.poll()["state"]["house"]["on"])
        self.rpc(self.command("house"))
        self.assertTrue(self.poll()["state"]["house"]["on"])

    def test_expiry_reset_and_restart(self):
        p=self.poll()
        with self.e.session() as s:
            with self.assertRaises(Forbidden):
                self.g.admin(s,dict(op="matter.open",confirm=True),"sam")
            self.g.admin(s,dict(op="matter.open",confirm=True),"admin")
        self.rpc(dict(op="poll",code="12345678901",qr="1"*625,epoch=p["epoch"]))
        with self.e.session() as s:
            self.assertNotIn("12345678901",str(s))
            self.assertNotIn("12345678901",str(self.g.status(s)))
            self.g.until=0
            with self.assertRaises(lib.LibraryError):
                self.g.admin(s,dict(op="matter.codes"),"admin")
        self.e=Engine(self.e.root,self.f.device,lambda:self.f.now)
        self.g=matter.Gateway(self.e)
        self.assertEqual(self.poll()["endpoints"],p["endpoints"])
        with self.e.session() as s:
            self.g.admin(s,dict(op="matter.reset",confirm=True),"admin")
        self.assertFalse(self.poll()["enabled"])
        self.assertNotEqual(self.poll()["epoch"],p["epoch"])
        self.assertFalse(self.f.api.writes)

    def test_outage_no_blind_write(self):
        self.f.api.online=False
        with self.assertRaises(Exception):
            self.rpc(self.command(self.key))
        self.assertFalse(self.f.api.writes)
        self.f.api.online=True
        self.rpc(self.command(self.key))
        self.assertEqual(len(self.f.api.writes),2)

    def test_csrf_and_roles(self):
        self.f.login("control","sam")
        self.f.step("matter.disable",403)
        self.f.login("control")
        self.f.headers["X-CSRF"]="invalid"
        self.f.step("matter.disable",403)
        self.assertTrue(self.poll()["enabled"])

    def test_disabled_expired_and_unpaired(self):
        self.assertIsNone(self.poll()["ticket"])
        b=self.command("house")
        self.g.deadline=0
        with self.assertRaises(lib.LibraryError):
            self.rpc(b)
        b=self.command("house")
        with self.e.session() as s:
            self.g.admin(s,dict(op="matter.disable"),"admin")
        with self.assertRaises(lib.LibraryError):
            self.rpc(b)
        self.assertFalse(self.f.api.writes)

    def test_group_overlap_and_unchanged_bulbs(self):
        with self.e.session() as s:
            s["shortcuts"]=[dict(name="Sample",groups=[0,2])]
            key=next(k for k in matter.catalog(s) if k.startswith("group-"))
            self.g.admin(s,dict(op="matter.enable",selected=[key],colors=["FF0000"]),"admin")
        self.rpc(self.command("rgb-FF0000"))
        self.rpc(self.command(key,"off"))
        frame=matter.static_frame(self.f.api.writes[-1][1],387)
        self.assertEqual(frame,[0]*20+[0xff0000]*29+[0]*16+[0xff0000]*322)
        self.assertTrue(self.e.running)

    if hasattr(socket,"SO_PEERCRED"):
        def test_kernel_peer(self):
            a,b=socket.socketpair()
            with a,b:
                matter.authenticate(a,os.getuid())
                with self.assertRaises(lib.LibraryError):
                    matter.authenticate(a,os.getuid()+1)

    def test_explicit_boundary_wins_and_revoke(self):
        b=self.command(self.key)
        self.f.now=self.f.now.replace(hour=17,minute=0)
        with self.assertRaises(Exception):
            self.rpc(b)
        self.assertFalse(self.f.api.writes)
        self.f.boundary(17)
        self.assertEqual(self.f.api.writes[-1][0],"preview")
        with self.e.session() as s:
            s["users"]["admin"]["disabled"]=True
            self.e.save(s)
        self.assertFalse(self.poll()["enabled"])

    def test_backup_copy_requires_new_approval(self):
        from v2 import archives
        from v2.platform import Simulator
        file=self.e.root/"snapshot.json"
        with self.e.session() as s:
            archives.write_archive(file,s,False)
            self.assertEqual(s,archives.read_archive(file,False))
        cold=Engine(self.e.root/"restore",Simulator())
        with cold.session() as dest:
            archives.restore(cold,dest,archives.read_archive(file,False))
            self.assertNotIn("matter",dest)
            self.assertFalse(dest["authority"])

    def test_block_unsupported_area_and_unselected_preset(self):
        self.f.boundary(17)
        writes=len(self.f.api.writes)
        with self.assertRaises(lib.LibraryError):
            self.rpc(self.command("preset-"+self.f.ids["CandyCane"]))
        with self.e.session() as s:
            s["playback"]["effect"]["mode"]=6
            self.e.save(s)
        with self.assertRaises(lib.LibraryError):
            self.rpc(self.command(self.area))
        self.assertEqual(len(self.f.api.writes),writes)
