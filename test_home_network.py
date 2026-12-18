"""Synthetic profiles only. Never advertise, elevate or change the host firewall."""
import base64
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import family_host
import home_network as lan
import segno

ROW = dict(host="192.168.67.42",prefix=24,adapter="Wi-Fi",label="Our kitchen",id="fixture")
CONFIG = dict(host=ROW["host"],range="192.168.67.0/24",alias="lights-ab12.local",
              salt="a"*32,digest="b"*64,profile="1"*64,enabled=True)
SELECTED = dict(CONFIG, adapter=ROW["adapter"], label=ROW["label"])
URL = "http://192.168.67.42:5088/"


class PhoneSetupTests(unittest.TestCase):
    def test_powershell_does_not_inherit_redirected_modules(self):
        import ctypes
        import os
        def directory(buf, size):
            buf.value=r"C:\Windows\System32"
            return len(buf.value)
        with patch.object(ctypes,"windll",create=True) as win, patch.object(subprocess,"run") as run, \
                patch.dict(os.environ,{"PSModulePath":"D:/redirected/PowerShell/7/Modules",
                                       "TRIMLIGHT_LIVE":"mock","SystemRoot":"C:/Windows"}):
            win.kernel32.GetSystemDirectoryW.side_effect=directory
            lan.powershell(lan.PRIVATE)
            env=run.call_args.kwargs["env"]
            self.assertNotIn("psmodulepath",{k.lower() for k in env})
            self.assertNotIn("TRIMLIGHT_LIVE",env)
            self.assertIn("PSModulePath",os.environ)
            self.assertIn("WindowsPowerShell",run.call_args.args[0][0])

    def test_previous_windows_approval_requires_exact_old_identity(self):
        with patch.object(lan,'WINDOWS',True), patch.object(lan,'powershell') as ps:
            ps.return_value=json.dumps([dict(ROW,id='guid/old-profile')])
            previous=lan.profiles()[0]
            ps.return_value=json.dumps([dict(ROW,id='guid',legacy='guid/old-profile')])
            current=lan.profiles()[0]
            self.assertTrue(lan.matches(previous))
            self.assertNotEqual(previous['profile'],current['profile'])
            ps.return_value=json.dumps([dict(ROW,id='guid')])
            self.assertFalse(lan.matches(previous))
            self.assertTrue(lan.matches(current))

    def test_private_ethernet_and_wifi_without_instance_id(self):
        # Both Windows shells must run the actual query against synthetic cmdlets.
        fixture = r"""
function Get-NetConnectionProfile {
    foreach ($n in 16..24) {
        $category = if ($n -eq 19) { 'Public' } else { 'Private' }
        [pscustomobject]@{InterfaceIndex=$n; Name='MATTHEW71'; NetworkCategory=$category}
    }
}
function Get-NetAdapter {
    param($InterfaceIndex)
    $i = $InterfaceIndex
    if ($i -eq 16) { throw 'Removed adapter' }
    $alias = if ($i -eq 18) { 'Wi-Fi' } else { 'Ethernet 4' }
    $status = if ($i -eq 20) { 'Down' } else { 'Up' }
    [pscustomobject]@{Name=$alias; ifIndex=$i; InterfaceIndex=$i; Status=$status;
        InterfaceGuid="00000000-0000-4000-8000-0000000000$i";
        HardwareInterface=($i -ne 21); Virtual=($i -eq 22)}
}
function Get-NetIPAddress {
    param($AddressFamily,$InterfaceIndex)
    if ($AddressFamily -ne 'IPv4') { throw 'IPv4 required' }
    $ip = if ($InterfaceIndex -eq 18) { '192.168.22.87' } else { '192.168.22.86' }
    $state = if ($InterfaceIndex -eq 23) { 'Tentative' } else { 'Preferred' }
    [pscustomobject]@{IPAddress=$ip; PrefixLength=24; AddressState=$state;
        InterfaceIndex=$InterfaceIndex; SkipAsSource=($InterfaceIndex -eq 24)}
}
"""
        self.assertNotIn('!$profile.InstanceID',lan.PRIVATE)
        shells = ['powershell.exe','pwsh.exe'] if sys.platform == 'win32' else (
            ['pwsh'] if shutil.which('pwsh') else [])
        for shell in shells:
            with self.subTest(shell=shell):
                command = base64.b64encode((fixture+lan.PRIVATE).encode('utf-16le')).decode()
                output = subprocess.run([shell,'-NoProfile','-NonInteractive','-EncodedCommand',command],
                                        capture_output=True, encoding='utf-8-sig', timeout=30, check=True)
                rows = json.loads(output.stdout)
                self.assertEqual([(r['adapter'],r['host'],r['prefix'],r['label']) for r in rows],
                                 [('Ethernet 4','192.168.22.86',24,'MATTHEW71'),
                                  ('Wi-Fi','192.168.22.87',24,'MATTHEW71')])
                self.assertNotEqual(rows[0]['id'],rows[1]['id'])

    def test_wired_selection_pairing_and_startup(self):
        wired = dict(host='192.168.22.86',prefix=24,label='MATTHEW71',adapter='Ethernet 4',
                     id='00000000-0000-4000-8000-000000000017')
        with patch.object(lan,'WINDOWS',True), patch.object(lan,'powershell') as ps, \
                patch('builtins.input',side_effect=['1','y']), patch('builtins.print'), \
                patch.object(lan,'running_program',return_value='C:/Python/python.exe'):
            ps.return_value=json.dumps([dict(wired,label='Home-Guest'),dict(wired,prefix=23),
                                        dict(wired,host='192.168.22.255'),wired])
            self.assertEqual(len(lan.profiles()),1)
            picked=lan.choose()
            self.assertEqual(picked['range'],'192.168.22.0/24')
            lan.firewall(picked)
            wrapper=ps.call_args.args[0]
            script=base64.b64decode(re.search(r"-EncodedCommand ([^']+)",wrapper)[1]).decode('utf-16le')
            args=json.loads(base64.b64decode(re.search(r"FromBase64String\('([^']+)'",script)[1]))
            self.assertEqual((args['adapter'],args['ip'],args['lan']),
                             ('Ethernet 4','192.168.22.86','192.168.22.0/24'))
            self.assertEqual(lan.qr(picked).matrix,segno.make_qr('http://192.168.22.86:5088/',error='m').matrix)
            self.assertTrue(lan.NetworkGuard(picked)())
            ps.return_value=json.dumps([dict(wired,prefix=25)])
            server = Mock()
            with patch.dict(sys.modules,{'waitress':server}),self.assertRaises(SystemExit):
                family_host.serve(None,picked)
            server.create_server.assert_not_called()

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
