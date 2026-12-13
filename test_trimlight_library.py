"""Offline library tests. All writes go to a temporary, private simulator directory."""
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_trimlight_offline import ENV, authorized
from trimlight_library import LibraryStore, LibraryError, samples
from trimlight_offline import create_dashboard, ORIGIN


def house():
    # Deliberately different from the demo data, including strings from older exports.
    layout = samples()["zones"]
    layout[0].update(Name="Porch", Count=22, End=22)
    layout[1].update(Name="West eave", Count=27, Start=23)
    presets = samples()["presets"]
    for i, key in enumerate(presets):
        presets[key] = dict(Type="Pattern", Description=f"Fixture {i}", Mode=i,
                            Brightness=200-i, Speed=str(i*4), Colors=["Blue", "Yellow", "Off"],
                            BulbsPerColor="3")
    presets["Nebraska"] = dict(Type="Zone", Brightness="190",
                               Zones={str(i): "Green" if i == 2 else "Red" for i in range(1,19)})
    return layout, presets


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "private"
        self.store = LibraryStore(self.directory)
        env = patch.object(os, "environ", ENV.copy())
        env.start()
        self.addCleanup(env.stop)
        for target in ("socket.socket", "subprocess.Popen", "urllib.request.urlopen", "pathlib.Path.home",
                       "trimlight_safety.read_credentials", "trimlight_safety.load_live_cli"):
            guard = patch(target, side_effect=AssertionError(target))
            guard.start()
            self.addCleanup(guard.stop)
        self.restart()

    def restart(self):
        self.app = create_dashboard(store=self.store)
        self.app.testing = True
        self.client = authorized(self.app)

    def get(self, path="library"):
        r = self.client.get("/offline/api/"+path, base_url=ORIGIN)
        self.assertEqual(r.status_code, 200)
        return r.json

    def post(self, path, status=200, **body):
        if path.startswith("library/") and "revision" not in body:
            body["revision"] = self.get()["revision"]
        r = self.client.post("/offline/api/"+path, base_url=ORIGIN, json=body)
        self.assertEqual(r.status_code, status, r.data)
        return r.json

    def test_import_exact_legacy_definitions_and_wiring(self):
        layout, originals = house()
        self.post("library/house", zones=json.dumps(layout), presets="\ufeff"+json.dumps(originals))
        self.restart()
        doc = self.get()["document"]
        self.assertEqual(doc["presets"], originals)
        self.assertEqual(self.get("zones")["zones"], layout)
        self.assertEqual(self.get("animation-preview/preset?name=Everyday")["bulbsPerColor"], 3)
        self.post("action", command="preset", name="Everyday")
        self.assertEqual(self.get("frame")["bulbs"][:9], [200]*3 + [0xc8c800]*3 + [0]*3)
        self.post("action", command="preset", name="Nebraska")
        self.assertEqual(self.get("frame")["bulbs"], [0xbe0000]*22 + [0xbe00]*27 + [0xbe0000]*338)
        self.post("paint", zone=2, color="#abcdef")
        self.assertEqual(self.get("frame")["bulbs"][21:50], [0xbe0000]+[0xabcdef]*27+[0xbe0000])

    def test_crud_revision_backup_export_restore(self):
        first = self.get()
        raw = dict(Colors=["Red","Blue"], Mode=1, BulbsPerColor=2)
        self.post("library/create", name="Home", preset=raw)
        doc = self.get()["document"]
        self.assertEqual(self.get("library/backup")["document"], first["document"])
        self.post("library/create", 400, name="home", preset=raw)
        self.post("library/delete", 400, revision=first["revision"], name="Home", confirm="Home")
        self.post("library/duplicate", source="Home", name="Porch")
        self.post("library/edit", source="Home", name="Evening", preset=dict(raw, Speed=30))
        edited = self.get()["document"]
        self.assertEqual(edited["ids"]["Evening"], doc["ids"]["Home"])
        self.assertEqual(edited["presets"]["Porch"], raw)
        self.post("library/delete", 400, name="Porch", confirm="Other")
        self.post("library/delete", name="Porch", confirm="Porch")
        self.post("reset")
        self.restart()
        self.assertNotIn("Porch", self.get()["document"]["presets"])
        backup = self.get("library/backup")
        self.assertEqual(backup["document"], edited)
        self.assertEqual(backup["changes"]["removed"], ["Porch"])
        self.assertEqual(backup["changes"]["revision"], self.get()["revision"])
        self.post("library/import", document=json.dumps(edited))
        self.restart()
        self.assertEqual(self.get()["document"], edited)
        self.assertEqual(self.directory.stat().st_mode & 0o777, 0o700)
        for path in self.directory.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_zone_effects_preview_without_writes_and_scheduling(self):
        original = self.get()
        preset = dict(Colors=["Green"], ZoneEffects={
            "1": dict(Colors=["#010203", "Blue"], Mode=1, Speed=127),
            "18": dict(Colors=["White"], Mode=2, Speed=127)})
        self.post("library/preview", preset=preset)
        self.assertFalse(self.directory.exists())
        first = self.get("frame")["bulbs"]
        later = self.get("frame?tick=1")["bulbs"]
        self.assertEqual(first[:20], [0x010203,255]*10)
        self.assertEqual(later[:20], [255,0x010203]*10)
        self.assertEqual(later[20:377], [0xff00]*357)
        self.assertEqual(later[377:], [0xfefefe]*10)
        self.assertEqual(self.get(), original)
        self.post("animation-preview/restore")
        self.assertFalse(any(self.get("frame")["bulbs"]))
        self.post("library/create", name="Festive", preset=preset)
        self.restart()
        effect = self.get()["document"]["ids"]["Festive"]
        slot = dict(id=0, enable=False, effectId=1, repetition=1,
                    startTime=dict(hours=18,minutes=0), endTime=dict(hours=22,minutes=0))
        self.post("schedules/save", original=slot, proposed=dict(slot, enable=True, effectId=effect))
        self.post("clock", value="2026-01-05T19:00")
        self.post("power", mode=2)
        self.assertEqual(self.get("frame")["bulbs"], first)
        self.post("library/delete", 400, name="Festive", confirm="Festive")
        self.post("library/edit", source="Festive", name="Festive", preset=dict(Colors=["Off"]))
        self.assertEqual(self.get("frame")["bulbs"], first)
        self.post("clock", advance=1440)
        self.assertFalse(any(self.get("frame")["bulbs"]))

    def test_reject_invalid_imports_without_partial_changes(self):
        before = self.get()
        layout, presets = house()
        for change in (dict(Start=0),dict(End=23),dict(Count=21),dict(Zone=True),dict(Name="<bad>")):
            self.post("library/house", 400, zones=[dict(layout[0], **change),*layout[1:]], presets=presets)
        for raw in (dict(Colors=[]), dict(Colors=["bad"]), dict(Mode=True), dict(Brightness=256),
                    dict(BulbsPerColor=0), dict(ZoneEffects={"19":{"Colors":["Red"]}}),
                    dict(Zones={}), dict(Speed=-1), dict(Mode=17), dict(unexpected="field")):
            bad = dict(presets, Christmas=dict(presets["Christmas"], **raw))
            self.post("library/house", 400, zones=layout, presets=bad)
        for value in ('{"version":1,"version":1}', '{"id":NaN}', '[', "null"):
            self.post("library/import", 400, document=value)
        self.post("library/house", 400, zones=layout, presets={})
        self.post("library/import", 400, document=dict(before["document"], version=2))
        self.assertEqual(before, self.get())
        self.assertFalse(self.directory.exists())

    def test_failed_write_never_replaces_library(self):
        self.post("library/create", name="Keep", preset=dict(Colors=["White"]))
        old = self.get()
        with patch("trimlight_library.os.replace", side_effect=OSError("mock")):
            self.post("library/delete", 503, name="Keep", confirm="Keep")
        self.assertEqual(old, self.get())
        self.restart()
        self.assertEqual(old, self.get())
        self.assertEqual({f.name for f in self.directory.iterdir()}, {"library.json","previous.json"})

    def test_linked_store_fails_closed(self):
        self.directory.mkdir(mode=0o700)
        (self.directory / "library.json").symlink_to(self.directory / "missing.json")
        with self.assertRaises(LibraryError):
            self.restart()

    def test_authentication_still_required(self):
        response = self.app.test_client().get("/offline/api/library", base_url=ORIGIN)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.post("/offline/api/library/create", json={}, base_url=ORIGIN,
                                         headers={"X-CSRF-Token":"invalid"}).status_code, 403)
        self.assertFalse(self.directory.exists())

    def test_custom_layout_and_legacy_editor_survive_reset(self):
        rows = self.get("zones")["zones"]
        rows[0].update(Name="Long run", End=61, Count=61)
        rows[1].update(Start=62, End=63, Count=2)
        rows[2].update(Start=64, Count=2)
        self.post("library/zones", zones=rows)
        self.post("preset/christmas", mode=5, speed=17, brightness=23)
        self.post("reset")
        self.restart()
        self.assertEqual(self.get("zones")["zones"], rows)
        self.assertEqual(self.get("preset/christmas")["speed"], 17)
        self.post("solid", color="#00ff00")
        self.post("paint", zone=1, color="#112233")
        self.assertEqual(self.get("frame")["bulbs"], [0x112233]*61 + [0x00ff00]*326)
        self.post("library/zones", 400, zones=house()[0])

    def test_corrupt_or_untrusted_store_never_loads(self):
        self.post("library/create", name="Lamp", preset=dict(Colors=["Blue"]))
        path = self.directory/"library.json"
        path.chmod(0o644)
        with self.assertRaises(LibraryError):
            self.restart()
        path.chmod(0o600)
        path.write_text("{}")
        with self.assertRaises(LibraryError):
            self.restart()
