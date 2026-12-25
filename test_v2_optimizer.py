"""No transport. Compare optimized output to an exhaustive, independent oracle."""
from copy import deepcopy
from itertools import groupby, product
from random import Random
from unittest import TestCase
from unittest.mock import patch

import trimlight_library as lib
from trimlight_edge import compile_live, EdgeError, static_frame
from v2.designer import compile_design, decode_static, encode_frame, static_pixels
from v2.lighting import patch_area


def accent():
    return dict(whole=True,mode=0,brightness=128,speed=127,offset=0,continuous=False,
                areas=[dict(steps=[dict(count=1,color="#FFE0A0"),dict(count=3,color="#000000")])],
                overrides=[[1,1,"#000000"],[2,2,"#FF0000"],[3,3,"#FFE0A0"]])


def oracle(frame):
    # Enumerate ALL candidate list lengths without using the compiler's borders.
    def cost(prefix):
        return sum((len(list(group))+59)//60 for _,group in groupby(prefix))
    return min(cost(frame[:n]) for n in range(1,len(frame)+1)
               if frame[n:]==frame[:-n])


class OptimizerTests(TestCase):
    def test_retained_accent(self):
        doc=lib.samples()
        raw,result=compile_design(doc,accent())
        expected=[0,0xff0000,0xffe0a0,0]+([0xffe0a0,0,0,0]*96)[:383]
        self.assertEqual(result["baseFrame"],expected)
        self.assertEqual(sum(bool(x) for x in result["frame"]),98)
        self.assertEqual(result["frame"].count(0),289)
        self.assertEqual((result["period"],result["segments"],oracle(expected)),(386,196,196))
        self.assertFalse(result["compatible"])
        with self.assertRaises(EdgeError):
            compile_live(raw,doc["zones"])
        with self.assertRaises(EdgeError):
            encode_frame(expected,387)

    def test_exhaustive_and_random(self):
        rng=Random(901)
        def compare(frame):
            count=oracle(frame)
            self.assertEqual(len(static_pixels(frame)),count)
            if count>30:
                with self.assertRaises(EdgeError):
                    encode_frame(frame,len(frame))
                return
            wire=encode_frame(frame,len(frame))
            self.assertEqual(static_frame(wire,len(frame)),frame)
            self.assertEqual(decode_static(wire,len(frame)),frame)
        for length in range(1,10):
            for values in product((0,1),repeat=length):
                compare(list(values))
        for _ in range(400):
            n=rng.randrange(1,500)
            cycle=[rng.choice((0,0,1,255,0xffffff)) for _ in range(rng.randrange(1,48))]
            frame=[cycle[i%len(cycle)] for i in range(n)]
            if rng.randrange(2):
                frame[rng.randrange(n)]=0x123456
            compare(frame)

    def test_limits_and_decoder(self):
        for n in (59,60,61,120,121):
            wire=encode_frame([1]*n+[2],n+1)
            self.assertEqual([p["count"] for p in wire["pixels"]],[60]*(n//60)+([n%60] if n%60 else [])+[1])
        self.assertEqual(len(encode_frame(list(range(30)),30)["pixels"]),30)
        with self.assertRaises(EdgeError):
            encode_frame(list(range(31)),31)
        for invalid in (dict(disable=True),dict(count=0),dict(count=61),dict(index=1)):
            wire=encode_frame([0],1)
            wire["pixels"][0].update(invalid)
            with self.assertRaises((ValueError,EdgeError)):
                decode_static(wire,1)
        with patch("v2.designer.static_pixels",return_value=static_pixels([1])):
            with self.assertRaises(EdgeError):
                encode_frame([0],1)

    def test_offsets_edits_and_port_slices(self):
        doc=lib.samples()
        for offset in range(4):
            for level in (64,128,255):
                draft=dict(accent(),brightness=level,offset=offset,overrides=[])
                raw,result=compile_design(doc,draft)
                wire=compile_live(raw,doc["zones"])
                frame=static_frame(wire,387)
                self.assertEqual(frame,result["frame"])
                self.assertEqual([i for i,c in enumerate(frame) if c],list(range(offset,387,4)))
        for a,b in ((1,2),(20,21),(191,195),(386,387)):
            draft=dict(accent(),areas=[dict(steps=[dict(color="#000000",count=1)])],
                       overrides=[[a,b,"#010203"]])
            raw,_=compile_design(doc,draft)
            decoded=decode_static(compile_live(raw,doc["zones"]),387)
            expected=[0]*(a-1)+[0x010203]*(b-a+1)+[0]*(387-b)
            for start,end in ((0,192),(192,387)):
                self.assertEqual(decoded[start:end],expected[start:end])

    def test_noncontiguous_areas_and_partial_change(self):
        layout=[dict(Name=str(i),Zone=i,Start=5*i-4,End=5*i,Count=5) for i in range(1,13)]
        draft=dict(accent(),whole=False,overrides=[],areas=[
            dict(groups=list(range(0,12,2)),steps=[dict(count=1,color="Red"),dict(count=1,color="Off")]),
            dict(groups=list(range(1,12,2)),steps=[dict(count=5,color="Blue")])])
        raw,preview=compile_design(dict(zones=layout),draft)
        self.assertEqual(preview["literalSegments"],36)
        self.assertEqual(preview["segments"],6)
        frame=([0xff0000,0,0xff0000,0,0xff0000]+[255]*5)*6
        self.assertEqual(decode_static(compile_live(raw,layout),60),frame)
        # Start with a representable compact pattern, then edit one area.
        actual=dict(mode=1,effect=encode_frame(frame,60))
        unchanged=patch_area(actual,layout,1,"Blue",255,False)
        self.assertEqual(decode_static(unchanged,60),frame)
        with self.assertRaisesRegex(lib.LibraryError,"36 segments"):
            patch_area(actual,layout,1,"Off",255,False)
        actual["effect"]=encode_frame([0]*60,60)
        result=patch_area(actual,layout,1,"Blue",255,False)
        self.assertEqual(decode_static(result,60),[0]*5+[255]*5+[0]*50)

    def test_animation_cycle_not_shortened(self):
        doc=lib.samples()
        draft=dict(accent(),mode=1,overrides=[])
        draft["areas"][0]["steps"]*=4
        saved=deepcopy(draft)
        raw,_=compile_design(doc,draft)
        self.assertEqual(len(raw["Segments"]),8)
        self.assertEqual(draft,saved)
        raw,_=compile_design(doc,dict(draft,mode=0))
        self.assertEqual(len(raw["Segments"]),2)

    def test_upgrade_preserves_legacy_preview_and_allows_exact_variation(self):
        doc=lib.samples()
        draft=dict(whole=False,mode=0,brightness=128,speed=127,
                   areas=[dict(groups=list(range(18)),steps=[dict(color="Red",count=1),dict(color="Off",count=3)])])
        # Repeat on range boundaries aligned to four bulbs.
        doc["zones"]=[dict(Zone=i+1,Name=str(i+1),Start=i*20+1,End=i*20+20,Count=20)
                      for i in range(18)]
        _,old=compile_design(doc,draft,legacy=True)
        self.assertFalse(old["compatible"])
        self.assertIn("variation",old["reason"])
        raw,new=compile_design(doc,draft)
        self.assertTrue(new["compatible"])
        self.assertEqual(new["frame"],old["frame"])
        self.assertEqual(len(raw["Segments"]),2)

    def test_area_change_restores_compressible_pattern(self):
        layout=[dict(Zone=1,Name="First",Start=1,End=30,Count=30),
                dict(Zone=2,Name="Final",Start=31,End=31,Count=1)]
        before=[1,0]*15+[0]
        actual=dict(mode=1,effect=encode_frame(before,31))
        after=patch_area(actual,layout,1,"#000001",255,False)
        self.assertEqual(len(after["pixels"]),2)
        self.assertEqual(decode_static(after,31),before[:30]+[1])
