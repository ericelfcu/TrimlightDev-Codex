"""Architectural patterns using only temporary practice households."""
import unittest
from copy import deepcopy

import trimlight_library as lib
from trimlight_edge import compile_live
from v2 import archives
from v2.architecture import spacing
from v2.designer import compile_design, decode_static
import test_v2_settings as fixture


def pattern(mode="continuous", points=(), glow=False):
    rows = [("#ff961e",1,90),("#8c78ff",2,35)] if glow else [("#ff0000",6,100),("#00ff00",6,100)]
    return dict(whole=True,architecture=dict(version=1,alignment=mode,master=100,
        palette=[dict(color=c,count=n,level=l) for c,n,l in rows],zones=[100]*18,
        bulbs=[],anchors=[dict(name=f"Peak {a}",at=a) for a in points]))


class Patterns(unittest.TestCase):
    def test_wire_examples(self):
        doc=lib.samples()
        for glow,period in [(False,[0xff0000]*6+[0x00ff00]*6),(True,[0xe6871b,0x312a59,0x312a59])]:
            raw,p=compile_design(doc,pattern(glow=glow))
            self.assertEqual((p["segments"],p["motion"],p["compatible"]),(2,0,True))
            self.assertEqual(p["frame"],(period*130)[:387])
            self.assertEqual(decode_static(compile_live(raw,lib.zones(doc["zones"])),387),p["frame"])

    def test_symmetry(self):
        for length in range(1,388):
            for n,m in [(1,2),(6,6),(5,7),(60,1)]:
                seq=spacing(length,n,m)
                self.assertEqual(len(seq),length)
                self.assertEqual(seq,seq[::-1])
        p=compile_design(lib.samples(),pattern("peak",[21,53,120]))[1]
        self.assertEqual(p["expanded"],[60])
        self.assertEqual(p["frame"][7:13],[0xff0000]*6)
        self.assertEqual(p["frame"][56:63],[0xff0000]*7)
        self.assertEqual(p["frame"][13:23],p["frame"][13:23][::-1])
        self.assertFalse(p["compatible"])
        self.assertGreater(p["segments"],30)

    def test_multicolor_and_zones(self):
        doc=lib.samples()
        d=pattern("peak",[21,99])
        d["architecture"]["palette"].append(dict(color="#0000ff",count=2,level=75))
        frame=compile_design(doc,d)[1]["frame"]
        self.assertEqual(frame[13:46],frame[13:46][::-1])
        self.assertIn(191,frame)
        p=compile_design(doc,pattern("zone"))[1]
        for z in lib.zones(doc["zones"]):
            self.assertEqual(p["frame"][z["Start"]-1],0xff0000)

    def test_multiplier_and_override(self):
        d=pattern()
        spec=d["architecture"]
        spec["master"]=50
        spec["zones"][0]=50
        spec["palette"][0]["level"]=50
        spec["bulbs"]=[dict(id=1,color="#ffffff",level=50),dict(id=2,color=None,level=0)]
        p=compile_design(lib.samples(),d)[1]
        self.assertEqual(p["brightness"],128)
        self.assertEqual(p["baseFrame"][:3],[0x202020,0,0x400000])

    def test_invalid(self):
        for pts in [[],[2],[774],[20,20],[30,34],[775],[True]]:
            with self.assertRaises(lib.LibraryError):
                compile_design(lib.samples(),pattern("peak",pts))
        for key,value in [("version",2),("master",101),("zones",[]),("palette",[]),
                          ("bulbs",[dict(id=1,level=10,color=None)]*2)]:
            d=pattern()
            d["architecture"][key]=value
            with self.assertRaises(lib.LibraryError):
                compile_design(lib.samples(),d)

    def test_roles_restart_backup(self):
        f=fixture.SettingsTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        with f.e.session() as s:
            s["record"]=lib.snapshot(lib.samples())
            f.e.save(s)
        f.connect()
        d=pattern("peak",[21,53])
        points=d["architecture"]["anchors"]
        f.ok("settings.anchors",anchors=points,confirm=True)
        p=f.ok("preview",draft=d)
        result=f.ok("create",draft=d,name="Glow",category="Architectural",shared=True)
        key=result["record"]["identities"]["Glow"]
        f.ok("settings.anchors",anchors=points[:1],confirm=True)
        single=pattern("peak",[21])
        view=f.ok("create",draft=single,name="Peak",shared=True)
        active=view["record"]["identities"]["Peak"]
        single["architecture"]["master"]=75
        changed=f.ok("edit",source="Peak",name="Peak",draft=single,shared=True)
        self.assertEqual(changed["record"]["identities"]["Peak"],active)
        f.e=fixture.Engine(f.root,fixture.Simulator())
        f.connect()
        family=f.login("sam")
        self.assertNotIn("roofAnchors",family)
        self.assertEqual(family["designs"][key],{"architecture":True})
        self.assertEqual(f.ok("preview",name="Glow")["frame"],p["frame"])
        self.assertEqual(f.post("settings.anchors",anchors=[],confirm=True).status_code,403)
        self.assertEqual(f.post("create",name="Other",draft=d).status_code,403)
        with f.e.session() as s:
            path=f.root.parent/"archive.json"
            archives.write_archive(path,s,True)
            restored=archives.read_archive(path,True)
            self.assertEqual(restored["designs"][key],d)
            from v2.pi import portable
            from v2.scheduling import target_for, ScheduleError
            self.assertEqual(portable(restored)["designs"][key],d)
            self.assertEqual(restored["roofAnchors"],points[:1])
            target,_=target_for(restored,dict(identity=active),{},False)
            self.assertEqual(target["effect"]["brightness"],191)
            self.assertEqual(decode_static(target["effect"],387),compile_design(lib.samples(),single)[1]["baseFrame"])
            with self.assertRaises(ScheduleError):
                target_for(restored,dict(identity=key),{},False)
            other=fixture.Engine(f.root.parent/"fresh",fixture.Simulator())
            with other.session() as target:
                archives.restore(other,target,restored)
            with other.session() as target:
                self.assertEqual(target["designs"][key],d)
                self.assertFalse(target["authority"])
            bad=deepcopy(restored)
            bad["record"]["document"]["presets"]["Glow"]["Brightness"]=20
            with self.assertRaises(lib.LibraryError):
                archives.validate_state(bad)
