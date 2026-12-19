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
