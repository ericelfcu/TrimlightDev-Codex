"""Isolated Serve fixtures. No Tailscale daemon, network, sudo, Pi or real device."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from deploy.pi import access
from v2 import pi, platform, remote, web
from v2.engine import Engine
import test_v2_pi as fixtures

NAME="lamp.synthetic.ts.net"
URL="https://"+NAME
LAN="https://trimlight.local"
LOCAL="1"*64
KEY="2"*64


class RemoteTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve()
        self.status=self.root/"status"
        self.cli=self.root/"fake"
        self.cli.touch()
        self.enterContext(patch.multiple(remote,STATUS=self.status,CLI=self.cli))
        self.enterContext(patch.multiple(access,PREF=self.root/"prefs",RUN=self.root,
                                        PROXY=self.root/"proxy",SOCKET=self.root/"fake.sock"))
        self.report=dict(host=NAME,connected=True,gateway=True,serve=True,configured=True,
                         key=KEY,time=time.monotonic())
        self.publish()
        self.commands=[]
        self.config={}
        self.online=True
        self.enterContext(patch.object(access,"execute",side_effect=self.fake))
        self.enterContext(patch.object(Path,"is_socket",return_value=True))

    def publish(self,**updates):
        self.status.write_text(json.dumps(self.report|updates))

    def fake(self,*command):
        self.commands.append(command)
        if command[0]==access.CLI:
            if not self.online:
                raise OSError()
            if command[1]=="status":
                return json.dumps(dict(BackendState="Running",Self=dict(DNSName=NAME+".",Online=True),
                    CurrentTailnet=dict(MagicDNSEnabled=True),CertDomains=[NAME]))
            if command[2]=="status":
                return json.dumps(self.config)
            if command[-1]=="off":
                self.config={}
            else:
                self.assertEqual(command[1:],("serve","--bg","--https=443","unix:"+str(access.SOCKET)))
                self.config=access.serve_config(NAME)
        else:
            self.assertEqual(command[0],"/usr/bin/systemctl")
            self.assertEqual(command[-1],access.UNIT)

    def client(self):
        f=fixtures.ApplianceTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.engine=Engine(self.root/"edge",platform.Physical(None))
        with self.engine.session() as s:
            s.update(f.s)
            self.engine.save(s)
        with patch.dict(os.environ,V2_PROXY_KEY=LOCAL,V2_ORIGIN=LAN):
            return web.create(self.engine,"control",pi_hosts=pi.HOSTS).test_client()

    def post(self,c,op="state",url=URL,headers=None,**extra):
        h={"Origin":url,"X-V2-Proxy":LOCAL}
        if url==URL:
            h.update({"X-V2-Proxy":KEY,"X-V2-Peer":"100.65.0.1"})
        return c.post("/api",base_url=url,json=dict(op=op,**extra),headers=h|(headers or {}))

    def test_simultaneous_and_revocation(self):
        c=self.client()
        for url in (LAN,"https://192.168.22.63",URL):
            self.assertEqual(self.post(c,url=url).status_code,401)
            res=self.post(c,"login",url,name="admin",password=fixtures.PASSWORD)
            self.assertEqual(res.status_code,200)
            for value in ("Secure","HttpOnly","SameSite=Strict","__Host-v2"):
                self.assertIn(value,res.headers["Set-Cookie"])
            self.assertTrue(res.json[0]["remote"]["enabled"])
            self.assertNotIn(KEY,res.text)
        self.assertEqual(self.post(c,url=LAN).status_code,200)
        self.assertEqual(self.post(c).status_code,200)
        for changed in ({"time":time.monotonic()-96},{"time":time.monotonic()+120},{"connected":False},{"gateway":False},{"serve":False},
                        {"host":"bad.invalid"},{"configured":False}):
            self.publish(**changed)
            self.assertEqual(self.post(c).status_code,403)
            self.assertEqual(self.post(c,url=LAN).status_code,200)
        self.publish(key="3"*64)
        self.assertEqual(self.post(c,headers={"X-V2-Proxy":"3"*64}).status_code,401)
        self.status.unlink()
        self.assertEqual(self.post(c).status_code,403)
        self.assertEqual(self.post(c,url=LAN).status_code,200)
        self.assertEqual(self.commands,[])

    def test_spoof_and_roles(self):
        c=self.client()
        for change in ({"Host":"other.synthetic.ts.net"},{"Origin":LAN},{"Origin":"null"},
                       {"X-V2-Peer":"127.0.0.1"},{"X-V2-Peer":"100.64.1.1, 10.0.0.1"},
                       {"X-V2-Proxy":LOCAL},{"X-V2-Proxy":""},{"X-Forwarded-Host":NAME},
                       {"Forwarded":"by=proxy"},{"Tailscale-Funnel-Request":"?1"}):
            self.assertEqual(self.post(c,headers=change).status_code,403)
        self.assertEqual(self.post(c,url=LAN,headers={"X-V2-Proxy":KEY}).status_code,403)
        self.assertTrue(remote.peer("fd7a:115c:a1e0::100"))
        res=self.post(c,"login",name="family",password=fixtures.PASSWORD)
        state,csrf=res.json
        self.assertNotIn("remote",state)
        for op,h in (("favorite",{}),("settings.role",{"X-CSRF":csrf}),
                     ("approve",{"X-CSRF":csrf}),("settings.remote",{"X-CSRF":csrf})):
            self.assertEqual(self.post(c,op,headers=h,revision=state["revision"]).status_code,403)
        self.assertEqual(self.commands,[])

    def test_reboot_outage_and_disable(self):
        access.manage(["on",NAME])
        self.assertTrue(remote.status()[0]["enabled"])
        self.status.unlink()
        self.assertIsNone(remote.status()[1])
        self.assertTrue(access.refresh())
        self.online=False
        self.assertFalse(access.refresh())
        self.assertFalse(remote.status()[0]["enabled"])
        self.online=True
        self.assertTrue(access.refresh())
        access.manage(["off"])
        self.assertFalse(access.PREF.exists())
        self.assertFalse(access.PROXY.exists())
        self.assertEqual(self.config,{})
        self.assertFalse(access.refresh())
        self.assertFalse(remote.status()[0]["enabled"])

    def test_foreign_or_funnel(self):
        for name in ("fake.ts.net", "other.synthetic.ts.net", NAME+":443",NAME+"\n",NAME+"/a"):
            with self.assertRaises(ValueError):
                access.manage(["on",name])
        for extra in ({"AllowFunnel":{NAME+":443":True}},{"Foreground":{"foreign":{}}}):
            self.config=access.serve_config(NAME)|extra
            with self.assertRaises(ValueError):
                access.manage(["on",NAME])
        self.assertFalse(access.PREF.exists())
        self.assertTrue(all(c[1]=="status" or c[2]=="status" for c in self.commands))

    def test_interrupted_activation_and_offline_disable(self):
        with patch.object(access,"current",side_effect=[{},OSError()]):
            with self.assertRaises(OSError):
                access.manage(["on",NAME])
        self.assertFalse(access.PREF.exists())
        self.assertFalse(access.PROXY.exists())
        self.assertFalse(access.refresh())
        access.manage(["on",NAME])
        self.online=False
        access.manage(["off"])
        self.assertFalse(remote.status()[0]["enabled"])

    def test_queued_after_disable(self):
        c=self.client()
        with patch.object(remote,"status",side_effect=[remote.status(),({},None)]):
            self.assertEqual(self.post(c,"login",name="admin",password=fixtures.PASSWORD).status_code,403)
        self.assertEqual(self.commands,[])
