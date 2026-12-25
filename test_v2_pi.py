"""Private temporary households and injected transports only."""
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from v2 import pi, platform, archives, web
from v2.engine import Engine, initial
from test_v2_acceptance import fixture
from test_v2_settings import JPEG
from test_v2_web import PASSWORD


class ApplianceTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.pin=platform.fingerprint("synthetic-edge")
        payload=fixture()["payload"]
        record=payload["current"]
        members=dict(admin=web.account(PASSWORD,True),family=web.account(PASSWORD,False))
        identity=record["identities"]["Halloween"]
        members["family"].update(liveAccess=True,favorites=[identity],preferences={"theme":"dark"})
        self.s=dict(initial(),schema=3,record=record,plan=next(iter(payload["plans"].values())),
                    users=members,owners={identity:"family"},private={identity:True},
                    pin=self.pin,approvedWiring="approved",review="reviewed",manual=100,
                    devices=[{"name":"synthetic"}],photos=[dict(name="Front",image=JPEG,
                    points=[[[0,0],[10000,10000]] for _ in range(18)])],
                    history=[["2026-01-01T00:00:00+00:00","Fixture"]])
        self.file=self.root/"transfer.json"
        for target in ("v2.platform.vault","v2.platform.EdgeAPI._request"):
            guard=patch(target,side_effect=AssertionError("No controller access"))
            guard.start()
            self.addCleanup(guard.stop)

    def test_worker_watchdog(self):
        with patch.dict(os.environ,{"WATCHDOG_USEC":"300000000","NOTIFY_SOCKET":"@test-watchdog"}), \
                patch.object(pi.socket,"AF_UNIX",1,create=True),patch.object(pi.socket,"socket") as factory:
            pi.watchdog()
            channel=factory.return_value.__enter__.return_value
            channel.sendto.assert_called_once_with(b"WATCHDOG=1","\0test-watchdog")
            os.environ.pop("NOTIFY_SOCKET")
            pi.watchdog()
            self.assertEqual(factory.call_count,1)
        unit=(Path(__file__).parent/"deploy/pi/trimlight-v2.service").read_text()
        for directive in ("Restart=on-failure","WatchdogSec=300","NotifyAccess=main"):
            self.assertIn(directive,unit)

    def test_portable_round_trip(self):
        archives.write_archive(self.file,self.s,False)
        clean=pi.portable(archives.read_archive(self.file,False))
        self.assertEqual(clean["source"],self.pin)
        self.assertFalse(any(clean[k] for k in ("pin","approvedWiring","review","manual","authority","devices")))
        self.assertNotEqual(clean["users"]["admin"]["token"],self.s["users"]["admin"]["token"])
        export=self.root/"back.json"
        archives.write_archive(export,clean,False)
        restored=Engine(self.root/"copy",platform.Physical(None))
        platform.restore_household(restored,export)
        with restored.session() as r:
            for key in ("record","plan","owners","private","photos","users"):
                self.assertEqual(r[key],clean[key])
            self.assertIn(self.s["history"][0],r["history"])
            self.assertEqual(len(r["record"]["document"]["zones"]),18)
            self.assertEqual(r["record"]["document"]["zones"][-1]["End"],387)
            self.assertEqual(r["users"]["family"]["hash"],self.s["users"]["family"]["hash"])
            self.assertTrue(r["users"]["family"]["liveAccess"])

    def test_invalid_transfer(self):
        for fields in (dict(pending={"target":{}}),dict(source="other"),dict(schema=999)):
            with self.assertRaises(ValueError):
                pi.portable(dict(self.s,**fields))
        archives.write_archive(self.file,self.s,False)
        self.file.write_bytes(self.file.read_bytes().replace(b"Halloween",b"Altered"))
        with self.assertRaises(ValueError):
            archives.read_archive(self.file,False)

    def test_authenticated_https(self):
        origin="https://trimlight.local"
        proxy="a"*64
        e=Engine(self.root/"edge",platform.Physical(None))
        with e.session() as s:
            s.update(self.s)
            e.save(s)
        with patch.dict(os.environ,{"V2_ORIGIN":origin,"V2_PROXY_KEY":proxy}):
            client=web.create(e,"observe",pi_hosts=pi.HOSTS).test_client()
        headers={"Origin":origin,"X-V2-Proxy":proxy}
        login=dict(op="login",name="family",password=PASSWORD)
        for change in ({"Origin":"http://trimlight.local"},{"X-V2-Proxy":"wrong"},
                       {"X-Forwarded-For":"127.0.0.1"},{"Host":"elsewhere.local"}):
            self.assertEqual(client.post("/api",base_url=origin,json=login,headers=headers|change).status_code,403)
        res=client.post("/api",base_url=origin,json=login,headers=headers)
        state,csrf=res.get_json()
        for token in ("Secure","HttpOnly","SameSite=Strict","__Host-v2"):
            self.assertIn(token,res.headers["Set-Cookie"])
        self.assertNotIn("pin",state)
        alternate="https://192.168.22.63"
        other=headers|{"Origin":alternate}
        for url,h in ((origin,other),(alternate,headers),(origin,headers|{"X-Real-IP":"bogus"}),
                      (origin,headers|{"Host":"trimlight.local:8443"})):
            self.assertEqual(client.post("/api",base_url=url,json=login,headers=h).status_code,403)
        client.set_cookie("__Host-v2",client.get_cookie("__Host-v2",domain="trimlight.local").value,
                          domain="192.168.22.63")
        self.assertEqual(client.post("/api",base_url=alternate,json={"op":"state"},headers=other).status_code,401)
        self.assertEqual(client.post("/api",base_url=alternate,json=login,headers=other).status_code,200)
        self.assertEqual(client.post("/api",base_url=origin,json={"op":"state"},headers=headers).status_code,200)
        for op in ("favorite","switch","approve"):
            extra={} if op=="favorite" else {"X-CSRF":csrf}
            self.assertEqual(client.post("/api",base_url=origin,headers=headers|extra,
                json=dict(op=op,revision=state["revision"],confirm=True)).status_code,403)

    if os.name=="posix":
        def test_publish_backup_retention(self):
            archives.write_archive(self.file,self.s,False)
            clean=pi.portable(pi.receive(self.root,io.BytesIO(self.file.read_bytes())))
            pi.restore_new(self.root,clean)
            with self.assertRaises(ValueError):
                pi.restore_new(self.root,clean)
            with pi.singleton(self.root):
                with self.assertRaises(BlockingIOError):
                    with pi.singleton(self.root):
                        self.fail()
            manual=pi.backup(self.root,"upgrade")
            for _ in range(4):
                latest=pi.backup(self.root,"daily",2)
            self.assertEqual(len(list(latest.parent.glob("daily-*.json"))),2)
            self.assertTrue(manual.exists())
            self.assertEqual(latest.stat().st_mode&0o777,0o600)
            with patch.object(archives,"write_archive",side_effect=OSError):
                with self.assertRaises(OSError):
                    pi.backup(self.root,"daily",1)
            self.assertEqual(len(list(latest.parent.glob("daily-*.json"))),2)
            recovered=self.root/"rehearsal"
            pi.restore_new(recovered,archives.read_archive(latest,False))
            self.assertEqual(pi.read_state(recovered)["record"],clean["record"])

        def test_host_transfer_and_restore(self):
            pi.restore_new(self.root,self.s)
            engine=Engine(self.root/"edge",platform.Physical(None))
            with engine.session() as state:
                state.update(review="approved",reviewWiring=state["approvedWiring"],conflict=False)
                engine.save(state)
            real=pi.host_key
            with patch.object(pi,"host_key",return_value="board-a"):
                pi.designate(self.root,True)
                approved=pi.read_state(self.root)
                self.assertTrue(pi.authorized(approved))
                pi.upgrade_safe(dict(approved,authority=True,isolation="verified"))
                pi.restore_new(self.root/"restored",approved)
                self.assertFalse(pi.authorized(pi.read_state(self.root/"restored")))
                self.assertFalse(pi.authorized(pi.portable(approved)))
            with patch.object(pi,"host_key",return_value="board-b"):
                self.assertFalse(pi.authorized(approved))
                with self.assertRaises(ValueError):
                    pi.upgrade_safe(dict(approved,authority=True,isolation="verified"))
            with patch.object(Path,"read_bytes",side_effect=[b"abcd0123",b"a"*32]*2):
                self.assertNotEqual(real(approved),real(dict(approved,pin="different")))
            pi.designate(self.root,False)
            self.assertIsNone(pi.read_state(self.root)["hostApproval"])

        def test_service_restart_no_controller_requests(self):
            pi.restore_new(self.root,self.s)
            creds=self.root/"creds"
            creds.mkdir()
            (creds/"proxy").write_text("a"*64)
            (creds/"edge").write_text("synthetic")
            server=Mock()
            event=Mock()
            event.wait.return_value=True
            with patch.dict(os.environ,{"V2_ORIGIN":"https://trimlight.local","CREDENTIALS_DIRECTORY":str(creds)}), \
                    patch.dict("sys.modules",waitress=Mock(create_server=server)), \
                    patch.object(platform,"require_live"),patch.object(pi.signal,"signal"), \
                    patch.object(pi,"threading",Mock(Event=lambda:event)):
                for mode,grant in (("observe",False),("control",False),("control",True)):
                    with patch.object(pi,"authorized",return_value=grant),patch.object(platform,"open_engine",wraps=platform.open_engine) as opened:
                        pi.serve(self.root,mode)
                        self.assertEqual(opened.call_args.args[1],"control" if grant else "observe")
                    self.assertFalse(pi.read_state(self.root)["authority"])
                self.assertEqual(server.return_value.close.call_count,3)
                self.assertEqual(server.call_args.kwargs["host"],"127.0.0.1")
