"""Synthetic background host checks. Never register a task or start a listener."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import home_service as svc
import trimlight_library as lib
import trimlight_week as week


class Background(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.folder=self.root/"settings"
        self.folder.mkdir(mode=0o700)

    def test_approval_rejects_changed_config_or_binary(self):
        binary=self.root/"caddy"
        binary.write_bytes(b"fixture")
        store=lib.LibraryStore(self.root/".simulator-data")
        record=store.read()
        store.commit(record,lib.snapshot(record["document"],record,"import"))
        settings=dict(caddy=str(binary),host="192.168.1.9",clients=["192.168.1.4"],
                      pins=["a"*64+":"+lib.revision(lib.zones(record["document"]["zones"]))])
        config=dict(host=settings["host"])
        with patch.object(svc.host,"configuration",return_value=config),patch.object(
                svc.host.lan,"matches",return_value=True),patch("builtins.input",return_value="BACKGROUND"), \
                patch("builtins.print"),patch.object(os,"environ",{}):
            svc.prepare(self.folder,settings,self.root,True)
            self.assertEqual(svc.verify(self.folder,settings),(True,None))
            self.assertEqual(os.environ["TRIMLIGHT_HOME_DATA"],str(self.root))
            os.environ["TRIMLIGHT_HOME_DATA"]=str(self.folder)
            with self.assertRaises(SystemExit):
                svc.verify(self.folder,settings)
            os.environ.clear()
            with self.assertRaises(SystemExit):
                svc.verify(self.folder,dict(settings,clients=["192.168.1.3"]))
            config.update(profile="b"*64,range="192.168.1.0/24")
            scoped=dict(settings,clients=[],https_network=dict(config,mode="subnet"))
            svc.prepare(self.folder,scoped,self.root,True)
            self.assertEqual(svc.verify(self.folder,scoped),(True,None))
            with self.assertRaises(SystemExit):
                svc.verify(self.folder,settings)
            with self.assertRaises(ValueError):
                svc.prepare(self.folder,dict(scoped,https_network=dict(scoped["https_network"],
                            profile="c"*64)),self.root,True)
            svc.prepare(self.folder,settings,self.root,True)
            binary.write_bytes(b"changed")
            with self.assertRaises(SystemExit):
                svc.verify(self.folder,settings)

    def test_monitor_stops_and_rejects_stale_health(self):
        worker=Mock()
        with patch("http.client.HTTPConnection") as client,patch.object(svc.time,"sleep") as wait:
            response=client.return_value.getresponse.return_value
            response.status=401
            def stop(seconds):
                data=svc.healthy(self.folder)
                self.assertTrue(data)
                with patch.object(svc.time,"time",return_value=data["time"]+16):
                    self.assertIsNone(svc.healthy(self.folder))
                svc.center.save_private(self.folder,svc.STOP,dict(instance=data["instance"]))
            wait.side_effect=stop
            svc.monitor(self.folder,[worker],None)
            client.assert_called_once_with("127.0.0.1",5003,timeout=5)
            self.assertIsNone(svc.healthy(self.folder))
            worker.is_alive.return_value=False
            with self.assertRaises(RuntimeError):
                svc.monitor(self.folder,[worker],None)
            worker.is_alive.return_value=True
            with self.assertRaises(RuntimeError):
                svc.monitor(self.folder,[worker],Mock())
            response.status=200
            with self.assertRaises(RuntimeError):
                svc.monitor(self.folder,[worker],None)

    def test_host_installers(self):
        unit=(svc.CODE/"trimlight-home.service").read_text()
        for marker in ("ExecStartPost=","home_service.py ready","NoNewPrivileges=true",
                       "Restart=on-failure","home_service.py stop","LoadCredential=administrator"):
            self.assertIn(marker,unit)
        script=svc.CODE/"HomeService.ps1"
        for marker in ("-AtStartup","-RunLevel Limited","-RestartCount","-MultipleInstances IgnoreNew",
                       "Unregister-ScheduledTask","$script ready"):
            self.assertIn(marker,script.read_text())
        for shell in (["powershell.exe","pwsh.exe"] if sys.platform=="win32" else
                      ["pwsh"] if shutil.which("pwsh") else []):
            subprocess.run([shell,"-NoProfile","-NonInteractive","-Command",
                "[void][scriptblock]::Create((Get-Content -Raw -LiteralPath ./HomeService.ps1))"],
                cwd=svc.CODE,check=True,timeout=30)

    def test_calendar_dates_and_dst(self):
        from datetime import datetime,timezone
        rule=dict(enabled=True,first="2027-12-24",last="2027-12-24",days=list(range(7)),
                  start="17:00",end="01:30",identity="off")
        plan=week.validate(dict(zone="America/Chicago",owner="dashboard",rules=[rule]))
        now=datetime(2027,1,2,tzinfo=timezone.utc)
        self.assertEqual(week.next_change(plan,now)["time"],"2027-12-24T17:00-06:00")
        self.assertFalse(week.active(plan,now))
        self.assertTrue(week.active(plan,datetime(2027,12,25,7,tzinfo=timezone.utc)))
        rule.update(first="2026-03-08",last="2026-03-08",start="01:00",end="04:00")
        events=week.forecast(plan,"2026-03-08",set())
        self.assertEqual(events[1]["minutes"],120)
        rule.update(first="2026-11-01",last="2026-11-01")
        self.assertEqual(week.forecast(plan,"2026-11-01",set())[1]["minutes"],240)
        for change in (dict(priority=True),dict(first="2026-02-30"),dict(annual=True,last=""),
                       dict(identity="native:7:abc"),dict(brightness=55)):
            with self.assertRaises(lib.LibraryError):
                week.validate(dict(plan,rules=[dict(rule,**change)]))
