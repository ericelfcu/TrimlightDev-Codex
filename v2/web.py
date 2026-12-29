"""Same-origin UI for a single service instance. Role decisions stay on the server."""
import warnings
from getpass import GetPassWarning
from getpass import getpass
import json
import os
import re
import secrets
import time

from flask import g, Flask, request, abort, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

import trimlight_library as lib
import trimlight_week as week
from trimlight_companion import native_entry, native_effects, scheduled_target
from trimlight_edge import playback, EdgeError, TransportFailure
from .engine import digest, safe
from . import production, remote, scheduling, archives, settings, lighting, native
from .platform import SIM, Simulator, manual_state, wiring


def account(password, admin):
    if not isinstance(password, str) or not 14 <= len(password) <= 128 or type(admin) is not bool:
        raise lib.LibraryError("Choose a password with 14–128 characters.")
    return dict(hash=generate_password_hash(password), admin=admin, favorites=[], token=secrets.token_hex(16))


def bootstrap(engine):
    with engine.session() as s:
        if s["users"]:
            raise ValueError("Already enrolled")
        with warnings.catch_warnings():
            warnings.simplefilter("error",GetPassWarning)
            password = getpass("Initial admin password (14+ characters): ")
            if password != getpass("Confirm password: "):
                raise ValueError("Passwords differ")
        s["users"]["admin"] = account(password,True)
        engine.save(s)


def cache_review(e,s,row,data):
    layout=lib.zones(s["record"]["document"]["zones"])
    entries=[]
    for number, raw in native_effects(data).items():
        try:
            item=native_entry(number,raw,layout)
            if item["playable"]:
                from trimlight_edge import clean_effect
                item["preview"]=clean_effect(raw)
            entries.append(item)
        except (ValueError,EdgeError,KeyError,TypeError):
            entries.append(dict(name=str(number),playable=False,local=None))
    if digest(data)!=s["review"]:
        s["areaLayer"]=None
        s["activeIdentity"]=None
    s.update(review=digest(data),playback=lighting.current(e,data),native=entries,
             nativeRaw=data.get("effects"),conflict=not safe(data))
    if not isinstance(e.controller,Simulator):
        native.remember(e,s,data)
        s["reviewWiring"]=wiring(s,data)
        s["conflict"]=not (manual_state(data) and s["reviewWiring"])
        s["controllerInfo"]=dict(name=row["name"],firmware=row["firmware"],
            daily=sum(r["enable"] for r in data["daily"]) if manual_state(data) else None,
            calendar=len(data["calendar"]) if manual_state(data) else None,
            ports=[[p["id"],p["start"],p["end"]] for p in data["ports"]] if s["reviewWiring"] else [])


