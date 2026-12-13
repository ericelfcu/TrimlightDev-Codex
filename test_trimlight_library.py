"""Offline library tests. All writes go to a temporary, private simulator directory."""
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import trimlight_storage as storage
from test_trimlight_offline import ENV, activation, authorized
from trimlight_library import LibraryStore, LibraryError, samples, revision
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


def large_export():
    from trimlight_library import LIMIT, encode, validate
    doc = samples()
    for i in range(40):
        doc["presets"][str(i)] = dict(Colors=["Blue"], Description='"\\'*255+'雪🌟')
        doc["ids"][str(i)] = 10+i
    while len(encode(doc)) < LIMIT-600:
        i += 1
        doc["presets"][str(i)] = dict(Colors=["Blue"], Description='x'*512)
        doc["ids"][str(i)] = 10+i
    exported = encode(validate(doc))
    return exported


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve() / "private"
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
        self.post("library/house", zones=layout, presets=originals)
        self.restart()
        doc = self.get()["document"]
        self.assertEqual(doc["presets"], originals)
        self.assertEqual(self.get("zones")["zones"], layout)
        self.assertEqual(self.get("animation-preview/preset?name=Everyday")["bulbsPerColor"], 3)
        self.post("action", **activation(self.get("schedules"), name="Everyday"))
        self.assertEqual(self.get("frame")["bulbs"][:9], [200]*3 + [0xc8c800]*3 + [0]*3)
        self.post("action", **activation(self.get("schedules"), name="Nebraska"))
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
        self.assertEqual(backup["changes"]["revision"], revision(self.get()["document"]))
        self.post("library/import", document=edited)
        self.restart()
        self.assertEqual(self.get()["document"], edited)
        if os.name == "nt":
            self.assertTrue(all(storage.safe_entry(p.lstat()) for p in [self.directory, *self.directory.iterdir()]))
        else:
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
        state = self.get("schedules")
        self.post("schedules/save", original=slot, proposed=dict(slot, enable=True, effectId=effect),
                  revision=state["revision"], identity=next(e["identity"] for e in state["effects"]
                                                            if e["id"] == effect))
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
        with patch("trimlight_storage.publish", side_effect=OSError("mock")):
            self.post("library/delete", 503, name="Keep", confirm="Keep")
        self.assertEqual(old, self.get())
        self.restart()
        self.assertEqual(old, self.get())
        self.assertTrue((self.directory / "manifest.json").is_file())
        self.assertEqual(len(list(self.directory.iterdir())), 3)

    def test_linked_store_fails_closed(self):
        self.directory.mkdir(mode=0o700)
        linked = self.directory / "library.json"
        if os.name == "nt":
            # Hard links do not require Developer Mode or elevated privileges.
            target = self.directory.parent / "target.json"
            target.write_text(json.dumps(samples()))
            os.link(target, linked)
        else:
            linked.symlink_to(self.directory / "missing.json")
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
        self.post("preset/christmas", revision=self.get()["revision"], mode=5, speed=17, brightness=23)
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
        refs = json.loads((self.directory/"manifest.json").read_text())
        path = self.directory/(refs["current"]+".json")
        if os.name == "nt":
            alias = self.directory.parent / "linked.json"
            os.link(path, alias)
        else:
            path.chmod(0o644)
        self.restart()
        self.assertTrue(self.get()["recovery"])
        if os.name == "nt":
            alias.unlink()
        else:
            path.chmod(0o600)
        path.write_text("{}")
        self.restart()
        self.assertTrue(self.get()["recovery"])
        self.assertNotIn("Lamp", self.get()["document"]["presets"])

    def test_missing_legacy_primary_requires_recovery(self):
        self.directory.mkdir(mode=0o700)
        backup = self.directory / "previous.json"
        doc = samples()
        doc["zones"][0]["Name"] = "Recover me"
        backup.write_text(json.dumps(doc))
        backup.chmod(0o600)
        self.restart()
        state = self.get()
        self.assertTrue(state["recovery"])
        self.post("library/create", 409, name="Bad", preset=dict(Colors=["Blue"]))
        self.post("power", 409, mode=1)
        backup.write_text("{}")
        self.post("library/recover", 400)
        backup.write_text(json.dumps(doc))
        self.post("library/recover")
        self.restart()
        self.assertEqual(self.get()["document"], doc)
        self.assertFalse(self.get()["recovery"])

    def test_failed_publication_preserves_both_versions(self):
        self.post("library/create", name="Keep", preset=dict(Colors=["White"]))
        before, backup = self.get(), self.get("library/backup")
        replace = storage.publish
        def fail_publish(src, dest):
            if dest.name in ("library.json", "manifest.json"):
                raise OSError("injected")
            replace(src, dest)
        with patch("trimlight_storage.publish", side_effect=fail_publish):
            self.post("library/delete", 503, name="Keep", confirm="Keep")
        self.restart()
        self.assertEqual(before, self.get())
        self.assertEqual(backup, self.get("library/backup"))

    def test_stale_schedule_after_reuse(self):
        self.post("library/create", name="A", preset=dict(Colors=["Blue"]))
        data = self.get("schedules")
        selected = next(e for e in data["effects"] if e["name"] == "A")
        slot = dict(id=0, enable=False, effectId=1, repetition=1,
                    startTime=dict(hours=18,minutes=0), endTime=dict(hours=22,minutes=0))
        body = dict(original=slot, proposed=dict(slot, enable=True, effectId=selected["id"]))
        self.post("library/delete", name="A", confirm="A")
        self.post("library/create", name="B", preset=dict(Colors=["Blue"]))
        self.assertEqual(self.get()["document"]["ids"]["B"], selected["id"])
        self.post("schedules/save", 400, **body)
        self.post("schedules/save", 400, **body, revision=data["revision"], identity=selected["identity"])
        self.post("schedules/save", 400, **body, revision=self.get()["revision"], identity=selected["identity"])
        self.assertEqual(self.get("schedules")["schedules"], data["schedules"])

    def test_stale_christmas(self):
        old = self.get("preset/christmas")
        self.post("library/edit", source="Christmas", name="Christmas", preset=dict(Colors=["Blue"], Brightness=33))
        fields = {k: old[k] for k in ("mode","speed","brightness")}
        self.post("preset/christmas", 400, **fields)
        self.post("preset/christmas", 400, revision=old["revision"], **fields)
        self.assertEqual(self.get("preset/christmas")["brightness"], 33)

    def test_export_roundtrip_at_limit(self):
        from trimlight_library import LIMIT
        exported = large_export()
        doc = json.loads(exported)
        self.assertGreater(len(exported), LIMIT-601)
        body = b'{"revision":"' + self.get()["revision"].encode() + b'","document":' + exported + b'}'
        url = "/offline/api/library/import"
        for value, status in [(body.replace(b'"version":1', b'"version":1,"version":1'),400), (body,200)]:
            self.assertEqual(self.client.post(url, base_url=ORIGIN, data=value,
                                              content_type="application/json").status_code, status)
        self.restart()
        self.assertEqual(self.get()["document"], doc)
        self.post("library/import", 400, document=exported.decode()[:100])

    def test_exact_spacing_all_paths(self):
        layout, presets = house()
        self.post("library/house", zones=layout, presets=presets)
        expected = ([200]*3 + [0xc8c800]*3 + [0]*3)*43
        self.post("action", **activation(self.get("schedules"), name="Everyday"))
        self.assertEqual(self.get("frame")["bulbs"], expected)
        self.post("library/preview", preset=presets["Everyday"])
        self.assertEqual(self.get("frame")["bulbs"], expected)
        self.post("animation-preview/start", name="Everyday", revision=self.get()["revision"],
                  mode=0, speed=0, brightness=200)
        self.assertEqual(self.get("frame")["bulbs"], expected)
        self.post("animation-preview/restore")
        schedules = self.get("schedules")
        effect = next(e for e in schedules["effects"] if e["name"] == "Everyday")
        slot = dict(id=0, enable=False, effectId=1, repetition=1,
                    startTime=dict(hours=18,minutes=0), endTime=dict(hours=22,minutes=0))
        self.post("schedules/save", revision=schedules["revision"], identity=effect["identity"],
                  original=slot, proposed=dict(slot, enable=True, effectId=effect["id"]))
        self.post("clock", value="2026-01-05T19:00")
        self.post("power", mode=2)
        self.assertEqual(self.get("frame")["bulbs"], expected)

    def test_transaction_fault_matrix(self):
        # Inject at each file sync, directory sync and atomic publication.
        # A fault after the commit point may leave the new complete pair visible.
        matrix = ((True, {"fsync": 6, "replace": 4}), (False, {"fsync": 4, "replace": 2}))
        if os.name == "nt":
            # Each MoveFileExW is itself a write-through publication.
            matrix = ((True, {"fsync": 3, "move": 4}), (False, {"fsync": 2, "move": 2}))
        for initial, stages in matrix:
            for method, count in stages.items():
                for fail_at in range(1, count+1):
                    with self.subTest(initial=initial, method=method, fail_at=fail_at):
                        self.directory = self.directory.parent / f"store-{initial}-{method}-{fail_at}"
                        self.store = LibraryStore(self.directory)
                        self.restart()
                        if not initial:
                            self.post("library/create", name="Keep", preset=dict(Colors=["Blue"]))
                            backup = self.get("library/backup")
                        before = self.get()
                        calls = 0
                        target = storage if method == "move" else os
                        original = getattr(target, method)

                        def inject(*args):
                            nonlocal calls
                            calls += 1
                            if calls == fail_at:
                                raise OSError("internal path must stay private")
                            return original(*args)

                        with patch.object(target, method, side_effect=inject):
                            error = self.post("library/create", 503, name="New", preset=dict(Colors=["Red"]))
                            self.assertNotIn("internal path", error["error"])
                        self.assertEqual(calls, fail_at)
                        self.restart()
                        if os.name == "posix" and method == "fsync" and fail_at == count:
                            self.assertIn("New", self.get()["document"]["presets"])
                            self.assertEqual(self.get("library/backup")["document"], before["document"])
                        else:
                            self.assertEqual(before, self.get())
                            if not initial:
                                self.assertEqual(self.get("library/backup"), backup)
                        self.post("library/create", name="Retry", preset=dict(Colors=["Blue"]))

    def test_competing_edits_rename_delete_and_recovery(self):
        from concurrent.futures import ThreadPoolExecutor
        self.post("library/create", name="Porch", preset=dict(Colors=["Blue"]))
        state = self.get("schedules")
        selected = next(e for e in state["effects"] if e["name"] == "Porch")
        clients = [authorized(self.app), authorized(self.app)]

        def submit(index):
            return clients[index].post("/offline/api/library/edit", base_url=ORIGIN,
                json=dict(revision=state["revision"], name=f"Renamed{index}", source="Porch",
                          preset=dict(Colors=["Blue"]))).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(submit, range(2)))
        self.assertEqual(sorted(codes), [200, 400])
        name = f"Renamed{codes.index(200)}"
        self.restart()
        current = self.get("schedules")
        self.assertIn(dict(selected, name=name), current["effects"])
        slot = dict(id=0, enable=False, effectId=1, repetition=1,
                    startTime=dict(hours=18,minutes=0), endTime=dict(hours=22,minutes=0))
        body = dict(original=slot, proposed=dict(slot, enable=True, effectId=selected["id"]),
                    identity=selected["identity"])
        self.post("schedules/save", 400, revision=state["revision"], **body)
        self.post("schedules/save", revision=current["revision"], **body)
        self.post("library/delete", 400, name=name, confirm=name)
        refs = json.loads((self.directory/"manifest.json").read_bytes())
        (self.directory/(refs["current"]+".json")).unlink()
        self.post("library/delete", 409, name=name, confirm=name)
        self.restart()
        self.post("schedules/save", 409, revision=state["revision"], **body)
        self.post("library/recover")
        self.post("schedules/save", 400, revision=state["revision"], **body)
        self.assertIn(selected, self.get("schedules")["effects"])
        self.post("schedules/save", revision=self.get()["revision"], **body)
        self.post("library/delete", 400, name="Porch", confirm="Porch")

    def test_tampered_backup_and_manifest_fail_closed(self):
        self.post("library/create", name="Lamp", preset=dict(Colors=["Blue"]))
        manifest = self.directory/"manifest.json"
        refs = json.loads(manifest.read_bytes())
        (self.directory/(refs["current"]+".json")).unlink()
        self.restart()
        previous = self.directory/(refs["previous"]+".json")
        record = json.loads(previous.read_bytes())
        record["document"]["zones"][0]["Name"] = "Tampered"
        previous.write_text(json.dumps(record))
        self.post("library/recover", 400)
        self.assertTrue(self.get()["recovery"])
        manifest.write_text(json.dumps(dict(refs, previous="../outside")))
        with self.assertRaises(LibraryError):
            self.restart()

    def test_legacy_migration_retires_stale_files(self):
        self.directory.mkdir(mode=0o700)
        old = samples()
        old["zones"][0]["Name"] = "Legacy porch"
        for filename, doc in (("library.json", old), ("previous.json", samples())):
            path = self.directory / filename
            path.write_text(json.dumps(doc))
            path.chmod(0o600)
        self.restart()
        self.assertEqual(self.get()["document"], old)
        self.post("library/create", name="New", preset=dict(Colors=["Red"]))
        self.restart()
        self.assertIn("New", self.get()["document"]["presets"])
        self.assertEqual(self.get("library/backup")["document"], old)
        self.assertTrue((self.directory/"library.legacy").exists())
        (self.directory/"manifest.json").unlink()
        with self.assertRaises(LibraryError):
            self.restart()

    def test_staging_failure_and_cleanup_retry(self):
        self.post("library/create", name="Keep", preset=dict(Colors=["Blue"]))
        before, previous = self.get(), self.get("library/backup")
        for target in ("trimlight_library.tempfile.NamedTemporaryFile", "trimlight_storage.exclusive"):
            with patch(target, side_effect=OSError("injected")):
                self.post("library/delete", 503, name="Keep", confirm="Keep")
            self.restart()
            self.assertEqual(self.get(), before)
            self.assertEqual(self.get("library/backup"), previous)
        unlink = Path.unlink

        def fail_cleanup(path, **kwargs):
            if path.suffix == ".json":
                raise OSError("pruning error")
            unlink(path, **kwargs)

        with patch.object(Path, "unlink", fail_cleanup):
            self.post("library/delete", name="Keep", confirm="Keep")
        self.restart()
        self.assertNotIn("Keep", self.get()["document"]["presets"])
        self.assertEqual(self.get("library/backup")["document"], before["document"])
        self.post("library/create", name="Retry", preset=dict(Colors=["Red"]))
        self.assertEqual(len(list(self.directory.glob("*.json"))), 3)

    def test_timer_restore_reused_slot_and_unchanged_occurrence(self):
        slot = dict(id=0, enable=False, effectId=1, repetition=1,
                    startTime=dict(hours=18, minutes=0), endTime=dict(hours=22, minutes=0))

        def assign(name):
            nonlocal slot
            state = self.get("schedules")
            effect = next(e for e in state["effects"] if e["name"] == name)
            updated = dict(slot, enable=True, effectId=effect["id"])
            self.post("schedules/save", original=slot, proposed=updated,
                      identity=effect["identity"], revision=state["revision"])
            slot = updated
            return effect

        self.post("library/create", name="Alpha", preset=dict(Colors=["Red"]))
        alpha = assign("Alpha")
        self.post("clock", value="2026-02-02T19:00")
        self.post("power", mode=2)
        self.assertEqual(self.get("frame")["bulbs"], [0xff0000]*387)
        self.post("library/preview", preset=dict(Colors=["Green"]))
        assign("White")
        self.post("library/delete", name="Alpha", confirm="Alpha")
        self.post("library/create", name="Beta", preset=dict(Colors=["Blue"]))
        beta = assign("Beta")
        self.assertEqual(alpha["id"], beta["id"])
        self.assertNotEqual(alpha["identity"], beta["identity"])
        self.post("animation-preview/restore")
        self.assertEqual(self.get("frame")["bulbs"], [255]*387)
        self.post("library/preview", preset=dict(Colors=["Green"]))
        self.post("library/edit", source="Beta", name="Beta", preset=dict(Colors=["Yellow"]))
        self.post("animation-preview/restore")
        self.assertEqual(self.get("frame")["bulbs"], [255]*387)
        self.post("power", mode=0)
        self.assertEqual(self.get("frame")["bulbs"], [0]*387)
        self.post("power", mode=2)
        self.assertEqual(self.get("frame")["bulbs"], [0xffff00]*387)

    def test_padded_maps_and_collisions(self):
        layout, presets = house()
        raw = presets["Nebraska"]
        raw["Zones"]["01"] = raw["Zones"].pop("1")
        raw["ZoneEffects"] = {"018": dict(Colors=["Blue"])}
        self.post("library/house", zones=layout, presets=presets)
        self.restart()
        before = self.get()
        self.assertEqual(before["document"]["presets"], presets)
        self.post("library/preview", preset=raw)
        self.assertEqual(self.get("frame")["bulbs"][-10:], [255]*10)
        self.assertEqual(self.get("animation-preview/preset?name=Nebraska")["colors"], ["Red","Green"])
        for field, key, value in (("Zones", "1", "Red"), ("ZoneEffects", "18", dict(Colors=["Red"]))):
            bad = deepcopy(raw)
            bad[field][key] = value
            self.post("library/edit", 400, name="Nebraska", source="Nebraska", preset=bad)
        self.post("library/zones", 400, zones=[layout[0], dict(layout[1], Zone="01"), *layout[2:]])
        self.assertEqual(before, self.get())

    def test_stale_activation_by_name_and_number(self):
        self.post("library/create", name="Alpha", preset=dict(Colors=["Red"]))
        state = self.get("schedules")
        alpha = next(e for e in state["effects"] if e["name"] == "Alpha")
        self.post("library/delete", name="Alpha", confirm="Alpha")
        self.post("library/create", name="Alpha", preset=dict(Colors=["Blue"]))
        current = self.get("schedules")
        replacement = next(e for e in current["effects"] if e["name"] == "Alpha")
        self.assertEqual(alpha["id"], replacement["id"])
        self.assertNotEqual(alpha["identity"], replacement["identity"])
        for command in (dict(command="preset", name="Alpha"), dict(command="saved_effect", effectId=alpha["id"])):
            self.post("solid", color="#112233")
            self.post("action", 400, **command)
            self.post("action", 400, **command, revision=current["revision"], identity=alpha["identity"])
            self.post("action", 400, **command, revision=state["revision"], identity=replacement["identity"])
            self.assertEqual(self.get("frame")["bulbs"], [0x112233]*387)
            self.post("action", **command, revision=current["revision"], identity=replacement["identity"])
            self.assertEqual(self.get("frame")["bulbs"], [255]*387)

    def test_deleted_manual_snapshot_never_restores_recycled_effect(self):
        self.post("library/create", name="Alpha", preset=dict(Colors=["Red"]))
        self.post("action", **activation(self.get("schedules"), name="Alpha"))
        self.post("library/preview", preset=dict(Colors=["Green"]))
        self.post("library/delete", name="Alpha", confirm="Alpha")
        self.post("library/create", name="Beta", preset=dict(Colors=["Blue"]))
        self.post("animation-preview/restore")
        self.assertEqual(self.get("frame")["bulbs"], [0]*387)
        self.post("power", mode=1)
        self.assertEqual(self.get("frame")["bulbs"], [0]*387)
