"""One-slot supervised Edge validation. No generic write or calendar mutation."""
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
import os
import stat
import time

from flask import abort
import trimlight_library as lib
import trimlight_week as week
from . import archives
from .engine import check_clock, digest, pi_enabled
from .platform import manual_state, wiring
from .scheduling import require

WINDOW = Path("/run/trimlight-native-window")
FIELDS = {"id","effectId","enable","repetition","startTime","endTime"}


def permission(checksum):
    if os.name!='posix' or not checksum:
        return None
    try:
        meta=WINDOW.lstat()
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid or meta.st_mode & 0o022:
            return None
        stage,key=WINDOW.read_text().split()
        if key==checksum and stage in ("test","accepted") and 0<=time.time()-meta.st_mtime<900:
            return stage
    except (OSError,ValueError):
        pass
    return None


def stage(e,s):
    return getattr(e.controller,"native_permission",permission)(s.get("nativeChecksum"))


def rules(data):
    return deepcopy({k:data[k] for k in ("daily","calendar","switchState")})


def fixed(data):
    # Mode and playback can change between supervised steps, never during a write.
    return lib.revision({k:data.get(k) for k in
                         ("effects","ports","ic","colorOrder","combinedEffect","overlayEffects","fwVersionName")})


def validate(data):
    require(manual_state(data) and data.get("state")==0 and type(data.get("state")) is int,
            "Need a normal controller and two complete daily slots.")
    require(data["calendar"]==[], "Calendar entries block changes. No calendar will be deleted.")
    for r in data["daily"]:
        require(set(r)==FIELDS and type(r["repetition"]) is int and r["repetition"] in range(4)
                and type(r["effectId"]) is int and r["effectId"] in range(1,200)
                and sum(type(x.get("id")) is int and x["id"]==r["effectId"] for x in data["effects"])==1,
                "Unsupported daily fields or missing or ambiguous preset. No change sent.")
        for k in ("startTime","endTime"):
            t=r[k]
            require(type(t) is dict and set(t)=={"hours","minutes"} and
                    all(type(t[f]) is int and 0<=t[f]<n for f,n in (("hours",24),("minutes",60))),
                    "Unknown timer format. Preserve the original slots.")


def local_date(data,instant,zone):
    local=instant.astimezone(week.timezone(zone))
    t=data.get("currentDatetime")
    keys=("year","month","day","hours","minutes","seconds")
    require(type(t) is dict and all(type(t.get(k)) is int for k in keys),
            "Missing controller clock. Check time and review again.")
    year=t["year"]+2000 if 0<=t["year"]<100 else t["year"]
    reported=datetime(year,*(t[k] for k in keys[1:]))
    require(local.date()==reported.date() and abs((local.replace(tzinfo=None)-reported).total_seconds())<=120,
            "Controller date or time differs from the schedule timezone. No change sent.")
    return dict(month=local.month,day=local.day)


def payload(data,slot,enable,instant,zone):
    validate(data)
    require(type(slot) is int and slot in (0,1) and type(enable) is bool,"Select one daily flag.")
    rule=next(r for r in data["daily"] if r["id"]==slot)
    require(rule["enable"]!=enable,"Flag already matches. Review again.")
    return dict(deepcopy(rule),enable=enable,currentDate=local_date(data,instant,zone))


def remember(e,s,data):
    s["nativeRead"]=rules(data) if manual_state(data) else None
    s["nativeReadAt"]=e.clock().isoformat()
    s["nativeFixed"]=fixed(data)


def capture(e,s,data):
    require(not s.get("nativeIntent") and not s.get("nativeChanged") and not s.get("piManaged"),
            "Finish recovery before replacing a baseline.")
    original=rules(data)
    if s.get("nativeRules"):
        require(original["daily"]==s["nativeRules"]["daily"] and original["calendar"]==s["nativeRules"]["calendar"],
                "Current flags or definitions differ. Keep the original recovery point.")
    remember(e,s,data)
    s.update(nativeRules=original,nativeCaptured=s["nativeReadAt"],nativeZone=s["plan"]["zone"],
             nativeBaseline=fixed(data),nativeProof=[],nativeChanged=[],nativeTrial=None)
    s["nativeChecksum"]=lib.revision([s["pin"],s["approvedWiring"],s["nativeZone"],
                                      s["nativeCaptured"],s["nativeBaseline"],original])
    s["timerBackup"]=archives.snapshot(e,s,"native-rules")


def filename(s):
    name=s.get("timerBackup")
    require(isinstance(name,str) and archives.NAME.fullmatch(name) and name.startswith("native-rules-"),
            "First save and verify a new native backup.")
    return name


