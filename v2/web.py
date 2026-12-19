"""Same-origin UI for a single service instance. Role decisions stay on the server."""
from datetime import timedelta
from functools import lru_cache
from getpass import getpass
import json
import os
import re
import secrets
import time

from flask import Flask, request, abort, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

import trimlight_library as lib
import trimlight_week as week
from trimlight_companion import native_entry, native_effects, scheduled_target
from trimlight_edge import playback, EdgeError
from .engine import events, digest, safe
from .platform import SIM


def account(password, admin):
    if not isinstance(password, str) or not 14 <= len(password) <= 128 or type(admin) is not bool:
        raise ValueError()
    return dict(hash=generate_password_hash(password), admin=admin, favorites=[], token=secrets.token_hex(16))


def bootstrap(engine):
    with engine.session() as s:
        if s["users"]:
            raise ValueError("Already enrolled")
        password = getpass("Initial admin password (14+ characters): ")
        if password != getpass("Confirm password: "):
            raise ValueError("Passwords differ")
        s["users"]["admin"] = account(password,True)
        engine.save(s)


@lru_cache(maxsize=64)
def prediction(plan_json, minute):
    from datetime import datetime, timezone
    plan=json.loads(plan_json)
    start=datetime.fromtimestamp(minute*60,timezone.utc)
    for when, rule in events(plan,start,start+timedelta(days=370)):
        return dict(time=when.astimezone(week.timezone(plan["zone"])).isoformat(),identity=rule["identity"])