def view(e,s,user,mode):
    from .designer import visible, preview_data
    u=s["users"][user]
    r=s["record"]
    ids={name:i for name,i in r["identities"].items() if visible(s,i,user)} if r else {}
    permitted=set(ids.values())
    def subset(key):
        return {i:v for i,v in s.get(key,{}).items() if i in permitted}
    record=None
    cards={}
    if r:
        doc=r["document"].copy()
        for field in ("presets","ids"):
            doc[field]={name:doc[field][name] for name in ids}
        record=dict(document=doc,identities=ids,generation=r["generation"])
        for name,key in ids.items():
            try:
                info=preview_data(s,name)
                frame=info["frame"]
                cards[key]=dict(colors=frame[:48],lit=sum(bool(x) for x in frame),
                                motion=info["motion"],segments=info["segments"],reason=info["reason"])
            except (KeyError,ValueError,TypeError,EdgeError,IndexError):
                cards[key]=dict(colors=[],lit=0,motion=None,segments=None,reason="Cannot verify this preset.")
    active=s.get("activeIdentity")
    if active not in permitted and not str(active).startswith("native:"):
        active=None
    playing=s.get("playback")
    owners=(lighting.personal_owner(s), (s.get("pending") or {}).get("owner"))
    if playing and playing["mode"]==1 and any(o and o!=user for o in owners):
        playing=dict(mode=1,personal=True)
        active=None
    result=dict(namedColors=lib.RGB,user=user,admin=u["admin"],favorites=[i for i in u["favorites"] if i in permitted],
                mode=mode,revision=s["revision"],authority=s["authority"],held=s["held"],pending=bool(s["pending"]),
                manual=bool(s["manual"]),playback=playing,record=record,plan=s["plan"],
                designs=subset("designs"),owners=subset("owners"),private=subset("private"),
                simulationOnly=subset("simulationOnly"),activeIdentity=active,cards=cards,
                native=s.get("native",[]),ready=bool(s["review"]),conflict=s.get("conflict",False))
    result.update(production=mode=="control" and production.available(e,s),
                  automatic=bool(s.get("automatic") and s["authority"]),
                  connection=s.get("connection","Connected" if s["review"] else "Checking"))
    if u["admin"]:
        result["diagnostics"]=s.get("diagnostics",[])
    result["ownership"]=native.owner(s)
    result["modeScheduling"]=bool(s.get("isolation"))
    result["nativeBlocked"]=bool(s.get("nativeChanged") or s.get("nativeIntent"))
    result["trial"]=s.get("trial") if s["authority"] else None
    result["scheduleFault"]=s.get("scheduleFault")
    if u["admin"] and mode!="practice":
        result["timers"]=native.info(e,s)
    result["scheduleAccess"]=u.get("scheduleAccess") is True
    result["liveAccess"]=mode=="control" and lighting.permitted(u)
    if result["liveAccess"] and not u["admin"]:
        result["verified"]=bool(s["review"] and s.get("approvedWiring") and
                                s["approvedWiring"]==s.get("reviewWiring"))
        result["controller"]=None
        if result["verified"] and not s["pending"]:
            info=s["controllerInfo"]
            result["controller"]=dict(name="House lights",daily=info["daily"],calendar=info["calendar"])
    if u["admin"]:
        result.update(history=s["history"],accounts=list(s["users"]),pin=s["pin"],devices=s.get("devices",[]))
        result.update(archives.info(e))
        if mode!="practice":
            result.update(controller=s.get("controllerInfo") if s["review"] else None,
                          verified=bool(s["review"] and s.get("approvedWiring") and
                                        s.get("approvedWiring")==s.get("reviewWiring")))
    result.update(settings.info(e,s,user))
    result.update(scheduling.info(e,s,mode))
    if result["production"]:
        result["scheduler"]=production.status(e,s,result)
        if result["liveAccess"] and not s["pending"] and lighting.personal_owner(s) in (None,user):
            result["areaChanges"]=(lighting.layer(s) or {}).get("areas",{})
        result["automationStatus"]=result["scheduler"]["health"]
        result["manual"]=result["scheduler"]["override"]
    if not u["admin"]:
        for key,draft in result["designs"].items():
            if "architecture" in draft:
                result["designs"][key]={"architecture":True}
        result["plan"]={k:v for k,v in s["plan"].items() if k!="location"}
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
    if op.startswith("matter."):
        if (not admin or mode!="control" or not hasattr(e,"matter") or
                not isinstance(g.scope,str)):
            abort(403)
        return e.matter.admin(s,b,user)
    if op in ("areaPreview","areaApply","areaSave"):
        return lighting.combined(e,s,b,user,mode)
    if op=="automatic":
        if not admin or mode!="control" or b.get("confirm") is not True:
            abort(403)
        return production.adopt(e,s,user,s["plan"])
    if op in ("primary","supervise","returnTimer","ackFault"):
        if not admin or mode!="control" or not getattr(e.controller,"pi_scheduler",False) or not e.controller.writable or s.get("nativeIntent") or s["pending"]:
            abort(403)
        if op=="ackFault":
            if s["authority"] or not s.get("scheduleFault") or b.get("confirm") is not True:
                abort(409)
            lighting.manual_read(e,s)
            s.update(scheduleFault=None,connection="Connected",held="Alert acknowledged. Scheduling remains paused.")
            e.note(s,user+" acknowledged the schedule fault after review")
            return e.save(s)
        action=native.return_timer if op=="returnTimer" else native.primary
        return action(e,s,b,user)
    if s["authority"] and s.get("trial") and op in ("resumeNow","toggle"):
        abort(409)
    if s.get("isolation") and (op in ("timerBackup","approve","verifyController") or op.startswith("native")):
        abort(409)
    if op in ("nativeApply","nativePreview","nativeResolve","nativeFinish"):
        return native.command(e,s,b,user,mode)
    if s.get("nativeIntent") and op not in ("review","backup","verify","recover"):
        abort(409)
    if (s.get("nativeChanged") or s.get("piManaged")) and op in ("verifyController","timerBackup","groups","settings.areas"):
        abort(409)
    if op=="plan" and (s.get("nativeChanged") or s.get("piManaged")) and b["plan"]["zone"]!=s["nativeZone"]:
        abort(409)
    if op=="switch" and b.get("target")==2 and (production.available(e,s) and (not admin or isinstance(g.scope,tuple)) or s.get("isolation") or s.get("nativeChanged") or
            s.get("piManaged") and not admin):
        abort(403)
    if not admin and not s["authority"] and (s.get("nativeChanged") or s.get("piManaged")) and op in ("switch","activate"):
        abort(403)
    live=mode=="control" and lighting.permitted(u)
    if mode!="practice" and op in ("activate","switch") and not live:
        abort(403)
    if not admin and mode!="practice" and op=="toggle" and not (live and u.get("scheduleAccess") is True and getattr(e.controller,"pi_scheduler",False)):
        abort(403)
    family_command=live and op in ("review","switch")
    if not admin and family_command and (not s.get("approvedWiring") or not s["pin"] or s["pending"]):
        abort(403)
    if op in ("activate","approve") and s.get("conflict"):
        abort(409)
    if op.startswith("settings."):
        return settings.command(e,s,b,user,mode)
    if not admin and not family_command and op not in ("toggle","favorite","activate","create","edit","delete","preview","share"):
        abort(403)
    if op in ("backup","verify","recover","import"):
        return archives.command(e,s,b,user,mode)
    if op in ("toggle","plan","validatePlan","approve","pause","reconcile","resumeNow","timerBackup"):
        return scheduling.command(e,s,b,user,mode)
    if op in ("disable","user") and (s.get("isolation") or s.get("fallback")) and (s["users"].get(b.get("name"),{}).get("admin") or b.get("admin")):
        s.update(authority=False,piApproval=None,fallback=None,scheduleFault="Administrator changed. Review and reapprove scheduling.")
        e.note(s,s["scheduleFault"])
    if op=="verifyController" and mode=="control" and s.get("hostApproval"):
        abort(409,"Use observation and designate the Pi again after wiring changes.")
    if op=="setup":
        configure(e,s,b,mode)
    elif op=="user":
        name=b["name"]
        lib.require(re.fullmatch("[a-z][a-z0-9_-]{2,31}",name) and name not in s["users"],"Choose an unused 3–32 character username starting with a lowercase letter.")
        s["users"][name]=account(b["password"],b["admin"])
    elif op=="disable":
        if b["name"]==user:
            abort(403)
        other=s["users"][b["name"]]
        other.update(disabled=True,scheduleAccess=False,liveAccess=False,token=secrets.token_hex(16))
    elif op=="discover":
        s["devices"]=e.controller.devices()
    elif op=="select":
        if s["pin"] or b["pin"] not in [d["key"] for d in s["devices"]] or s.get("source") not in (None,b["pin"]):
            abort(409)
        if b.get("confirm") is not True:
            abort(403)
        s["pin"]=b["pin"]
    elif op=="verifyController":
        if (mode=="practice" or not s["review"] or not s.get("reviewWiring") or
                b.get("confirm") is not True or b.get("pin")!=s["pin"]):
            abort(403)
        _, data=e.review(s)
        lib.require(digest(data)==s["review"] and wiring(s,data)==s["reviewWiring"],
                    "Controller changed. Review again before verification.")
        s["approvedWiring"]=s["reviewWiring"]
    elif op=="switch":
        if mode!="control" or set(b)!={"op","revision","confirm","target"} or b["confirm"] is not True:
            abort(403)
        return lighting.switch(e,s,b["target"])
    elif op=="review":
        row, data=e.review(s)
        primary=s["authority"] and s.get("isolation")
        stable=primary and native.isolated(s,data)
        changed=s["authority"] and (not stable if primary else digest(data)!=s["review"])
        if stable and digest(data)!=s["review"]:
            s["manual"]=e.clock().timestamp()
            e.note(s,"External playback reviewed. Next application boundary retains priority.")
        if changed:
            s.update(authority=production.approved(e,s),held="External change. Check lights and review ownership.")
            s["scheduleFault"]=s["held"]
            e.note(s,s["held"])
        cache_review(e,s,row,data)
        s["connection"]="Connected"
        if not changed and not s["pending"] and not s.get("nativeIntent"):
            s["held"]="Check wiring or timer settings." if s["conflict"] else None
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
        from .designer import visible
        if identity not in s["record"]["identities"].values() or not visible(s,identity,user):
            abort(400)
        fav=u["favorites"]
        fav.remove(identity) if identity in fav else fav.append(identity)
    elif op=="activate":
        return lighting.activate(e,s,b,user,mode)
    else:
        from .designer import design
        return design(e,s,b,user)
    e.note(s, user+" · "+op)
    e.save(s)