def baseline(e,s):
    return validate_copy(s,archives.read_archive(archives.private_directory(e.root/"backups")/filename(s),False))


def validate_copy(s,old):
    key=lib.revision([old["pin"],old["approvedWiring"],old.get("nativeZone"),old.get("nativeCaptured"),
                      old.get("nativeBaseline"),old["nativeRules"]])
    require(key==s.get("nativeChecksum")==old.get("nativeChecksum") and
            all(old.get(k)==s.get(k) for k in ("pin","approvedWiring","nativeZone","nativeBaseline","nativeRules"))
            and s["nativeZone"]==s["plan"]["zone"],"Backup, timezone or controller mismatch. Preserve the original.")
    return old["nativeRules"]


def flags(data):
    return {r["id"]:r["enable"] for r in data["daily"]}


def verify(e,s,data,expected):
    validate(data)
    check_clock(e.controller)
    local_date(data,e.clock(),s["plan"]["zone"])
    require(s.get("approvedWiring") and wiring(s,data)==s["approvedWiring"] and fixed(data)==s["nativeBaseline"]
            and lib.revision(data["daily"])==lib.revision(expected["daily"])
            and data["calendar"]==expected["calendar"],"Wiring, presets or timers changed. Stop and compare the backup.")


def expected_rules(s):
    result=deepcopy(s["nativeRules"])
    for r in result["daily"]:
        if r["id"] in s["nativeChanged"]:
            r["enable"]=not r["enable"]
    return result


def approve(e,s):
    require(stage(e,s)=="accepted","Pi handoff locked. Validate recovery and authorize locally first.")
    original=baseline(e,s)
    _,data=e.review(s,True)
    verify(e,s,data,expected_rules(s))
    remember(e,s,data)
    require(s.get("nativeTrial") is None,"Restore the trial first.")
    require(all(not enabled or i in s["nativeProof"] for i,enabled in flags(original).items()),
            "First verify a reversible flag trial for each originally enabled slot.")
    require(stage(e,s)=="accepted","Authorization expired. Repeat the review.")
    s["piManaged"]=True


def guarded_hash(data):
    return lib.revision([digest(data),fixed(data),data.get("state")])


def observe(e,s,intent):
    # Never poll through contradictory evidence.
    for _ in range(2):
        e.pause(1)
        _,data=e.review(s)
        require(guarded_hash(data)==intent["after"],"Unexpected readback. Do not resend.")
    return data


def finish(e,s,data,intent,confirmed):
    slot=intent["slot"]
    if intent["stage"]=="recovery":
        s["nativeTrial"]=None
        s["nativeProof"]=[n for n in s["nativeProof"] if n!=slot]
    if confirmed:
        changed=s["nativeChanged"]
        if slot in changed:
            changed.remove(slot)
            if intent["stage"]=="test" and s.get("nativeTrial")==slot and slot not in s["nativeProof"]:
                s["nativeProof"].append(slot)
        else:
            changed.append(slot)
            if intent["stage"]=="test":
                s["nativeTrial"]=slot
    if slot not in s["nativeChanged"]:
        s["nativeTrial"]=None
    remember(e,s,data)
    s.update(nativeIntent=None,review=None,held="Readback recorded. Review controller again before continuing.")
    e.note(s,"Daily slot "+str(slot)+(" verified changed" if confirmed else " reviewed unchanged"))
    e.save(s)


