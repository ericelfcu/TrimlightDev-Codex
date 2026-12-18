"""Trusted-network selection, limited Windows firewall consent and phone pairing."""
import base64
from contextlib import contextmanager
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import threading
import webbrowser

from trimlight_home import network

WINDOWS = sys.platform == "win32"
RULE = "TrimlightHome-Family-5088-v1"
PRIVATE = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$rows = foreach ($connection in Get-NetConnectionProfile) {
    try {
        if ($connection.NetworkCategory -ne 'Private' -or !$connection.Name) { continue }
        # Index joins the live records. Only the GUID survives adapter renumbering.
        $i = [int]$connection.InterfaceIndex
        if ($i -le 0) { continue }
        $adapter = Get-NetAdapter -InterfaceIndex $i
        if ($adapter.HardwareInterface -ne $true -or $adapter.Virtual -ne $false -or
            $adapter.Status -ne 'Up' -or $adapter.InterfaceIndex -ne $i) { continue }
        $guid = [guid]$adapter.InterfaceGuid
        if (!$guid -or $guid -eq [guid]::Empty) { continue }
        foreach ($addr in Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $i) {
            if ($addr.InterfaceIndex -ne $i -or $addr.AddressState -ne 'Preferred' -or
                $addr.SkipAsSource -ne $false) { continue }
            $row = @{host=$addr.IPAddress; prefix=[int]$addr.PrefixLength;
                     adapter=$adapter.Name; id=$guid.ToString(); label=$connection.Name}
            # Only used to verify previously approved fingerprints, never for discovery.
            if ($connection.InstanceID) {
                $row.legacy = '{0}/{1}' -f $adapter.InterfaceGuid,$connection.InstanceID
            }
            [pscustomobject]$row
        }
    } catch {
        # Another adapter may disappear or have no IPv4 address.
        continue
    }
}
ConvertTo-Json -InputObject @($rows) -Compress
"""


def powershell(script):
    import ctypes
    directory = ctypes.create_unicode_buffer(32768)
    if not 0 < ctypes.windll.kernel32.GetSystemDirectoryW(directory,len(directory)) < len(directory):
        raise OSError("Windows system tools unavailable")
    exe = Path(directory.value)/"WindowsPowerShell/v1.0/powershell.exe"
    return subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-Command", script],
                          # Windows PowerShell rebuilds its own module search path.
                          env={k:v for k,v in os.environ.items() if k.casefold() != "psmodulepath"
                               and not k.upper().startswith("TRIMLIGHT_")},
                          capture_output=True, check=True, timeout=120,
                          encoding="utf-8-sig", creationflags=0x08000000).stdout


def pi_profiles():
    # Raspberry Pi OS with NetworkManager. No scan or connection to other networks.
    def read(*args):
        return subprocess.check_output(args, text=True, timeout=6, stderr=subprocess.DEVNULL)

    lines = read("nmcli","-t","-e","no","-f","UUID,TYPE,DEVICE,NAME",
                 "connection","show","--active")
    for line in lines.splitlines():
        uid, kind, adapter, name = line.split(":",3)
        if kind not in ("802-3-ethernet","802-11-wireless","ethernet","wifi") or not uid or not adapter:
            continue
        for link in json.loads(read("ip","-j","-4","address","show","dev",adapter)):
            if "UP" not in link["flags"]:
                continue
            for info in link["addr_info"]:
                if info["scope"] == "global":
                    yield dict(host=info["local"], prefix=info["prefixlen"], adapter=adapter,
                               label=name, id=uid)


def profiles(*, approved=None):
    """Discard unsuitable addresses. Do not broaden the actual subnet or trust by IP alone."""
    try:
        rows = json.loads(powershell(PRIVATE)) if WINDOWS else list(pi_profiles())
        choices = []
        for row in rows:
            try:
                if not all(isinstance(row[k],str) and row[k].isprintable() and row[k].strip()
                           for k in ("label","adapter","id")):
                    continue
                if re.search(r"(?i)(?:^|[\W_])guests?(?:wifi)?(?:$|[\W_0-9])",row["label"]):
                    continue
                ip = ipaddress.IPv4Interface(f'{row["host"]}/{row["prefix"]}')
                lan = str(ip.network)
                network(row["host"],lan)
            except (KeyError, TypeError, ValueError):
                continue

            def fingerprint(identifier):
                identity = json.dumps([sys.platform,row["adapter"],row["label"],identifier,lan])
                return hashlib.sha256(identity.encode()).hexdigest()

            profile = fingerprint(row["id"])
            if WINDOWS and approved and row.get("legacy") and fingerprint(row["legacy"]) == approved:
                profile = approved
            choices.append(dict(host=str(ip.ip),range=lan,adapter=row["adapter"],
                                label=row["label"],profile=profile))
        return choices
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        return []


def choose():
    choices = profiles()
    if not choices:
        raise SystemExit("No supported home network found. Connect via Ethernet or Wi-Fi. On Windows check that "
                         "your home connection is Private. On Pi use NetworkManager. Run setup again.")
    print("Choose only your own home network. Never select a guest, work or public network.")
    for i, item in enumerate(choices,1):
        print(f'{i}. {item["label"]} ({item["adapter"]})')
    while True:
        answer = input("Number of the home network you trust (Enter cancels): ").strip()
        if not answer:
            raise SystemExit("Setup canceled. No new access approved.")
        if answer in {str(i+1) for i in range(len(choices))}:
            return choices[int(answer)-1]
        print("Choose one of the numbers shown.")


def matches(config):
    keys = ("profile","host","range")
    return any(all(row[k] == config.get(k) for k in keys) for row in profiles(approved=config.get("profile")))


class NetworkGuard:
    """Recheck before changes, and periodically for reads. Refuse a different network."""
    def __init__(self, config):
        self.config = config
        self.checked = None
        self.lock = threading.Lock()

    def __call__(self, force=False):
        with self.lock:
            return self._allowed(force)

    def _allowed(self, force):
        if force or self.checked is None or time.monotonic()-self.checked >= 10:
            self.checked = None
            if not matches(self.config):
                return False
            self.checked = time.monotonic()
        return True


def running_program():
    import ctypes
    path = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetModuleFileNameW(None,path,len(path))
    if not 0 < length < len(path):
        raise SystemExit("Could not identify the running program. Family access stayed closed.")
    return path.value


def firewall_script(selection=None, *, https=False, caddy=None, clients=(), approved_subnet=None):
    # Nothing from the network or a writable script file is executed as an administrator.
    # Only a fixed rule and literal, base64-encoded values reach the elevated process.
    rule = "TrimlightHome-HTTPS-8443-v1" if https else RULE
    port = 8443 if https else 5088
    title = "administrator HTTPS" if https else "family only"
    body = f"""
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\\Modules"
$name = '{rule}'
"""
    if selection is not None:
        subnet = network(selection["host"],selection["range"])
        allowed = selection["range"]
        if https:
            program = Path(caddy)
            if (str(caddy).replace(chr(92),"/").startswith("//") or not program.is_absolute()
                    or program.name.lower()!="caddy.exe" or not program.is_file()
                    or program.resolve()!=program or any(c in str(program) for c in "*?[]%")):
                raise SystemExit("Choose an existing local caddy.exe without wildcards.")
            if approved_subnet is not None:
                if approved_subnet != str(subnet) or clients:
                    raise SystemExit("Subnet approval does not match the selected adapter.")
            elif not clients:
                raise SystemExit("Choose approved devices or explicitly approve the subnet.")
            else:
                allowed = [str(ipaddress.IPv4Address(ip)) for ip in clients]
                if any(ipaddress.IPv4Address(ip) not in subnet.hosts() or ip==selection["host"]
                       for ip in allowed):
                    raise SystemExit("Only selected home devices may be approved.")
        values = dict(ip=selection["host"],lan=allowed,adapter=selection["adapter"],
                      label=selection["label"],prefix=subnet.prefixlen,
                      program=str(program) if https else running_program())
        encoded = base64.b64encode(json.dumps(values).encode()).decode()
        body += f"""
