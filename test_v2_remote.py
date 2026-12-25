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
        self.enterContext(patch.object(access,"ready",return_value=True))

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
        for op in ("approve","primary","automatic","supervise","ackFault","returnTimer","timerBackup","nativePreview","nativeApply","nativeResolve","nativeFinish"):
            self.assertEqual(self.post(c,op,headers={"X-CSRF":res.json[1]},revision=res.json[0]["revision"]).status_code,403)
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
        original=access.current
        calls=0
        def interrupted():
            nonlocal calls
            calls+=1
            if calls==2:
                raise OSError("sensitive")
            return original()
        with patch.object(access,"current",side_effect=interrupted):
            with self.assertRaisesRegex(access.Failure,"REMOTE-09"):
                access.manage(["on",NAME])
        self.assertFalse(self.config)
        self.assertFalse(access.PREF.exists())
        self.assertFalse(access.PROXY.exists())
        self.assertFalse(access.refresh())
        access.manage(["on",NAME])
        self.online=False
        with self.assertRaisesRegex(access.Failure,"REMOTE-11"):
            access.manage(["off"])
        self.assertFalse(remote.status()[0]["enabled"])
        self.online=True
        access.manage(["off"])
        self.assertFalse(self.config)

    def test_queued_after_disable(self):
        c=self.client()
        with patch.object(remote,"status",side_effect=[remote.status(),({},None)]):
            self.assertEqual(self.post(c,"login",name="admin",password=fixtures.PASSWORD).status_code,403)
        self.assertEqual(self.commands,[])

    def test_gateway_unit_home_and_security(self):
        unit=(Path(access.__file__).parent/"trimlight-remote.service").read_text().splitlines()
        for directive in ("DynamicUser=yes","Environment=HOME=/run/trimlight-remote",
                          "RuntimeDirectory=trimlight-remote","RuntimeDirectoryMode=0700",
                          "LoadCredential=gateway.json:/etc/trimlight-v2/gateway.json",
                          "NoNewPrivileges=yes","ProtectHome=yes","ProtectSystem=strict",
                          "UMask=0077","Restart=on-failure","Type=exec"):
            self.assertIn(directive,unit)

    def test_cleanup_order_under_restart(self):
        def inspect(*cmd):
            if cmd[1]=="stop":
                self.assertFalse(self.status.exists())
                self.assertFalse(access.PREF.exists())
                self.assertTrue(access.PROXY.exists())
            return self.fake(*cmd)
        with patch.object(access,"execute",side_effect=inspect):
            for _ in range(2):
                access.manage(["on",NAME])
                access.manage(["off"])
                self.assertFalse(access.PROXY.exists())
            with patch.object(access,"refresh",side_effect=OSError("sensitive")):
                with self.assertRaisesRegex(access.Failure,"REMOTE-10"):
                    access.manage(["on",NAME])
            self.assertFalse(self.config)
            self.assertFalse(access.PROXY.exists())

    def test_stop_failure_retains_credential_but_revokes(self):
        access.manage(["on",NAME])
        def fail_stop(*cmd):
            if cmd[1]=="stop":
                raise OSError("synthetic")
            return self.fake(*cmd)
        with patch.object(access,"execute",side_effect=fail_stop):
            with self.assertRaisesRegex(access.Failure,"REMOTE-11"):
                access.manage(["off"])
        self.assertTrue(access.PROXY.exists())
        self.assertFalse(self.config)
        self.assertFalse(access.refresh())
        access.manage(["off"])
        self.assertFalse(access.PROXY.exists())

    def test_stages_and_sanitization(self):
        for stage in (1,2,3,4,5,6,7,8,10):
            def fail(*cmd):
                if cmd[1]=="show":
                    return b"243" if stage==5 else b"1"
                if stage==2 and cmd[1]=="status":
                    data=json.loads(self.fake(*cmd))
                    return json.dumps(data|{"CertDomains":[]})
                if (stage==1 and cmd[1]=="status" or stage==3 and cmd[1]=="serve" or
                    stage in (5,6) and cmd[1]=="restart" or stage==8 and "--bg" in cmd):
                    raise OSError("synthetic-credential")
                return self.fake(*cmd)
            def generate(host,key):
                if stage==4:
                    raise OSError(key+"synthetic-credential")
                return {}
            with self.subTest(stage=stage), patch.object(access,"execute",side_effect=fail), \
                    patch.object(access,"gateway",side_effect=generate), \
                    patch.object(access,"ready",return_value=stage!=7), \
                    patch.object(access.time,"sleep"),patch.object(access,"refresh",return_value=False):
                with self.assertRaises(access.Failure) as error:
                    access.manage(["on",NAME])
                self.assertEqual(error.exception.code,stage)
                self.assertNotIn("synthetic-credential",str(error.exception))
                self.assertFalse(self.config)
                self.assertFalse(access.PROXY.exists())

    def test_refuse_unowned_matching_endpoint(self):
        self.config=access.serve_config(NAME)
        with self.assertRaisesRegex(access.Failure,"REMOTE-03"):
            access.manage(["on",NAME])
        self.assertEqual(self.config,access.serve_config(NAME))

    def test_preflight_credential_failure(self):
        with patch.object(access,"execute",side_effect=[b"0",b"status=243/CREDENTIALS"]):
            self.assertEqual(access.startup_error().code,5)