def create(engine,mode,*,pi_hosts=None):
    app=Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"]=12*1024*1024
    origin=os.environ.get("V2_ORIGIN","http://127.0.0.1:8765")
    secure=origin.startswith("https://")
    proxy=os.environ.get("V2_PROXY_KEY","")
    if origin!="http://127.0.0.1:8765" and not (re.fullmatch(r"https://[a-z0-9.-]+(:[0-9]+)?",origin)
                                              and len(proxy)>=32):
        raise ValueError("Invalid origin or proxy key")
    hosts={origin.split("//")[1]}
    if pi_hosts is not None:
        if not secure or not hosts.issubset(pi_hosts):
            raise ValueError("Invalid appliance origin")
        hosts=set(pi_hosts)
    cookie="__Host-v2" if secure else "v2"
    sessions={}
    failures=[]

    @app.before_request
    def guard():
        host=request.headers.get("Host")
        if (request.remote_addr!="127.0.0.1" or
                any(h.lower().startswith(("forwarded","x-forwarded","x-real-ip","tailscale-"))
                    for h in request.headers.keys())):
            abort(403)
        key=proxy
        g.scope=host
        if host not in hosts:
            if pi_hosts is None or not remote.valid(host):
                abort(403)
            status,key=remote.status()
            if not key or host!=status["host"] or not remote.peer(request.headers.get("X-V2-Peer")):
                abort(403)
            g.scope=(host,key)
        elif "X-V2-Peer" in request.headers:
            abort(403)
        marker=request.headers.get("X-V2-Proxy","")
        if secure and (not marker.isascii() or not secrets.compare_digest(marker,key)):
            abort(403)
        expected=("https://" if secure else "http://")+request.headers["Host"]
        if "Origin" in request.headers and request.headers["Origin"]!=expected:
            abort(403)
        if request.method=="POST" and ("Origin" not in request.headers or request.mimetype!="application/json"):
            abort(403)

    @app.after_request
    def headers(response):
        response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
            "Referrer-Policy":"no-referrer","Content-Security-Policy":
            "default-src 'self'; img-src 'self' blob: data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    @app.errorhandler(409)
    def conflict(problem):
        return jsonify(error=(problem.description if problem.description!=type(problem).description else
                       "This action conflicts with an existing name, schedule or pending change.")),409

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
            if op not in ("import","settings.photo") and len(request.get_data())>256*1024:
                abort(413)
            if any(not isinstance(body[k],str) or len(body[k])>128 for k in ("password","current") if k in body):
                abort(400)
            with engine.session() as s:
                # A request may have waited behind another controller action.
                if isinstance(g.scope,tuple):
                    current,key=remote.status()
                    if not key or (current["host"],key)!=g.scope:
                        abort(403)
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
                    if sid in sessions and sessions[sid][4]==g.scope:
                        sessions.pop(sid)
                    sid=secrets.token_urlsafe(32)
                    sessions[sid]=(name,u["token"],t+3600,secrets.token_urlsafe(32),g.scope)
                if sid not in sessions or sessions[sid][4]!=g.scope:
                    abort(401)
                name,token,_,csrf,_=sessions[sid]
                if name not in s["users"] or s["users"][name].get("disabled") or s["users"][name]["token"]!=token:
                    abort(401)
                if op not in ("login","state"):
                    if not secrets.compare_digest(request.headers.get("X-CSRF",""),csrf):
                        abort(403)
                    if op=="version":
                        return jsonify(revision=s["revision"],heartbeat=engine.heartbeat.isoformat() if engine.heartbeat else None)
                    if op=="logout":
                        sessions.pop(sid)
                        response=jsonify({})
                        response.delete_cookie(cookie,secure=secure)
                        return response
                    if type(body.get("revision")) is not int or body["revision"]!=s["revision"]:
                        abort(409,"Another action changed this household. Refresh before trying again.")
                    if isinstance(g.scope,tuple) and (op=="automatic" or op=="plan" and body.get("automatic") is True or op.startswith("native") or op in ("approve","timerBackup","primary","supervise","ackFault","returnTimer") and mode=="control"):
                        abort(403)
                    result=command(engine,s,body,name,mode)
                    if type(result) is dict:
                        return jsonify(result)
                result=view(engine,s,name,mode)
                if pi_hosts and result["admin"]:
                    if hasattr(engine,"matter") and isinstance(g.scope,str):
                        result["matter"]=engine.matter.status(s)
                    result["remote"]=dict(remote.status()[0],local=list(pi_hosts))
                response=jsonify(result,csrf)
                if op=="login":
                    response.set_cookie(cookie,sid,secure=secure,httponly=True,samesite="Strict",max_age=3600)
                return response
        except (lib.LibraryError,scheduling.ScheduleError) as problem:
            return jsonify(error=str(problem)),400
        except TransportFailure:
            return jsonify(error="Read failed. Check Windows enrollment, internet access and controller status. Review again."),400
        except EdgeError:
            return jsonify(error="Playback cannot be represented or verified. Review the controller and simplify the pattern."),400
        except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError,OverflowError,RecursionError):
            return jsonify(error="Check inputs, controller status and native timer ownership."),400
    return app
