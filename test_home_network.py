"""Synthetic profiles only. Never advertise, elevate or change the host firewall."""
import base64
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import family_host
import home_network as lan
import segno

ROW = dict(host="192.168.67.42",prefix=24,adapter="Wi-Fi",label="Our kitchen",id="fixture")
CONFIG = dict(host=ROW["host"],range="192.168.67.0/24",alias="lights-ab12.local",
              salt="a"*32,digest="b"*64,profile="1"*64,enabled=True)
SELECTED = dict(CONFIG, adapter=ROW["adapter"], label=ROW["label"])
URL = "http://192.168.67.42:5088/"


class PhoneSetupTests(unittest.TestCase):
    def test_windows_network_choice_and_drift(self):
        with patch.object(lan,"WINDOWS",True),patch.object(lan,"powershell") as ps, \
                patch("builtins.input",side_effect=["9","1"]),patch("builtins.print"):
            ps.return_value=json.dumps([ROW,dict(ROW,host="8.8.8.8"),dict(ROW,prefix=16)])
            approved=lan.choose()
            self.assertEqual(approved["range"],CONFIG["range"])
            self.assertEqual(len(lan.profiles()),1)
            self.assertIn("NetworkCategory -ne 'Private'",ps.call_args.args[0])
            guard=lan.NetworkGuard(approved)
            self.assertTrue(guard())
            for row in (dict(ROW,id="other"),dict(ROW,adapter="Other"),dict(ROW,label="Guest"),
                        dict(ROW,host="192.168.67.43")):
                ps.return_value=json.dumps([row])
                self.assertFalse(guard(force=True))
            ps.side_effect=OSError
            self.assertFalse(guard())
            with self.assertRaises(SystemExit):
                lan.choose()

    def test_pi_network_manager(self):
        data=[dict(flags=["UP"],addr_info=[dict(scope="global",local=ROW["host"],prefixlen=24)])]
        with patch.object(lan,"WINDOWS",False),patch.object(subprocess,"check_output") as read:
            read.side_effect=["uuid:802-11-wireless:wlan0:Cottage\nother:vpn:tun0:Office",json.dumps(data)]
            found=lan.profiles()
            self.assertEqual(len(found),1)
            self.assertEqual((found[0]["adapter"],found[0]["label"]),("wlan0","Cottage"))
            self.assertEqual(read.call_count,2)
            lan.firewall(SELECTED)
            read.side_effect=FileNotFoundError
            self.assertEqual(lan.profiles(),[])

    def test_windows_consent_and_cleanup(self):
        with patch.object(lan,"WINDOWS",True),patch.object(lan,"matches",return_value=True), \
                patch.object(lan,"running_program",return_value=r"C:\Program Files\Python\python.exe"), \
                patch.object(lan,"powershell") as ps,patch("builtins.print"), \
                patch("builtins.input",side_effect=["n","y","y","y"]):
            with self.assertRaises(SystemExit):
                lan.firewall(SELECTED)
            ps.assert_not_called()
            lan.firewall(SELECTED)
            wrapper=ps.call_args.args[0]
            self.assertIn("-Verb RunAs",wrapper)
            script=base64.b64decode(re.search(r"-EncodedCommand ([^']+)",wrapper)[1]).decode("utf-16le")
            for field in ("-Direction Inbound","-Profile Private","-Protocol TCP","-LocalPort 5088",
                          "-InterfaceAlias $v.adapter","-Program $v.program","-RemoteAddress $v.lan",
                          "-LocalAddress $v.ip","-EdgeTraversalPolicy Block"):
                self.assertIn(field,script)
            args=json.loads(base64.b64decode(re.search(r"FromBase64String\('([^']+)'",script)[1]))
            self.assertEqual(args["ip"],CONFIG["host"])
            self.assertEqual(args["lan"],CONFIG["range"])
            self.assertNotIn("5003",script)
            self.assertNotIn("Set-NetFirewallProfile",script)
            lan.firewall()
            remove=base64.b64decode(re.search(r"-EncodedCommand ([^']+)",ps.call_args.args[0])[1]).decode("utf-16le")
            self.assertIn("Remove-NetFirewallRule",remove)
            self.assertNotIn("New-NetFirewallRule",remove)
            self.assertIn(lan.RULE,remove)
            ps.side_effect=subprocess.CalledProcessError(1,"mock")
            with self.assertRaises(SystemExit):
                lan.firewall(SELECTED)

    def test_windows_parser_and_literal_adapter(self):
        hostile="Home';exit 1;#"
        with patch.object(lan,"running_program",return_value="C:/Program Files/python.exe"):
            script=lan.firewall_script(dict(SELECTED,adapter=hostile))
        self.assertNotIn(hostile,script)
        if sys.platform=="win32":
            for source in [lan.PRIVATE,script,lan.firewall_script()]:
                # PowerShell parses a string only. No script invocation or network cmdlets.
                text=base64.b64encode(source.encode()).decode()
                lan.powershell(f"[void][scriptblock]::Create([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{text}')))")

    def test_local_qr_contains_only_address(self):
        self.assertEqual(lan.qr(CONFIG).matrix,segno.make_qr(URL,error="m").matrix)
        with patch.object(lan,"WINDOWS",True),patch.object(lan.webbrowser,"open",return_value=True) as browser, \
                patch("builtins.print"):
            path=lan.show_pairing(CONFIG)
            self.addCleanup(path.unlink,missing_ok=True)
            html=path.read_text(encoding="utf-8")
            self.assertIn(URL,html)
            self.assertIn("data:image/png;base64,",html)
            self.assertNotIn(CONFIG["digest"],html)
            self.assertNotIn("5003",html)
            browser.assert_called_once_with(path.as_uri())
        output=StringIO()
        with patch.object(lan,"WINDOWS",False),redirect_stdout(output):
            lan.show_pairing(CONFIG)
        self.assertIn(URL,output.getvalue())
        self.assertGreater(len(output.getvalue().splitlines()),12)

    def test_mdns_scoped_and_optional(self):
        with patch("zeroconf.Zeroconf") as zc,patch("builtins.print"):
            with lan.advertise(CONFIG):
                self.assertEqual(zc.call_args.kwargs["interfaces"],[CONFIG["host"]])
                info=zc.return_value.register_service.call_args.args[0]
                self.assertEqual(info.port,5088)
                self.assertEqual(info.server,"lights-ab12.local.")
                self.assertEqual(info.parsed_addresses(),[CONFIG["host"]])
                self.assertEqual(info.properties,{b"path":b"/"})
            zc.return_value.close.assert_called_once()
            zc.side_effect=OSError
            with lan.advertise(CONFIG):
                self.assertEqual(lan.address(CONFIG),URL)

    def test_pin_wizard_cancel_and_enable(self):
        with tempfile.TemporaryDirectory() as path,patch.object(lan,"choose",return_value=SELECTED), \
                patch.object(lan,"matches",return_value=True),patch("builtins.print"), \
                patch.object(lan,"firewall") as consent,patch.object(family_host,"getpass",side_effect=[
                    "bad","123456","234567","123456","123456",""]), \
                patch("builtins.input",side_effect=["y","y","y","y"]):
            folder=Path(path).resolve()
            family_host.pair(folder)
            saved=family_host.configuration(folder)
            self.assertEqual(saved["digest"],family_host.pin_digest("123456",saved["salt"]))
            self.assertEqual(saved["profile"],SELECTED["profile"])
            self.assertNotIn("label",saved)
            consent.side_effect=SystemExit
            with self.assertRaises(SystemExit):
                family_host.pair(folder)
            self.assertEqual(family_host.configuration(folder),saved)