def command(e,s,b,user,mode):
    from .lighting import manual_read
    if not s["users"][user]["admin"] or mode!="control" or not pi_enabled(e.controller) or not e.controller.writable:
        abort(403)
    require(not s["authority"] and not s["pending"],"Pause automation and reconcile lighting first.")
    original=baseline(e,s)
    op=b["op"]
    intent=s.get("nativeIntent")
    if op=="nativeResolve":
        require(intent and b.get("confirm")=="CHECKED INDEPENDENTLY","Verify the actual slot independently first.")
        _,data=e.review(s)
        observed=guarded_hash(data)
        require(observed in (intent["before"],intent["after"]) and digest(data)==s["review"],
                "Unexpected change. Stop and retain all backups.")
        data=observe(e,s,dict(after=observed))
        # Ambiguity never establishes eligibility for automatic handoff.
        intent["stage"]="recovery"
        return finish(e,s,data,intent,observed==intent["after"])
    require(not intent,"Resolve the pending native operation first.")
    row,data=manual_read(e,s)
    verify(e,s,data,expected_rules(s))
    if op=="nativeFinish":
        require(b.get("confirm") is True and not s["nativeChanged"] and data["switchState"]==2
                and flags(data)==flags(original),"Verify original rules and Native Timer first.")
        remember(e,s,observe(e,s,dict(after=guarded_hash(data))))
        s.update(piManaged=False,scheduleFault=None,held="Original native timers and mode verified.")
        e.note(s,s["held"])
        return e.save(s)
    access=stage(e,s)
    require(access in ("test","accepted"),"Native changes locked. Open a supervised local window.")
    require(data["switchState"] in (0,1),"Select Manual or Off separately before touching flags.")
    slot=b["slot"]
    require(type(slot) is int and slot in (0,1),"Select a daily slot.")
    restore=slot in s["nativeChanged"]
    require(restore or s.get("nativeTrial") is None and not s.get("piManaged") and (not s["nativeChanged"] if access=="test"
            else slot in s["nativeProof"] and flags(original)[slot]),"Restore the trial or validate this slot first.")
    enable=not flags(data)[slot]
    body=payload(data,slot,enable,e.clock(),s["nativeZone"])
    phrase=("RESTORE" if restore else "ENABLE" if enable else "DISABLE")+" "+str(slot)
    token=lib.revision([s["revision"],s["nativeChecksum"],access,body,guarded_hash(data),user])
    if op=="nativePreview":
        return dict(body=body,phrase=phrase,token=token)
    require(op=="nativeApply" and b.get("confirm")==phrase and b.get("token")==token,
            "Proposal expired. Review the exact change again.")
    backup=archives.snapshot(e,s,"before-native")
    row,fresh=manual_read(e,s)
    verify(e,s,fresh,expected_rules(s))
    require(stage(e,s)==access and guarded_hash(fresh)==guarded_hash(data)
            and payload(fresh,slot,enable,e.clock(),s["nativeZone"])==body,"Proposal changed. Stop.")
    after=deepcopy(data)
    next(r for r in after["daily"] if r["id"]==slot)["enable"]=enable
    intent=dict(slot=slot,before=guarded_hash(data),after=guarded_hash(after),stage=access,backup=backup)
    s.update(nativeIntent=intent,review=None,held="Native outcome uncertain. Do not retry. Check independently.")
    e.note(s,f"{user} · {phrase} · {backup}")
    e.save(s)
    try:
        e.controller.api._request("device/daily/save",row["id"],body)
        result=observe(e,s,intent)
    except Exception:
        e.note(s,s["held"])
        return e.save(s)
    finish(e,s,result,intent,True)


def drift(s):
    if not (s.get("nativeChanged") or s.get("piManaged")):
        return False
    data=s.get("nativeRead")
    expected=expected_rules(s)
    return (not data or s.get("nativeBaseline")!=s.get("nativeFixed")
            or any(lib.revision(data[k])!=lib.revision(expected[k]) for k in ("daily","calendar")))


def owner(s):
    if s.get("nativeIntent") or s["pending"] or s.get("scheduleFault") or drift(s):
        return "Recovery Required"
    if s["authority"]:
        return "Raspberry Pi"
    if s.get("isolation"):
        return "Paused"
    if s.get("nativeChanged") or s.get("piManaged"):
        return "Transition Pending"
    if s["review"] and (s.get("playback") or {}).get("mode")==2:
        return "Native Controller"
    return "Paused"


def info(e,s):
    return dict(primary=bool(s.get("hostApproval")),isolated=bool(s.get("isolation")),current=s.get("nativeRead"),at=s.get("nativeReadAt"),
                original=s.get("nativeRules"),captured=s.get("nativeCaptured"),
                checksum=s.get("nativeChecksum"),backup=s.get("timerBackup"),
                changed=s.get("nativeChanged",[]),proof=s.get("nativeProof",[]),
                pending=bool(s.get("nativeIntent")),managed=bool(s.get("piManaged")),
                window=stage(e,s),drift=drift(s) or bool(s.get("nativeBaseline") and s.get("nativeFixed")!=s["nativeBaseline"]))


# Mode ownership is separate from the optional native-flag handoff.
def configuration(data):
    return lib.revision([fixed(data), data.get("daily"), data.get("calendar"), data.get("state")])


def isolated(s,data):
    return (manual_state(data) and type(data.get("state")) is int and data["state"]==0
            and configuration(data)==s.get("isolation") and s.get("hostApproval")
            and s.get("approvedWiring") and wiring(s,data)==s["approvedWiring"])


