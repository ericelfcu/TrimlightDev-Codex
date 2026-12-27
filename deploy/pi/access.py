"""Root CLI and periodic status publisher. No web input, app database or Edge access."""
import json
import os
import re
from pathlib import Path
import secrets
import socket
import stat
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


ERRORS=(OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError)
SYSTEMCTL="/usr/bin/systemctl"
MESSAGES={
    1:"Tailscale identity unavailable or mismatched. Check tailscale status, device approval, MagicDNS and the exact Pi hostname.",
    2:"Pi name missing from certificate domains. Enable HTTPS certificates in Tailscale DNS and wait for sync.",
    3:"Cannot confirm exclusive Serve ownership. Check sudo tailscale serve status for other handlers or Funnel. Do not reset unrelated services.",
    4:"Gateway configuration failed. Check free space and permissions on /etc/trimlight-v2.",
    5:"Systemd credential loading failed (243/CREDENTIALS). Check the gateway file permissions and installed unit. Do not print the file.",
    6:"Caddy startup failed. Check trimlight-remote.service status, the installed version and HOME=/run/trimlight-remote.",
    7:"Private socket not ready. Check /run/trimlight-remote ownership, mode 0700 and Caddy status.",
    8:"Serve command failed. Check Tailscale version, HTTPS approval and sudo tailscale serve status.",
    9:"Serve verification failed. Check the private HTTPS 443 Unix socket target and absence of other handlers.",
    10:"Final health check or report publication failed. Check remote service status, Tailscale connectivity and /run space.",
    11:"Cleanup incomplete. Check sudo systemctl is-active trimlight-remote and sudo tailscale serve status. Run sudo trimlight remote off again when available.",
}


class Failure(ValueError):
    def __init__(self, code):
        self.code=code
        super().__init__(f"REMOTE-{code:02}: {MESSAGES[code]}")


def identity():
    st=json.loads(execute(CLI,"status","--json","--peers=false"))
    host=st["Self"]["DNSName"].removesuffix(".")
    if not (valid(host) and st["BackendState"]=="Running" and st["Self"]["Online"] is True
            and st["CurrentTailnet"]["MagicDNSEnabled"] is True):
        raise Failure(1)
    if not isinstance(st.get("CertDomains"),list) or host not in st["CertDomains"]:
        raise Failure(2)
    return host


def current():
    return json.loads(execute(CLI,"serve","status","--json"))


def matches(config,host):
    # JSON booleans must not compare equal to numeric flags.
    return json.dumps(config,sort_keys=True)==json.dumps(serve_config(host),sort_keys=True)


def ready():
    folder=SOCKET.parent.stat()
    sock=SOCKET.lstat()
    if (not stat.S_ISSOCK(sock.st_mode) or folder.st_uid!=sock.st_uid
            or stat.S_IMODE(folder.st_mode)!=0o700):
        return False
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as probe:
        probe.settimeout(.3)
        probe.connect(str(SOCKET))
    return True


def refresh():
    state=dict(configured=PREF.exists(),host="",key="",connected=False,serve=False,gateway=False)
    try:
        if state["configured"]:
            prefs=json.loads(PREF.read_text())
            state.update(host=prefs["host"],key=prefs["key"])
        name=identity()
        state["connected"]=True
        if name==state["host"]:
            state["serve"]=matches(current(),name)
            execute(SYSTEMCTL,"is-active","--quiet",UNIT)
            state["gateway"]=ready()
    except ERRORS:
        pass
    state["time"]=time.monotonic()
    publish(RUN/"status",state,True)
    return all(state[k] for k in ("configured","connected","serve","gateway"))


def startup_error():
    try:
        if execute(SYSTEMCTL,"show","--property=ExecMainStatus","--value",UNIT).strip()==b"243":
            return Failure(5)
        # LoadCredential also applies to ExecStartPre. Do not print unit metadata.
        pre=execute(SYSTEMCTL,"show","--property=ExecStartPre","--value",UNIT)
        if re.search(rb"\bstatus=243\b",pre):
            return Failure(5)
    except ERRORS:
        pass
    return Failure(6)