def view(e,s,user,mode):
    u=s["users"][user]
    result=dict(user=user,admin=u["admin"],favorites=u["favorites"],mode=mode,
                revision=s["revision"],authority=s["authority"],held=s["held"],pending=bool(s["pending"]),
                manual=bool(s["manual"]),playback=s.get("playback"),record=s["record"],plan=s["plan"],
                designs=s.get("designs",{}),owners=s["owners"],native=s.get("native",[]),ready=bool(s["review"]),conflict=s.get("conflict",False),
                next=prediction(json.dumps(s["plan"]),int(e.clock().timestamp()//60)))
    if u["admin"]:
        result.update(history=s["history"],accounts=list(s["users"]),pin=s["pin"],devices=s.get("devices",[]))
    return result


def configure(e,s,b,mode):
    if s["record"]:
        abort(409)
    layout=lib.zones(b["zones"])
    doc=dict(version=2,zones=layout,groups=lib.initial_groups(layout),motions={},presets={},ids={})
    week.timezone(b["zone"])
    s.update(record=lib.snapshot(doc),plan=dict(owner="dashboard",zone=b["zone"],rules=[]))
    if mode=="practice":
        s.update(pin=SIM,review=digest(e.controller.read()[1]))


def command(e,s,b,user,mode):
    u=s["users"][user]
    op=b["op"]
    admin=u["admin"]
    if op in ("activate","approve") and s.get("conflict"):
        abort(409)
    if not admin and op not in ("toggle","favorite","activate","create","edit","delete","preview"):
        abort(403)
    if op=="setup":
        configure(e,s,b,mode)
    elif op=="user":
        name=b["name"]
        if not re.fullmatch("[a-z][a-z0-9_-]{2,31}",name) or name in s["users"]:
            abort(409)
        s["users"][name]=account(b["password"],b["admin"])
    elif op=="disable":
        if b["name"]==user:
            abort(403)
        other=s["users"][b["name"]]
        other.update(disabled=True,token=secrets.token_hex(16))
    elif op=="discover":
        s["devices"]=e.controller.devices()
    elif op=="select":
        if s["pin"] or b["pin"] not in [d["key"] for d in s["devices"]] or s.get("source") not in (None,b["pin"]):
            abort(409)
        if b.get("confirm") is not True:
            abort(403)
        s["pin"]=b["pin"]
    elif op=="review":
        _, data=e.review(s)
        if s["authority"] and digest(data)!=s["review"]:
            s.update(authority=False,held="External change. Check lights and review ownership.")
        layout=lib.zones(s["record"]["document"]["zones"])
        entries=[]
        for number, raw in native_effects(data).items():
            try:
                entries.append(native_entry(number,raw,layout))
            except (ValueError,EdgeError,KeyError,TypeError):
                entries.append(dict(name=str(number),playable=False,local=None))
        if safe(data) and not s["pending"] and not s["authority"]:
            s["held"]="Reviewed. Scheduling paused."
        s.update(review=digest(data),playback=playback(data),native=entries,
                 nativeRaw=data.get("effects"),conflict=not safe(data))
        if not safe(data):
            s.update(authority=False,held="Native timers or incomplete state. Physical control blocked.")
    elif op=="approve":
        if mode=="observe" or b.get("confirm") is not True:
            abort(403)
        return e.approve(s)
    elif op=="reconcile":
        if b.get("confirm") is not True:
            abort(403)
        return e.reconcile(s)
    elif op=="pause":
        s["authority"]=False
    elif op in ("toggle","plan"):
        if s["pending"]:
            abort(409)
        instant=e.clock()
        active=week.active(s["plan"],instant)
        if s["authority"] and (op=="plan" or abs(instant.timestamp()-s["cursor"])>120 or list(events(s["plan"],
                instant.fromtimestamp(s["cursor"],instant.tzinfo),instant))):
            abort(409)
        if op=="toggle":
            index=lib.number(b["index"],0,31)
            s["plan"]["rules"][index]["enabled"]=b["enabled"]
        else:
            s["plan"]=b["plan"]
        week.validate(s["plan"])
        for rule in s["plan"]["rules"]:
            scheduled_target(s["record"],rule,dict(effects=s.get("nativeRaw") or []))
        if s["authority"] and active!=week.active(s["plan"],instant):
            abort(409, "Cannot alter an active window. Wait for its end.")
    elif op=="groups":
        if s["authority"] or s["pending"]:
            abort(409)
        r=s["record"]
        doc_groups=r["document"].get("groups") or lib.initial_groups(lib.zones(r["document"]["zones"]))
        r["document"]=lib.change(r["document"],"project",dict(groups=b["groups"],
                                   motions=r["document"].get("motions",{})))
        # Physical preset segments stay fixed even when logical groups change.
        if any(a["ranges"]!=b["ranges"] for a,b in zip(
                doc_groups,b["groups"])) or len(doc_groups)!=len(b["groups"]):
            abort(409)
    elif op=="favorite":
        identity=b["identity"]
        if identity not in s["record"]["identities"].values():
            abort(400)
        fav=u["favorites"]
        fav.remove(identity) if identity in fav else fav.append(identity)
    elif op=="activate":
        if b.get("confirm") is not True or mode=="observe" or s["pending"]:
            abort(403)
        row,data=e.review(s,True)
        if b.get("adjust") is True:
            target=playback(data)
            if target["mode"]!=1 or "brightness" not in b:
                abort(400)
            native=None
        elif "zone" in b:
            from trimlight_edge import paint
            layout=lib.zones(s["record"]["document"]["zones"])
            index=lib.number(b["zone"],0,len(layout)-1)
            target=dict(mode=1,effect=paint(playback(data),layout,[dict(zone=index+1,color=b["color"],brightness=b["level"])]))
            native=None
        else:
            target,native=scheduled_target(s["record"],dict(identity=b["identity"]),data)
        if "brightness" in b:
            if target["mode"]!=1:
                abort(400)
            target["effect"]["brightness"]=lib.number(b["brightness"])
            native=None
        return e.dispatch(s,target,native,row,data)
    else:
        from .designer import design
        return design(e,s,b,user)
    e.note(s, user+" · "+op)
    e.save(s)


def create(engine,mode):
    app=Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"]=256*1024
    origin=os.environ.get("V2_ORIGIN","http://127.0.0.1:8765")
    secure=origin.startswith("https://")
    proxy=os.environ.get("V2_PROXY_KEY","")
    if origin!="http://127.0.0.1:8765" and not (re.fullmatch(r"https://[a-z0-9.-]+(:[0-9]+)?",origin)
                                              and len(proxy)>=32):
        raise ValueError("Invalid origin or proxy key")
    cookie="__Host-v2" if secure else "v2"
    sessions={}
    failures=[]

    @app.before_request
    def guard():
        if (request.remote_addr!="127.0.0.1" or request.host!=origin.split("//")[1]
                or any(h.lower().startswith(("forwarded","x-forwarded")) for h in request.headers.keys())
                or secure and not secrets.compare_digest(request.headers.get("X-V2-Proxy",""),proxy)):
            abort(403)
        if request.method=="POST" and (request.headers.get("Origin")!=origin or request.mimetype!="application/json"):
            abort(403)

    @app.after_request
    def headers(response):
        response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
            "Referrer-Policy":"no-referrer","Content-Security-Policy":
            "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    @app.get("/")
    def home():
        return app.send_static_file("index.html")

    @app.post("/api")
    def api():
        try:
            body=json.loads(request.get_data(),object_pairs_hook=lib.unique_object)
            if type(body) is not dict or type(body.get("op")) is not str:
                abort(400)
            op=body["op"]
            with engine.session() as s:
                t=time.monotonic()
                for k in list(sessions):
                    if sessions[k][2]<=t:
                        del sessions[k]
                sid=request.cookies.get(cookie)
                if op=="login":
                    failures[:]=[v for v in failures if t-v<60]
                    if len(failures)>=10:
                        abort(429)
                    name=body["name"]
                    u=s["users"].get(name)
                    if not u or u.get("disabled") or not check_password_hash(u["hash"],body["password"]):
                        failures.append(t)
                        abort(401)
                    sessions.pop(sid,None)
                    sid=secrets.token_urlsafe(32)
                    sessions[sid]=(name,u["token"],t+3600,secrets.token_urlsafe(32))
                if sid not in sessions:
                    abort(401)
                name,token,_,csrf=sessions[sid]
                if s["users"][name]["token"]!=token:
                    abort(401)
                if op not in ("login","state"):
                    if not secrets.compare_digest(request.headers.get("X-CSRF",""),csrf):
                        abort(403)
                    if op=="logout":
                        sessions.pop(sid)
                        response=jsonify({})
                        response.delete_cookie(cookie,secure=secure)
                        return response
                    if type(body.get("revision")) is not int or body["revision"]!=s["revision"]:
                        abort(409)
                    result=command(engine,s,body,name,mode)
                    if type(result) is dict:
                        return jsonify(result)
                response=jsonify(view(engine,s,name,mode),csrf)
                if op=="login":
                    response.set_cookie(cookie,sid,secure=secure,httponly=True,samesite="Strict",max_age=3600)
                return response
        except (ValueError,KeyError,TypeError,IndexError,AttributeError,EdgeError,OSError):
            return jsonify(error="Check inputs, controller status and native timer ownership."),400
    return app
