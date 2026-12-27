"""Optional Pi-only local bridge. The socket has no generic API or controller access."""
from collections import deque
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import threading
import time

from flask import abort
import trimlight_library as lib
from trimlight_edge import EdgeError, static_frame, compile_live
from . import lighting, production, settings
from .archives import parse, require

SOCKET = Path("/run/trimlight-ipc/control.sock")
HOUSE = "house"


def catalog(s):
    record = s["record"]
    doc = record["document"]
    result = {HOUSE: ("Exterior House Lights", [])}
    for name, key in record["identities"].items():
        if not s.get("private", {}).get(key) and key not in s.get("simulationOnly", {}):
            try:
                compile_live(doc["presets"][name], lib.zones(doc["zones"]))
            except (ValueError, KeyError, TypeError, EdgeError):
                continue
            result["preset-"+key] = (name, [])
    areas = settings.areas(doc)
    for kind, rows in (("area", [(a["name"], [i]) for i,a in enumerate(areas)]),
                       ("group", [(g["name"],g["groups"]) for g in s.get("shortcuts",[])])):
        for name, indices in rows:
            identity = lib.revision(sorted(r for i in indices for r in areas[i]["ranges"]))[:24]
            result[kind+"-"+identity] = (name, indices)
    return result


def binding(s):
    return lib.revision([s["hostApproval"],s["pin"],s["approvedWiring"]])


def available(e, s):
    return bool(production.available(e,s) and s["pin"] and s.get("matter",{}).get("enabled")
                and s["matter"]["binding"] == binding(s)
                and (u := s["users"].get(s["matter"]["owner"])) and u["admin"] and not u.get("disabled")
                and s["matter"]["approval"] == lib.revision(u["token"]))


def outputs(s):
    current = catalog(s)
    for color in s["matter"]["colors"]:
        current["rgb-"+color] = ("Color #"+color, [])
    return {key: current[key] for key in s["matter"]["selected"] if key in current}


def readings(s, endpoints):
    actual = s.get("playback") or {}
    fx = actual.get("effect") or {}
    manual = actual.get("mode") == 1
    known = bool(s["review"] and not s["pending"] and actual.get("mode") in (0,1)
                 and not actual.get("unknown") and s.get("connection") not in ("Reconnecting","Action required"))
    doc = s["record"]["document"]
    areas = settings.areas(doc)
    frame = None
    if known and manual and fx.get("category")==1 and fx.get("mode")==0:
        frame = static_frame(fx,lib.zones(doc["zones"])[-1]["End"])
    result = {}
    for key, (_, indices) in endpoints.items():
        power = manual if key==HOUSE else False
        reachable = known or (not indices and key!=HOUSE and bool(s["review"]) and not s["pending"])
        if indices and manual:
            reachable = bool(known and frame is not None and not lighting.personal_owner(s))
            power = reachable and any(frame[i] for j in indices for a,b in areas[j]["ranges"] for i in range(a-1,b))
        result[key] = dict(on=bool(power), reachable=bool(reachable))
        if key==HOUSE:
            result[key]["level"] = fx.get("brightness") if known and manual else None
    return result


def execute(e,s,key,action,value):
    require(available(e,s) and not s["pending"] and not s.get("fallback") and
            not s.get("nativeIntent") and not s.get("scheduleFault"), "Unavailable")
    endpoints = outputs(s)
    require(key in endpoints and action in ("on","off","level"))
    user = s["matter"]["owner"]
    if key == HOUSE:
        if action == "level":
            require(type(value) is int and 1 <= value <= 255 and not lighting.personal_owner(s))
            return lighting.activate(e,s,dict(confirm=True,adjust=True,brightness=value),user,"control")
        target = int(action=="on")
        require(not target or not lighting.personal_owner(s))
        if (s.get("playback") or {}).get("mode")==target:
            _, data = lighting.manual_read(e,s)
            return data["switchState"] == target
        return lighting.switch(e,s,target)
    if key.startswith("preset-"):
        require(action=="on")
        return lighting.activate(e,s,dict(confirm=True,identity=key[7:]),user,"control")
    require(not lighting.personal_owner(s))
    if key.startswith("rgb-"):
        require(action=="on")
        row,data = lighting.manual_read(e,s)
        size = lib.zones(s["record"]["document"]["zones"])[-1]["End"]
        fx = lighting.encode_frame([int(key[4:],16)]*size,size)
        return e.dispatch(s,dict(mode=1,effect=fx),None,row,data)
    require(action in ("on","off"))
    actual = s.get("playback") or {}
    if actual.get("mode")==0 and action=="off":
        lighting.manual_read(e,s)
        return True
    require(actual.get("mode")==0 or (actual.get("effect") or {}).get("mode")==0)
    changes = dict((lighting.layer(s) or {}).get("areas",{}))
    for i in endpoints[key][1]:
        changes[str(i)] = [dict(color="#FFFFFF" if action=="on" else "#000000",count=1)]
    return lighting.combined(e,s,dict(op="areaApply",areas=changes,movement=0,confirm=True),user,"control")


