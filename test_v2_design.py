from unittest import TestCase
from v2.designer import compile_design
from trimlight_edge import compile_live, static_frame
import trimlight_library as lib


class DesignerTests(TestCase):
    def test_multiple_runs(self):
        layout=[dict(Zone=i,Start=4*i-3,End=4*i,Count=4,Name=str(i)) for i in range(1,4)]
        draft=dict(whole=False,mode=1,speed=60,brightness=255,areas=[
            dict(groups=[0,2],steps=[dict(color="#ff0000",count=1),dict(color="#00ff00",count=1)]),
            dict(groups=[1],steps=[dict(color="#0000ff",count=4)])])
        raw,preview=compile_design(dict(zones=layout),draft)
        self.assertEqual(preview["frame"],[0xff0000,0xff00]*2+[255]*4+[0xff0000,0xff00]*2)
        effect=compile_live(raw,layout)
        self.assertEqual(effect["mode"],1)
        self.assertEqual(static_frame(dict(effect,mode=0),12),preview["frame"])
        draft["areas"][1]["groups"]=[2]
        with self.assertRaises(ValueError):
            compile_design(dict(zones=layout),draft)

    def test_budget(self):
        draft=dict(whole=False,mode=0,speed=60,brightness=255,areas=[
            dict(groups=[0,1],steps=[dict(color="#ff0000",count=1),dict(color="#00ff00",count=1)])])
        _,preview=compile_design(lib.samples(),draft)
        self.assertFalse(preview["compatible"])
        draft["whole"]=True
        raw,preview=compile_design(lib.samples(),draft)
        self.assertTrue(preview["compatible"])
        self.assertEqual(preview["segments"],2)

    def test_accent_edge_and_offsets(self):
        doc=lib.samples()
        draft=dict(whole=True,mode=0,speed=64,brightness=255,areas=[
            dict(steps=[dict(color="#ffdbac",count=1),dict(color="#000000",count=3)])])
        for offset in range(4):
            draft["offset"]=offset
            for level in (1,128,255):
                draft["brightness"]=level
                raw,preview=compile_design(doc,draft)
                live=compile_live(raw,lib.zones(doc["zones"]))
                self.assertLessEqual(len(live["pixels"]),3)
                self.assertEqual(static_frame(live,387),preview["frame"])
                self.assertEqual([i for i,c in enumerate(preview["frame"]) if c],list(range(offset,387,4)))
                self.assertTrue(any(p["color"]==0 and not p["disable"] for p in live["pixels"]))
        draft.update(mode=1,offset=0)
        raw,_=compile_design(doc,draft)
        self.assertEqual(compile_live(raw,lib.zones(doc["zones"]))["pixels"][1]["count"],3)

    def test_bulb_edits_and_group_phase(self):
        doc=lib.samples()
        draft=dict(whole=False,mode=0,speed=64,brightness=255,continuous=True,areas=[
            dict(groups=list(range(18)),steps=[dict(color="#ff0000",count=1),dict(color="#000000",count=3)])])
        raw,report=compile_design(doc,draft)
        self.assertEqual(report["segments"],2)
        self.assertEqual(report["frame"][49],0)
        draft["continuous"]=False
        self.assertEqual(compile_design(doc,draft)[1]["frame"][49],0xff0000)
        draft.update(continuous=True,overrides=[[1,1,"#000000"],[5,6,"#0000ff"]])
        _,report=compile_design(doc,draft)
        self.assertFalse(report["compatible"])
        self.assertEqual(report["frame"][:6],[0]*4+[255,255])
        for invalid in ([[0,1,"Off"]],[[1,388,"Off"]],[[1,3,"Off"],[3,4,"Off"]]):
            with self.assertRaises(ValueError):
                compile_design(doc,dict(draft,overrides=invalid))
