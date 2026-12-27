import io
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import seasonal_import as imp
from v2.engine import initial, binding
from v2 import pi, archives
from test_v2_acceptance import fixture
from test_v2_settings import JPEG


class SeasonalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        output = redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        self.pack = archives.parse((Path(__file__).parent/"seasonal/christmas.json").read_bytes())
        payload = fixture()["payload"]
        record = payload["current"]
        fav = record["identities"]["Halloween"]
        self.old = dict(initial(), schema=3, record=record, authority=True,
                        plan=next(iter(payload["plans"].values())),
                        users=dict(test=dict(admin=True, hash="fake", token="fake", favorites=[fav])),
                        photos=[dict(name="Front",image=JPEG,
                                     points=[[[0,0],[10000,10000]] for _ in range(18)])],
                        shortcuts=[dict(name="My peaks", groups=[17,16,15,14,9,8])])
        self.old["piApproval"] = binding(self.old)
        folder = self.root/"edge"
        folder.mkdir(mode=0o700)
        with closing(sqlite3.connect(folder/"household.sqlite")) as db, db:
            db.execute("CREATE TABLE household(id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("INSERT INTO household VALUES(1,?)", (imp.lib.encode(self.old).decode(),))

    def test_verified_import_and_repeat(self):
        with patch.object(pi.platform.EdgeAPI, "_request", side_effect=AssertionError), \
             patch.object(pi.platform, "vault", side_effect=AssertionError):
            token = imp.run(self.root, self.pack)
            self.assertEqual(pi.read_state(self.root), self.old)
            imp.run(self.root, self.pack, apply=token)
            s = pi.read_state(self.root)
            imp.run(self.root, self.pack, apply=token)
            self.assertEqual(pi.read_state(self.root), s)
        backup, = (self.root/"snapshots").glob("*.json")
        self.assertEqual(archives.read_archive(backup, False), self.old)
        self.assertEqual(binding(s), self.old["piApproval"])
        for k in self.old.keys() - {"record","revision","shortcuts"}:
            self.assertEqual(s[k], self.old[k])
        self.assertEqual(len(s["shortcuts"]), 5)
        self.assertEqual(s["shortcuts"][0], self.old["shortcuts"][0])
        for name, key in self.old["record"]["identities"].items():
            self.assertEqual(s["record"]["identities"][name], key)
        self.assertEqual(len(s["designs"]), 5)
        for item, count, mode in zip(self.pack["presets"], [17,14,17,9,8], [6,5,0,6,5]):
            key = s["record"]["identities"][item["name"]]
            self.assertFalse(s["private"][key])
            raw = s["record"]["document"]["presets"][item["name"]]
            self.assertEqual(raw["Category"], "Christmas")
            self.assertEqual(raw["Mode"], mode)
            self.assertEqual(len(raw["Segments"]), count)
            frame = imp.designer.compile_design(s["record"]["document"], s["designs"][key])[1]["baseFrame"]
            self.assertEqual(len(frame), 387)
            if item is self.pack["presets"][0]:
                lower = ([0xD90818]*24 + [0x00883D]*24)*7
                self.assertEqual(frame, lower[:203]+[0xFFE0A0]*26+lower[203:315]+[0xFFE0A0]*46)

    def test_static_and_conflict(self):
        s = imp.plan(self.old, self.pack)
        variations = imp.plan(s, self.pack, True)
        self.assertEqual(len(variations["designs"]), 9)
        self.assertEqual(sum(d["mode"] == 0 for d in variations["designs"].values()), 5)
        self.pack["presets"][0]["speed"] = 10
        with self.assertRaises(imp.lib.LibraryError):
            imp.plan(s, self.pack)

    def test_backup_failure_and_stale_preview(self):
        token = imp.run(self.root, self.pack)
        with patch.object(archives, "read_archive", return_value={}):
            with self.assertRaises(imp.lib.LibraryError):
                imp.run(self.root, self.pack, apply=token)
        self.pack["presets"][1]["brightness"] = 1
        with self.assertRaises(imp.lib.LibraryError):
            imp.run(self.root, self.pack, apply=token)
        self.assertEqual(pi.read_state(self.root), self.old)

    def test_layout_conflicts_and_capacity(self):
        for key, value in [("zones",17), ("bulbs",388)]:
            with self.assertRaises(imp.lib.LibraryError):
                imp.plan(self.old, dict(self.pack, **{key:value}))
        self.old["shortcuts"][0].update(name="All Peaks", groups=[1])
        with self.assertRaises(imp.lib.LibraryError):
            imp.plan(self.old, self.pack)
        self.old["shortcuts"] = []
        self.pack["presets"][0]["areas"]["All Lower Rooflines"] = [["Red",1],["White",1]]
        with self.assertRaisesRegex(imp.lib.LibraryError, "segments"):
            imp.plan(self.old, self.pack)
        self.assertEqual(pi.read_state(self.root)["revision"], 0)

    def test_christmas_update_all_bulbs_and_schedule(self):
        from v2.scheduling import target_for
        original = imp.plan(self.old, self.pack)
        key = original["record"]["identities"]["Midnight Snowfall"]
        original["users"]["test"]["favorites"].append(key)
        original["owners"][key] = "test"
        original["plan"]["rules"][0]["identity"] = key
        original["piApproval"] = binding(original)
        with closing(sqlite3.connect(self.root/"edge"/"household.sqlite")) as db, db:
            db.execute("UPDATE household SET body=?", (imp.lib.encode(original).decode(),))
        token = imp.run(self.root, self.pack, align=True)
        self.assertEqual(pi.read_state(self.root), original)
        imp.run(self.root, self.pack, align=True, apply=token)
        updated = pi.read_state(self.root)
        self.assertEqual(updated["record"]["identities"], original["record"]["identities"])
        for field in original.keys() - {"record","designs","revision"}:
            self.assertEqual(original[field], updated[field])
        backup, = (self.root/"snapshots").glob("*.json")
        self.assertEqual(archives.read_archive(backup, False), original)
        self.assertEqual(imp.plan(updated, self.pack, align=True), updated)
        layout = imp.lib.zones(updated["record"]["document"]["zones"])
        for item, count in zip(self.pack["presets"], (14,14,14,9,8)):
            name = item["name"]
            identity = updated["record"]["identities"][name]
            target, _ = target_for(updated, dict(identity=identity), {}, False)
            wire = target["effect"]
            self.assertEqual(len(wire["pixels"]), count)
            before = original["record"]["document"]["presets"][name]
            after = updated["record"]["document"]["presets"][name]
            for field in ("Mode","Speed","Brightness","Category"):
                self.assertEqual(before[field], after[field])
            expected = [None]*387
            for group, steps in item["areas"].items():
                for i, zone in enumerate(self.pack["groups"][group]):
                    z = layout[zone-1]
                    rgb = int(steps[i % len(steps)][0][1:],16)
                    expected[z["Start"]-1:z["End"]] = [rgb]*z["Count"]
            self.assertEqual(imp.designer.decode_static(dict(wire,mode=0),387), expected)
            preview = imp.designer.preview_data(updated,name)
            self.assertEqual(preview["baseFrame"], expected)
            self.assertEqual(preview["frame"],[imp.designer.scale(c,wire["brightness"]) for c in expected])
        original["designs"][key]["speed"] += 1
        with self.assertRaises(imp.lib.LibraryError):
            imp.plan(original, self.pack, align=True)
        with self.assertRaises(imp.lib.LibraryError):
            imp.plan(self.old, self.pack, align=True)

    def test_mixed_alignment_uses_physical_not_logical_ranges(self):
        doc = imp.lib.samples()
        layout = imp.lib.zones(doc["zones"])
        groups = imp.lib.initial_groups(layout)
        groups[0]["ranges"] = [[1,49]]
        groups.pop(1)
        doc.update(version=2, groups=groups, motions={})
        steps = [dict(color="#FF0000",count=3),dict(color="#0000FF",count=3)]
        draft = dict(whole=False,brightness=255,speed=20,mode=0,continuous=True,areas=[
            dict(groups=[0],alignment="restart",steps=steps),
            dict(groups=[3,1],alignment="alternate",steps=steps),
            dict(groups=[2,4],alignment="continuous",steps=steps)])
        frame = imp.designer.compile_design(doc,draft)[1]["baseFrame"]
        red, blue = 0xff0000, 255
        self.assertEqual(frame[20:24],[red,red,red,blue])
        self.assertEqual(frame[49:65],[red]*16)
        self.assertEqual(frame[95:139],[blue]*44)
        self.assertEqual(frame[65:95]+frame[139:163],([red]*3+[blue]*3)*9)
        draft["areas"][0]["alignment"]="invalid"
        with self.assertRaises(imp.lib.LibraryError):
            imp.designer.compile_design(doc,draft)
