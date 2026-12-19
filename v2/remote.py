"""Read only the local admin's short-lived, root-published Serve status."""
import ipaddress
import json
from pathlib import Path
import re
import time

CLI = Path("/usr/bin/tailscale")
STATUS = Path("/run/trimlight-access/status")
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


def valid(host):
    return isinstance(host,str) and bool(re.fullmatch(rf"{LABEL}\.{LABEL}\.ts\.net",host))


def peer(address):
    try:
        ip=ipaddress.ip_address(address)
        return "%" not in address and (ip in ipaddress.ip_network("100.64.0.0/10") or
                                       ip in ipaddress.ip_network("fd7a:115c:a1e0::/48"))
    except (ValueError, TypeError):
        return False


def status():
    state=dict(installed=CLI.is_file(),configured=False,
               enabled=False,connected=False,gateway=False,serve=False,host="",fresh=False)
    try:
        data=json.loads(STATUS.read_bytes())
        if not 0<=time.monotonic()-data["time"]<95:
            return state,None
        for k in ("connected","gateway","serve","configured"):
            state[k]=data[k] is True
        state["fresh"]=True
        if state["configured"] and valid(data["host"]):
            state["host"]=data["host"]
            if (state["installed"] and state["connected"] and state["gateway"] and state["serve"]
                    and re.fullmatch("[0-9a-f]{64}",data["key"])):
                state["enabled"]=True
                return state,data["key"]
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return state,None