def trial_window(e,s,data,b):
    from .engine import events
    from .scheduling import winner
    now=e.clock()
    zone=week.timezone(s["plan"]["zone"])
    end=now+timedelta(minutes=15)
    require(not data["calendar"] and not winner(s["plan"],now),
            "Supervised testing needs an empty native calendar and no current app window.")
    upcoming=list(events(s["plan"],now,end))
    require(len(upcoming)>=2 and upcoming[0][1]["identity"]!="off" and upcoming[1][1]["identity"]=="off",
            "Schedule one start followed by Off within 15 minutes.")
    start,stop=[t for t,_ in upcoming[:2]]
    require(start-now>=timedelta(seconds=60) and stop-start>=timedelta(minutes=2)
            and end-stop>=timedelta(minutes=1) and b.get("times")==[t.astimezone(zone).isoformat() for t in (start,stop)],
            "Refresh the forecast. Start at least a minute ahead, run at least two minutes and end within 14 minutes.")
    # Treat every enabled daily edge as applicable, regardless of weekday encoding.
    minute=now.replace(second=0,microsecond=0)-timedelta(minutes=5)
    while minute<=end+timedelta(minutes=5):
        civil=minute.astimezone(zone)
        require(civil.utcoffset()==now.astimezone(zone).utcoffset(),"Avoid a clock change during testing.")
        for row in data["daily"]:
            if not row["enable"]:
                continue
            for key in ("startTime","endTime"):
                value=row.get(key)
                require(type(value) is dict and all(type(value.get(k)) is int and 0<=value[k]<limit
                        for k,limit in (("hours",24),("minutes",60))),"Cannot verify native boundary times.")
                require((value["hours"],value["minutes"])!=(civil.hour,civil.minute),
                        "Too close to a native start or stop. Keep the full test window five minutes clear.")
        minute+=timedelta(minutes=1)
    return dict(start=start.timestamp(),stop=stop.timestamp(),expires=end.timestamp(),started=False)


def primary(e,s,b,user):
    from .lighting import manual_read
    from .scheduling import preflight
    from .engine import binding
    require(not s["authority"] and not s.get("piManaged") and not s.get("nativeChanged")
            and not s.get("nativeIntent") and s.get("hostApproval") and not s["pending"],
            "Finish recovery and designate this Pi first.")
    require(any(r["enabled"] for r in s["plan"]["rules"]),"Enable a schedule first.")
    preflight(s["plan"],s,False)
    _,data=manual_read(e,s)
    check_clock(e.controller)
    local_date(data,e.clock(),s["plan"]["zone"])
    require(type(data.get("state")) is int and data["state"]==0 and
            s.get("nativeRead")==rules(data) and fixed(data)==s.get("nativeFixed"),
            "Review controller configuration and mode again.")
    timers=any(flags(data).values()) or bool(data["calendar"])
    supervised=b["op"]=="supervise"
    required="SUPERVISE ONCE" if supervised else "ISOLATION VERIFIED" if timers else "PI OWNS LIGHTS"
    require(b.get("handoff")==required and b.get("confirm") is True,
            "Verify Manual and Off across native boundaries before approval.")
    if supervised:
        require(not s.get("scheduleFault"),"Review and acknowledge the previous scheduling alert first.")
        trial_window(e,s,data,b)
    s["plan"]["owner"]="dashboard"
    s["isolation"]=configuration(data)
    copy=archives.snapshot(e,s,"before-automation")
    _,last=manual_read(e,s)
    require(isolated(s,last),"Controller settings changed. Review again.")
    check_clock(e.controller)
    local_date(last,e.clock(),s["plan"]["zone"])
    s.update(automatic=False,retryAt=None,recalculate=False,fallback=None)
    s["trial"]=trial_window(e,s,last,b) if supervised else None
    e.trial_deadline=time.monotonic()+900 if supervised else None
    s.update(piApproval=binding(s),authority=True,scheduleFault=None,held=None,
             manual=None,cursor=e.clock().timestamp())
    e.note(s,user+" approved mode scheduling · "+required+" · "+copy)
    e.save(s)


def return_timer(e,s,b,user):
    from .lighting import manual_read
    require(s.get("isolation") and b.get("confirm") is True,"Confirm release of application authority.")
    # Release before any network request, including a failed read or an ambiguous switch.
    if s.get("automatic") and s["authority"]:
        s["fallback"]=s["piApproval"]
    s.update(authority=False,piApproval=None,manual=None,held="Scheduling released. Verify Native Timer.")
    e.note(s,user+" relinquished application scheduling")
    e.save(s)
    row,data=manual_read(e,s)
    require(isolated(s,data),"Settings changed. Scheduling stopped. Inspect native rules.")
    if data["switchState"]!=2:
        if not e.dispatch(s,dict(mode=2,effect=None),None,row,data):
            return
    s.update(isolation=None,manual=None,scheduleFault=None,held="Native Timer confirmed. Application scheduling released.")
    e.note(s,s["held"])
    e.save(s)
