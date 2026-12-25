"""Cold migration, integrity, crash and privilege fixtures in throwaway directories."""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from werkzeug.exceptions import Forbidden

import trimlight_library as lib
from v2 import archives
from v2.engine import Engine, initial
from v2.platform import Simulator, SIM, restore_household
from v2.web import account


class HouseholdArchives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = account("fake-practice-password", True)
        cls.family = account("fake-practice-member", False)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "practice"
        self.root.mkdir(mode=0o700)
        self.db = self.root / "household.sqlite"
        doc = lib.samples()
        doc.update(version=2, groups=lib.initial_groups(doc["zones"]), motions={})
        doc["groups"][0]["points"] = [[0, 30], [100, 200]]
        for n in range(10):
            name=f"Seasonal {n}"
            doc["presets"][name]=dict(Colors=["Blue","White"], BulbsPerColor=2)
            doc["ids"][name]=n+20
        self.record = lib.snapshot(doc)
        self.identity = self.record["identities"]["CandyCane"]
        self.plan = dict(zone="America/Chicago",owner="native",rules=[
            dict(identity=self.identity,start="17:00",end="23:00",days=[1,3,4],enabled=True)])
        self.users = deepcopy(dict(admin=self.admin,guest=self.family))
        self.users["guest"]["favorites"].append(self.identity)
        self.saved = dict(initial(), revision=9, record=self.record, users=self.users,
                          plan=self.plan, pin=SIM, manual=100, authority=False,
                          simulated={"switchState":0,"effects":[],"currentEffect":{}})

    def seed(self):
        db=sqlite3.connect(self.db)
        try:
            db.execute("CREATE TABLE household(id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("INSERT INTO household VALUES(1,?)",(json.dumps(self.saved),))
            db.commit()
        finally:
            db.close()

    def test_upgrade_and_restart_once(self):
        self.seed()
        for _ in range(2):
            e=Engine(self.root,Simulator())
            with e.session() as s:
                self.assertEqual(s["schema"],3)
                self.assertEqual(s["revision"],10)
                for key in ("record","users","manual","plan","authority","simulated"):
                    self.assertEqual(s[key],self.saved[key])
        original,=archives.info(e)["backups"]
        self.assertEqual(archives.read_archive(self.root/"backups"/original,True),self.saved)

    def test_failed_backup_leaves_old_database_and_can_resume(self):
        self.seed()
        with patch("v2.archives.storage.publish",side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                Engine(self.root,Simulator())
        db=sqlite3.connect(self.db)
        try:
            self.assertEqual(json.loads(db.execute("SELECT body FROM household").fetchone()[0]),self.saved)
        finally:
            db.close()
        with Engine(self.root,Simulator()).session() as s:
            self.assertEqual(s["schema"],3)

    def test_invalid_legacy_database_unchanged(self):
        self.saved["record"]["document"]["presets"]["CandyCane"]["Type"]="Unverified"
        self.seed()
        with self.assertRaises(ValueError):
            Engine(self.root,Simulator())
        self.assertFalse((self.root/"backups").exists())

    def test_restore_uses_separate_database_preserving_passwords(self):
        self.seed()
        e=Engine(self.root,Simulator())
        with e.session() as s:
            s["plan"]["rules"][0]["name"]="Porch at dusk"
            e.save(s)
            prev=deepcopy(s)
            result=archives.command(e,s,dict(op="backup"),"admin","practice")
            name=result["id"]
            self.assertNotIn("hash",result)
            self.assertEqual(archives.command(e,s,dict(op="verify",id=name),"admin","practice")["id"],name)
            archives.command(e,s,dict(op="recover",id=name,confirm=True),"admin","practice")
            self.assertEqual(prev,s)
        folder,=self.root.glob("recovery-*")
        with Engine(folder/"practice",Simulator()).session() as recovered:
            for key in ("record","users","plan","simulated","photos"):
                self.assertEqual(recovered[key],prev[key])
            self.assertFalse(recovered["authority"])
        file=self.root/"backups"/name
        obj=json.loads(file.read_text(encoding="utf-8"))
        obj["data"]["state"]["users"]["guest"]["admin"]=True
        file.write_bytes(lib.encode(obj))
        with self.assertRaises(ValueError):
            restore_household(Engine(self.root/"invalid",Simulator()),file)

    def test_browser_v1_import_and_invalid_inputs(self):
        e=Engine(self.root,Simulator())
        payload=dict(current=self.record,previous=self.record,plans={SIM:self.plan},version=1)
        archive=lib.encode(dict(payload=payload,checksum=lib.revision(payload))).decode()
        with e.session() as s:
            s["users"]=self.users
            for operation in ("backup","import","verify","recover"):
                with self.assertRaises(Forbidden):
                    archives.command(e,s,dict(op=operation),"guest","practice")
            for invalid in (archive.replace("CandyCane","Changed"),'{"payload":1,"payload":2}',"[]"):
                with self.assertRaises(ValueError):
                    archives.command(e,s,dict(op="import",archive=invalid),"admin","practice")
            for value in ("../../secret","C:\\Windows","/etc/passwd"):
                with self.assertRaises(ValueError):
                    archives.command(e,s,dict(op="recover",id=value,confirm=True),"admin","practice")
            archives.command(e,s,dict(op="import",archive=archive),"admin","practice")
            self.assertEqual(s["users"],self.users)
            self.assertEqual(s["record"],self.record)
            self.assertEqual(s["plan"],self.plan)
            self.assertFalse(s["authority"])
            self.assertTrue(s["review"])
            with self.assertRaises(ValueError):
                archives.command(e,s,dict(op="import",archive=archive),"admin","practice")

    def test_backup_invalid_permissions_and_groups(self):
        for change in [
            dict(private={self.identity:True}),
            dict(private={self.identity:"false"}),
            dict(owners={self.identity:"unknown"}),
            dict(photos=[dict(name="X",image="file://secret",points=[])]),
            dict(shortcuts=[dict(name="West",groups=[-1])]),
            dict(schema=4)
        ]:
            with self.assertRaises(ValueError):
                archives.validate_state(dict(self.saved,**change))

    def test_archive_photo_and_shortcut_preservation(self):
        from base64 import b64encode
        # Synthetic bounded JPEG header, enough to exercise storage without real imagery.
        data=bytes.fromhex("ffd8ffc0000b080001000101011100ffda0002ffd9")
        item=dict(name="Mock",image="data:image/jpeg;base64,"+b64encode(data).decode(),
                  points=[[[10,10],[200,200]]]+[[] for _ in range(17)])
        self.saved.update(photos=[item],shortcuts=[dict(name="Front",groups=[0,1])])
        self.seed()
        engine=Engine(self.root,Simulator())
        old,=archives.info(engine)["backups"]
        restored=Engine(self.root/"copy",Simulator())
        restore_household(restored,self.root/"backups"/old)
        with restored.session() as state:
            self.assertEqual(state["photos"],[item])
            self.assertEqual(state["shortcuts"],self.saved["shortcuts"])

    def test_group_preset_roundtrip(self):
        from v2.designer import design,preview_data
        self.seed()
        engine=Engine(self.root,Simulator())
        with engine.session() as s:
            s["shortcuts"]=[dict(name="North",groups=[0,1]),dict(name="Both",groups=[0,2])]
            draft=dict(whole=False,mode=6,speed=80,brightness=200,areas=[
                dict(name="Peaks",groups=[0,1],offset=3,steps=[
                    dict(count=5,color="#ff0000"),dict(count=4,color="#000000")]),
                dict(name="Lower",groups=[2],steps=[dict(count=1,color="#00ff00")])])
            design(engine,s,dict(op="create",name="Peaks",shared=True,draft=draft),"admin")
            key=s["record"]["identities"]["Peaks"]
            s["users"]["guest"]["favorites"].append(key)
            s["plan"]["location"]=dict(latitude=41.88,longitude=-87.63)
            s["plan"]["rules"][0].update(identity=key,startSolar="sunset",startOffset=-13,endSolar="sunrise")
            expected=preview_data(s,"Peaks")
            engine.save(s)
            path=self.root/"backups"/archives.snapshot(engine,s,"manual")
        restored=Engine(self.root/"restored",Simulator())
        restore_household(restored,path)
        with restored.session() as s:
            self.assertEqual(s["designs"][key],draft)
            self.assertEqual(preview_data(s,"Peaks"),expected)
            self.assertIn(key,s["users"]["guest"]["favorites"])
            self.assertEqual(s["plan"]["rules"][0]["identity"],key)
            self.assertEqual(len(s["shortcuts"]),2)

    def test_physical_automation_prohibited_even_with_simulation_flag(self):
        from v2.platform import Physical, GuardedAPI, EdgeAPI
        for cls in (EdgeAPI, GuardedAPI):
            # Construction does not read credentials or create a socket.
            api=cls(keys=lambda: self.fail("credential read"), connection=lambda *_: self.fail("network"))
            for flag in (False,True):
                self.assertFalse(Physical(api,True,simulated=flag).automation_allowed)
        self.assertFalse(Physical(object(),True).automation_allowed)

    def test_browser_api_isolated_copy(self):
        from v2.web import create
        e=Engine(self.root,Simulator())
        with e.session() as state:
            state.update(users=self.users)
            e.save(state)
        client=create(e,"practice").test_client()
        origin="http://127.0.0.1:8765"
        headers={"Origin":origin}
        def request(op, **data):
            return client.post("/api",base_url=origin,headers=headers,json=dict(op=op,**data))
        def login(user,password):
            state,csrf=request("login",name=user,password=password).get_json()
            headers["X-CSRF"]=csrf
            return state
        state=login("admin","fake-practice-password")
        payload=dict(version=1,current=self.record,previous=self.record,plans={SIM:self.plan})
        archive=lib.encode(dict(payload=payload,checksum=lib.revision(payload))).decode()
        imported=request("import",revision=state["revision"],archive=archive)
        self.assertEqual(imported.status_code,200)
        revision=imported.get_json()[0]["revision"]
        backup=request("backup",revision=revision).get_json()
        self.assertNotIn("hash",backup)
        for op in ("verify","recover"):
            result=request(op,revision=revision,id=backup["id"],confirm=True)
            self.assertEqual(result.status_code,200)
            self.assertNotIn("users",result.get_json())
        family=login("guest","fake-practice-member")
        self.assertNotIn("backups",family)
        for op in ("backup","verify","recover","import"):
            self.assertEqual(request(op,revision=family["revision"],id=backup["id"]).status_code,403)