def start():
    try:
        execute(SYSTEMCTL,"reset-failed",UNIT)
    except subprocess.CalledProcessError:
        # reset-failed can report an unloaded unit on the first installation.
        pass
    try:
        execute(SYSTEMCTL,"enable",UNIT)
        execute(SYSTEMCTL,"restart",UNIT)
    except ERRORS:
        raise startup_error() from None
    for _ in range(50):
        try:
            if ready():
                execute(SYSTEMCTL,"is-active","--quiet",UNIT)
                return
        except OSError:
            pass
        time.sleep(.1)
    try:
        execute(SYSTEMCTL,"is-active","--quiet",UNIT)
    except ERRORS:
        raise startup_error() from None
    raise Failure(7)


def revoke():
    (RUN/"status").unlink(missing_ok=True)
    PREF.unlink(missing_ok=True)


def owner_file():
    # Non-authorizing receipt allows a later off to finish an interrupted rollback.
    return PREF.with_name("serve-owner")


def owner():
    for path in (PREF,owner_file()):
        if path.exists():
            host=json.loads(path.read_text())["host"]
            if not valid(host):
                raise Failure(3)
            return host
    return None


def cleanup(host):
    # Never unlink the LoadCredential source until a synchronous stop has
    # cancelled automatic restarts. Still try to close Serve if stop fails.
    incomplete=False
    try:
        revoke()
    except ERRORS:
        incomplete=True
    try:
        execute(SYSTEMCTL,"stop",UNIT)
        execute(SYSTEMCTL,"disable",UNIT)
        PROXY.unlink(missing_ok=True)
    except ERRORS:
        incomplete=True
    if host:
        try:
            cfg=current()
            if matches(cfg,host):
                execute(CLI,"serve","--https=443","off")
                cfg=current()
            if cfg not in (None,{}):
                incomplete=True
        except ERRORS:
            incomplete=True
    if not incomplete:
        try:
            owner_file().unlink(missing_ok=True)
        except ERRORS:
            incomplete=True
    if incomplete:
        raise Failure(11)


def manage(args):
    if args==["refresh"]:
        refresh()
        return
    if args==["off"]:
        try:
            host=owner()
            if host:
                publish(owner_file(),dict(host=host))
        except ERRORS:
            cleanup(None)
            raise Failure(11) from None
        cleanup(host)
        print("Remote gateway disabled. Local HTTPS unchanged.")
        return
    if len(args)!=2 or args[0]!="on" or not valid(args[1]):
        raise Failure(1)
    host=args[1]
    stage=1
    try:
        if host!=identity():
            raise Failure(1)
        stage=3
        before=current()
        registered=owner()
        if before not in (None,{}) and (registered!=host or not matches(before,host)):
            raise Failure(3)
        if registered and registered!=host:
            raise Failure(3)
    except Failure:
        raise
    except ERRORS:
        raise Failure(stage) from None

    stage=4
    try:
        revoke()
        key=secrets.token_hex(32)
        publish(owner_file(),dict(host=host))
        publish(PROXY,gateway(host,key))
        stage=6
        start()
        if not before:
            stage=8
            execute(CLI,"serve","--bg","--https=443","unix:"+str(SOCKET))
        stage=9
        if not matches(current(),host):
            raise Failure(9)
        stage=10
        publish(PREF,dict(host=host,key=key))
        if not refresh():
            raise Failure(10)
    except (*ERRORS,KeyboardInterrupt) as exc:
        reason=exc if isinstance(exc,Failure) else Failure(stage)
        try:
            cleanup(host if before or stage>=8 else None)
        except Failure:
            print(reason,file=sys.stderr)
            raise Failure(11) from None
        raise reason from None
    print("Private Serve configured. Verify from an authorized device at https://"+host)


if __name__=="__main__":
    os.umask(0o077)
    try:
        manage(sys.argv[1:])
    except Failure as problem:
        sys.exit(str(problem))
    except ERRORS:
        sys.exit(str(Failure(10)))