$v = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded}')) | ConvertFrom-Json
if ([Management.Automation.WildcardPattern]::ContainsWildcardCharacters($v.adapter)) {{ throw 'Unsafe interface' }}
$a = Get-NetAdapter -Name $v.adapter
if ($a.HardwareInterface -ne $true -or $a.Virtual -ne $false -or $a.Status -ne 'Up') {{ throw 'Adapter changed' }}
$p = Get-NetConnectionProfile -InterfaceIndex $a.InterfaceIndex
if ($p.NetworkCategory -ne 'Private' -or $p.Name -cne $v.label) {{ throw 'Not a private network' }}
$addr = Get-NetIPAddress -InterfaceIndex $a.InterfaceIndex -AddressFamily IPv4 -IPAddress $v.ip
if ($addr.AddressState -ne 'Preferred' -or $addr.SkipAsSource -ne $false -or $addr.PrefixLength -ne $v.prefix) {{ throw 'Address changed' }}
"""
    body += """
$old = Get-NetFirewallRule -PolicyStore PersistentStore -Name $name -ErrorAction SilentlyContinue
if ($old) { $old | Remove-NetFirewallRule }
"""
    if selection is not None:
        body += f"""
New-NetFirewallRule -Name $name -DisplayName 'Trimlight Home ({title})' -PolicyStore PersistentStore -Enabled True -Action Allow -Direction Inbound -Profile Private -InterfaceAlias $v.adapter -Program $v.program -Protocol TCP -LocalPort {port} -LocalAddress $v.ip -RemoteAddress $v.lan -EdgeTraversalPolicy Block | Out-Null
"""
    return body


def firewall(selection=None, *, https=False, caddy=None, clients=(), approved_subnet=None):
    if not WINDOWS:
        return
    if selection is not None:
        if not matches(selection):
            raise SystemExit("Your network changed. Please run setup again.")
    if https:
        print("Windows will ask to", "allow" if selection else "remove",
              "the separate Caddy administrator HTTPS permission on TCP 8443.")
    elif selection is not None:
        print("Windows will ask to let Trimlight Home receive phone connections on this private "
              "network only. This does not open your router or allow administrator access.")
    else:
        print("Windows will ask to remove the Trimlight Home phone permission.")
    if input("Allow this Windows change? [y/N] ").strip().lower() != "y":
        raise SystemExit("Windows permission unchanged. Setup stopped.")
    encoded = base64.b64encode(firewall_script(selection,https=https,caddy=caddy,clients=clients,
                                               approved_subnet=approved_subnet).encode("utf-16le")).decode()
    try:
        powershell(f"""
