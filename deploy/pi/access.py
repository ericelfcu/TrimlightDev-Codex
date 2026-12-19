"""Root CLI and periodic status publisher. No web input, app database or Edge access."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

# The versioned release is root-owned. Only import this stdlib-only module.
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from v2.remote import valid

CONF=Path("/etc/trimlight-v2")
PREF=CONF/"remote"
PROXY=CONF/"gateway.json"
RUN=Path("/run/trimlight-access")
SOCKET=Path("/run/trimlight-remote/http.sock")
CLI="/usr/bin/tailscale"
UNIT="trimlight-remote.service"


def execute(*args):
    return subprocess.run(args,check=True,timeout=20,stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin"}).stdout


def serve_config(host):
    return {"TCP":{"443":{"HTTPS":True}},
            "Web":{host+":443":{"Handlers":{"/":{"Proxy":"unix:"+str(SOCKET)}}}}}


def gateway(host,key):
    # Serve overwrites forwarded host/proto/address and uses localhost on Unix.
    deny={"handler":"static_response","status_code":403}
    bad=["Tailscale-Funnel-Request","X-V2-Proxy","X-V2-Peer","X-Real-IP","Forwarded","X-Forwarded-Port"]
    routes=[{"match":[{"header":{name:["*"]}} for name in bad],"handle":[deny],"terminal":True}]
    routes.append({"match":[{"host":["localhost"],"header":{"X-Forwarded-Proto":["https"],
                   "X-Forwarded-Host":[host],"X-Forwarded-For":["*"]}}],
                   "handle":[{"handler":"reverse_proxy","upstreams":[{"dial":"127.0.0.1:8765"}],
                              "transport":{"protocol":"http","keep_alive":{"enabled":False}},
                              "headers":{"request":{"set":{"Host":[host],"X-V2-Proxy":[key],
                                  "X-V2-Peer":["{http.request.header.X-Forwarded-For}"]},
                                  "delete":["X-Forwarded-For","X-Forwarded-Host","X-Forwarded-Proto",
                                            "Authorization","Tailscale-*"]}}}],"terminal":True})
    routes.append({"handle":[deny]})
    return {"admin":{"disabled":True,"config":{"persist":False}},
            "apps":{"http":{"servers":{"private":{"listen":["unix/"+str(SOCKET)],
                     "automatic_https":{"disable":True},"routes":routes}}}}}


def publish(path,value,shared=False):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value))
    if shared:
        tmp.chmod(0o640)
    os.replace(tmp,path)


def identity():
    st=json.loads(execute(CLI,"status","--json","--peers=false"))
    host=st["Self"]["DNSName"]
    if not isinstance(host,str):
        return ""
    host=host.removesuffix(".")
    if (valid(host) and st["BackendState"]=="Running" and st["Self"]["Online"] is True
            and st["CurrentTailnet"]["MagicDNSEnabled"] is True and host in st["CertDomains"]):
        return host
    return ""


def current():
    return json.loads(execute(CLI,"serve","status","--json"))


def refresh():
    state=dict(configured=PREF.exists(),host="",key="",connected=False,serve=False,gateway=False)
    try:
        if state["configured"]:
            state.update(json.loads(PREF.read_text()))
        name=identity()
        state["connected"]=bool(name)
        if name and name==state["host"]:
            state["serve"]=current()==serve_config(name)
            execute("/usr/bin/systemctl","is-active","--quiet",UNIT)
            state["gateway"]=SOCKET.is_socket()
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        pass
    state["time"]=time.monotonic()
    publish(RUN/"status",state,True)
    return all(state[k] for k in ("configured","connected","serve","gateway"))


def manage(args):
    if args==["refresh"]:
        refresh()
        return
    if args==["off"]:
        # Stop authorizing immediately, even if tailscaled is unreachable.
        (RUN/"status").unlink(missing_ok=True)
        prior=json.loads(PREF.read_text()) if PREF.exists() else {}
        PREF.unlink(missing_ok=True)
        PROXY.unlink(missing_ok=True)
        execute("/usr/bin/systemctl","disable","--now",UNIT)
        print("Remote gateway disabled. Local HTTPS unchanged.")
        try:
            if prior and current()==serve_config(prior["host"]):
                execute(CLI,"serve","--https=443","off")
        except (OSError,ValueError,subprocess.SubprocessError):
            print("Serve may still point to the closed socket. Check sudo tailscale serve status.")
        refresh()
        return
    if len(args)!=2 or args[0]!="on" or not valid(args[1]):
        raise ValueError()
    host=args[1]
    if host!=identity():
        raise ValueError()
    before=current()
    if before not in (None,{},serve_config(host)):
        raise ValueError()
    if PREF.exists() and json.loads(PREF.read_text())["host"]!=host:
        raise ValueError()
    (RUN/"status").unlink(missing_ok=True)
    PREF.unlink(missing_ok=True)
    key=secrets.token_hex(32)
    try:
        publish(PROXY,gateway(host,key))
        execute("/usr/bin/systemctl","enable",UNIT)
        execute("/usr/bin/systemctl","restart",UNIT)
        for _ in range(50):
            if SOCKET.is_socket():
                break
            time.sleep(.1)
        else:
            raise ValueError()
        if not before:
            execute(CLI,"serve","--bg","--https=443","unix:"+str(SOCKET))
        if current()!=serve_config(host):
            raise ValueError()
        publish(PREF,dict(host=host,key=key))
        if not refresh():
            raise ValueError()
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        (RUN/"status").unlink(missing_ok=True)
        PREF.unlink(missing_ok=True)
        PROXY.unlink(missing_ok=True)
        execute("/usr/bin/systemctl","disable","--now",UNIT)
        raise
    print("Private Serve configured. Verify from an authorized device at https://"+host)


if __name__=="__main__":
    os.umask(0o077)
    try:
        manage(sys.argv[1:])
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        sys.exit("Check tailscale status, MagicDNS, HTTPS certificates, exact hostname and exclusive Serve configuration. Run sudo trimlight remote off before retrying.")
