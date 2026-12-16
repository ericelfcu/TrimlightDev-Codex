"""Synthetic Private Ethernet, intercepted HTTPS gateway and no real firewall calls."""
import base64
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import control_center as center
import home_network as lan
import test_trimlight_companion as fixtures
from trimlight_automation import Plans
from trimlight_companion import create_companion
from trimlight_library import LibraryStore
from trimlight_mobile import MARKER, PEER, MobileAccess, UNTRUSTED

HOST="192.168.22.86"
CIDR="192.168.22.0/24"
SELECTION=dict(host=HOST,range=CIDR,profile="a"*64,adapter="Ethernet 4",label="MATTHEW71")
POLICY=dict(mode="subnet",host=HOST,range=CIDR,profile=SELECTION["profile"])
PASSWORD="syntheticOnly"*4


class SubnetTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.binary=self.root/"caddy.exe"
        self.binary.write_bytes(b"fixture")
        self.settings=dict(center.DEFAULT,host=HOST,caddy=str(self.binary),https_network=POLICY)
        self.access=center.access_for(self.settings,PASSWORD)
        self.access.network_guard=Mock(return_value=True)

    def test_never_infer_subnet_or_widen_it(self):
        for options in (dict(mode="devices"),dict(mode="any"),dict(range="192.168.22.0/23"),
                        dict(range="192.168.23.0/24"),dict(range="0.0.0.0/0"),dict(profile=""),
                        dict(host="192.168.22.85"),dict(extra=True)):
            with self.subTest(options=options),self.assertRaises(ValueError):
                center.validate(dict(self.settings,https_network=dict(POLICY,**options)))
        with self.assertRaises(ValueError):
            center.validate(dict(self.settings,clients=["192.168.22.4"]))
        with self.assertRaises(ValueError):
            MobileAccess(HOST,[],PASSWORD)
        self.access.check_network(SELECTION)
        for change in (dict(profile="b"*64),dict(range="192.168.22.0/25"),dict(host="192.168.22.5")):
            with self.assertRaises(ValueError):
                self.access.check_network(dict(SELECTION,**change))
        self.access.network_guard.return_value=False
        with self.assertRaises(ValueError):
            self.access.check_network()

    def test_network_login_only_and_gateway_spoofing(self):
        with patch("os.environ",fixtures.ENV.copy()),patch("http.client.HTTPSConnection.request",
                side_effect=AssertionError("No transport")):
            api=fixtures.Fake()
            app=create_companion(api=api,store=LibraryStore(self.root/"library"),mobile=self.access,
                                 plans=Plans(self.root/"plans"),center=True)
            base="http://"+self.access.authority
            client=app.test_client()
            client.environ_base.update(HTTP_ORIGIN=self.access.origin,HTTP_X_COMPANION_GATEWAY=self.access.gateway)
            def login(peer):
                return client.get("/",base_url=base,headers={PEER:peer})
            for peer in ("192.168.22.1","192.168.22.77","192.168.22.254"):
                self.assertEqual(login(peer).status_code,200)
            for peer in ("192.168.22.0","192.168.22.255","192.168.23.4","127.0.0.1","::1",
                         "8.8.8.8","","192.168.22.4, 10.1.2.3"):
                self.assertEqual(login(peer).status_code,403)
            client.environ_base["HTTP_X_COMPANION_PEER"]="192.168.22.44"
            for name in UNTRUSTED[:-2]:
                self.assertEqual(client.get("/",base_url=base,headers={name:HOST}).status_code,403)
            self.assertEqual(client.get("/offline/api/library",base_url=base).status_code,401)
            self.assertEqual(client.post("/edge/api/info",base_url=base,json={}).status_code,401)
            page=client.get("/",base_url=base)
            nonce=re.search('name="nonce" value="([^"]+)"',page.text)[1]
            self.assertEqual(client.post("/mobile/login",base_url=base,
                data=dict(nonce=nonce,password=PASSWORD)).status_code,303)
            self.assertEqual(client.get("/offline/api/library",base_url=base).status_code,200)
            self.assertEqual(client.post("/edge/api/info",base_url=base,json={}).status_code,403)
            self.assertEqual(login("192.168.23.44").status_code,403)
            self.assertEqual(client.get("/",base_url=base,headers={MARKER:"fake"}).status_code,403)
            self.access.network_guard.return_value=False
            self.assertEqual(client.get("/",base_url=base).status_code,403)
            self.assertFalse(api.log)

    def test_guided_approval_and_strict_device_fallback(self):
        folder=self.root/"prefs"
        old=dict(center.DEFAULT,pins=[fixtures.ENV["TRIMLIGHT_EDGE_PINS"]])
        center.save(folder,old)
        with patch.object(lan,"choose",return_value=SELECTION),patch.object(lan,"matches",return_value=True), \
                patch.object(lan,"firewall") as firewall,patch("builtins.print"):
            def setup(*args):
                with patch("builtins.input",side_effect=["","y",*args]):
                    center.setup(folder,center.load(folder))
            setup("SUBNET",str(self.binary),"")
            firewall.assert_not_called()
            self.assertEqual(center.load(folder),old)
            setup("SUBNET",str(self.binary),"SAVE")
            self.assertEqual(firewall.call_args.kwargs["approved_subnet"],CIDR)
            saved=center.load(folder)
            self.assertEqual(saved["pins"],old["pins"])
            self.assertEqual(saved["https_network"],POLICY)
            self.assertIn("not remote_ip "+CIDR,center.access_for(saved,PASSWORD).config())
            setup("","192.168.22.31",str(self.binary),"SAVE")
            config=center.access_for(center.load(folder),PASSWORD).config()
            self.assertIn("not remote_ip 192.168.22.31",config)
            self.assertNotIn(CIDR,config)
            self.assertIsNone(firewall.call_args.kwargs["approved_subnet"])

    def test_restricted_caddy_and_windows_rule(self):
        config=self.access.config()
        for item in ("bind "+HOST,"tls internal","not remote_ip "+CIDR,
                     "header_up "+PEER+" {remote_host}","respond @blocked 403","lb_retries 0"):
            self.assertIn(item,config)
        for name in UNTRUSTED:
            self.assertIn("header "+name+" *",config)
        for options in ({},dict(approved_subnet="192.168.22.0/23"),dict(clients=["192.168.21.1"])):
            with self.assertRaises(SystemExit):
                lan.firewall_script(SELECTION,https=True,caddy=self.binary,**options)
        for peers in (CIDR,["192.168.22.55"]):
            options=dict(approved_subnet=CIDR) if peers==CIDR else dict(clients=peers)
            script=lan.firewall_script(SELECTION,https=True,caddy=self.binary,**options)
            args=json.loads(base64.b64decode(re.search(r"FromBase64String\('([^']+)'",script)[1]))
            self.assertEqual((args["adapter"],args["ip"],args["lan"],args["program"]),
                             ("Ethernet 4",HOST,peers,str(self.binary)))
            for term in ("-Profile Private","-InterfaceAlias $v.adapter","-Program $v.program",
                         "-LocalAddress $v.ip","-RemoteAddress $v.lan","-Protocol TCP -LocalPort 8443",
                         "-EdgeTraversalPolicy Block","NetworkCategory -ne 'Private'"):
                self.assertIn(term,script)
            self.assertNotIn(lan.RULE,script)
            if sys.platform=="win32":
                code=base64.b64encode(script.encode()).decode()
                lan.powershell(f"[void][scriptblock]::Create([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{code}')))")