class Gateway:
    def __init__(self,engine):
        self.engine = engine
        self.until = self.last = self.deadline = 0
        self.ticket = self.codes = None
        self.fabrics = 0
        self.activity = deque(maxlen=10)

    def note(self, text):
        self.activity.appendleft(datetime.now(timezone.utc).isoformat(timespec="seconds")+" "+text)

    def status(self,s):
        cfg = s.get("matter",{})
        online = time.monotonic()-self.last < 15 and bool(self.last)
        return dict(enabled=available(self.engine,s), online=online,
                    fabrics=self.fabrics if online else None, activity=list(self.activity),
                    choices={k:v[0] for k,v in catalog(s).items() if k!=HOUSE},
                    selected=cfg.get("selected",[]),colors=cfg.get("colors",[]))

    def admin(self,s,b,user):
        u = s["users"][user]
        if not u["admin"] or u.get("disabled"):
            abort(403)
        op = b["op"]
        cfg = s.get("matter",{})
        if op=="matter.codes":
            require(available(self.engine,s) and self.until>time.monotonic() and self.codes
                    and time.monotonic()-self.last<10,"Pairing unavailable. Wait for the bridge.")
            return dict(**self.codes,seconds=int(self.until-time.monotonic()))
        if op=="matter.open":
            require(available(self.engine,s) and b.get("confirm") is True and self.fabrics==0
                    and self.last and time.monotonic()-self.last<10,"Check bridge health and pairing.")
            self.codes=None
            self.until=time.monotonic()+180
            self.note("Pairing window requested")
            return dict(open=True)
        self.codes = self.ticket = None
        self.until = 0
        if op=="matter.reset":
            require(b.get("confirm") is True)
            s["matter"] = dict(enabled=False,epoch=secrets.token_hex(16))
            self.note("Pairing revoked. Waiting for bridge reset")
        elif op=="matter.disable":
            s["matter"] = dict(cfg,enabled=False)
            self.note("Disabled")
        else:
            require(op=="matter.enable" and production.available(self.engine,s) and s["pin"])
            require(not cfg.get("binding") or cfg["binding"]==binding(s),
                    "Reset pairing before approving a different installation.")
            selected, colors = b["selected"], b["colors"]
            require(type(colors) is list and all(type(c) is str and re.fullmatch("[0-9A-F]{6}",c) for c in colors))
            choices = catalog(s)
            require(type(selected) is list and len(selected)+len(colors)<=15 and
                    all(type(k) is str and k!=HOUSE and k in choices for k in selected))
            selected = [HOUSE]+selected+["rgb-"+c for c in colors]
            require(len(set(selected))==len(selected))
            numbers = dict(cfg.get("numbers",{}))
            for k in selected:
                numbers.setdefault(k,max(numbers.values(),default=1)+1)
            require(max(numbers.values())<65535)
            s["matter"]=dict(enabled=True,owner=user,epoch=cfg.get("epoch",secrets.token_hex(16)),
                             binding=binding(s),approval=lib.revision(u["token"]),numbers=numbers,selected=selected,colors=colors)
            self.note("Exposure saved")
        self.engine.save(s)

    def handle(self,s,b):
        now=time.monotonic()
        cfg=s.get("matter",{})
        if b["op"]=="poll":
            self.last=now
            count=b.get("fabrics",0)
            require(type(count) is int and 0<=count<=254)
            self.fabrics=count
            self.codes=None
            if count:
                self.until=0
            if not available(self.engine,s):
                return dict(enabled=False,epoch=cfg.get("epoch"))
            if self.until>now and b.get("code") and b.get("epoch")==cfg["epoch"]:
                require(re.fullmatch("[0-9]{11,21}",b["code"]) and re.fullmatch("[01]{441,10000}",b["qr"]))
                self.codes=dict(code=b["code"],qr=b["qr"])
            self.ticket=secrets.token_hex(16) if count and b.get("epoch")==cfg["epoch"] else None
            self.deadline=now+10
        elif b["op"]=="command":
            token=self.ticket
            self.ticket=None
            require(token and b["ticket"]==token and now<self.deadline
                    and type(b["revision"]) is int and b["revision"]==s["revision"]
                    and set(b)<= {"op","key","action","ticket","revision","value"})
            try:
                require(execute(self.engine,s,b["key"],b["action"],b.get("value")))
                self.note("Verified "+b["key"].split("-")[0]+" "+b["action"])
            except Exception:
                self.note("Command blocked or unconfirmed")
                raise
        else:
            raise ValueError()
        endpoints=outputs(s)
        return dict(enabled=True,epoch=cfg["epoch"],pair=max(0,int(self.until-now)),
                    endpoints={k:dict(number=cfg["numbers"][k],name=v[0]) for k,v in endpoints.items()},
                    state=readings(s,endpoints),ticket=self.ticket,revision=s["revision"])


def authenticate(client,uid):
    _,peer,_=struct.unpack("3i",client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    require(peer==uid)


def serve(engine):
    import pwd
    account=pwd.getpwnam("trimlight-matter")
    uid=account.pw_uid
    gateway=Gateway(engine)
    listener=socket.socket(socket.AF_UNIX)
    SOCKET.unlink(missing_ok=True)
    listener.bind(str(SOCKET))
    os.chown(SOCKET,-1,account.pw_gid)
    os.chmod(SOCKET,0o660)
    listener.listen(4)
    engine.matter=gateway

    def loop():
        while True:
            with listener.accept()[0] as client:
                try:
                    authenticate(client,uid)
                    client.settimeout(2)
                    with client.makefile("rb") as stream:
                        data=stream.readline(16385)
                    require(len(data)<=16384 and data.endswith(b"\n"))
                    with engine.session() as state:
                        reply=gateway.handle(state,parse(data))
                    client.sendall(lib.encode(reply)+b"\n")
                except Exception:
                    # Close without returning exception details, never retry a write.
                    continue
    threading.Thread(target=loop,daemon=True,name="matter-ipc").start()