$ErrorActionPreference = 'Stop'
$proc = Start-Process -FilePath "$PSHOME\\powershell.exe" -Verb RunAs -Wait -PassThru -ArgumentList '-NoProfile -NonInteractive -EncodedCommand {encoded}'
exit $proc.ExitCode
""")
    except (subprocess.SubprocessError, OSError):
        raise SystemExit("Windows did not confirm the change. Keep Home closed and retry setup.") from None


def address(config):
    return "http://" + str(ipaddress.IPv4Address(config["host"])) + ":5088/"


def qr(config):
    import segno
    return segno.make_qr(address(config),error="m")


def show_pairing(config):
    code = qr(config)
    url = address(config)
    print("On your phone, join the same home network over Wi-Fi. Scan with your phone camera or open",url,flush=True)
    if WINDOWS:
        html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Pair a phone · Trimlight Home</title>
<style>body{{background:#0c2722;color:white;text-align:center;font:20px system-ui;padding:3vh}}
img{{width:min(60vw,360px);image-rendering:pixelated}}a{{color:#a3f5cc}}</style>
<h1>Connect your phone</h1><p>Join your home Wi-Fi, then point your camera here.</p>
<img alt="Family address QR code" src="{code.png_data_uri(scale=12,border=4,light='white')}">
<p><a href="{url}">{url}</a></p><p>Save the page to your home screen. Keep Trimlight Home running on this computer.</p>
<p>Private Wi-Fi only · This link is unencrypted. Never enter an administrator password.</p></html>"""
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",suffix=".html",delete=False) as file:
            file.write(html)
        path = Path(file.name)
        if not webbrowser.open(path.as_uri()):
            print("Open your pairing card:",path)
        return path
    code.terminal(compact=True,border=4)


@contextmanager
def advertise(config):
    """Announce only the family service, on the single selected interface."""
    from zeroconf import IPVersion, ServiceInfo, Zeroconf
    publisher = None
    try:
        try:
            publisher = Zeroconf(interfaces=[config["host"]],ip_version=IPVersion.V4Only)
            info = ServiceInfo("_http._tcp.local.","Trimlight Home._http._tcp.local.",
                               addresses=[socket.inet_aton(config["host"])],port=5088,
                               server=config["alias"]+".",properties={"path":"/"})
            publisher.register_service(info)
            print("On phones supporting local discovery try http://"+config["alias"]+":5088/",flush=True)
        except Exception:
            print("Local discovery unavailable. Use the QR code or numbered address.",flush=True)
        yield
    finally:
        if publisher:
            publisher.close()
