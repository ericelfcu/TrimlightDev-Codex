"""Designated Pi operation. Called under the household lock and SQLite session."""
from datetime import datetime, timezone
import secrets

from trimlight_edge import EdgeError, TransportFailure, BeforeDispatch
from .engine import binding, check_clock, digest, events, pi_enabled
from .native import configuration, isolated, guarded_hash, fixed
from .scheduling import ScheduleError, preflight, require, target_for, winner, window
from trimlight_week import timezone as local_zone

UTC = timezone.utc


def available(e,s):
    return bool(pi_enabled(e.controller) and e.controller.writable and s.get("hostApproval")
                and s.get("approvedWiring") and not any(s.get(k) for k in
                ("piManaged","nativeChanged","nativeIntent","trial")))


def approved(e,s):
    return bool(s.get("automatic") and available(e,s) and s.get("isolation")
                and s["plan"]["owner"]=="dashboard" and s.get("piApproval")==binding(s))


def trace(e,s,code):
    # Only internal constants and numbers. Never include request bodies, names or exception text.
    entry=[e.clock().isoformat(),s.get("operation","-"),code]
    s["diagnostics"]=[entry]+s.get("diagnostics",[])[:199]
    e.note(s,"["+entry[1]+"] "+code)


def begin(e,s,code):
    s["operation"]=secrets.token_hex(5)
    trace(e,s,code)


def classify(exc):
    if isinstance(exc,BeforeDispatch):
        return "Request preparation failed"
    if isinstance(exc,TransportFailure):
        return "Read "+exc.kind
    if isinstance(exc,TimeoutError):
        return "Timeout"
    if isinstance(exc,OSError):
        return "Transport unavailable"
    for prefix,reason in (("Authentication failed","Authentication failed"),
                          ("Cloud rejected","API rejection"),
                          ("Cloud service unavailable","Cloud unavailable"),
                          ("Selected controller is offline","Controller unavailable"),
                          ("Pi clock","Clock not synchronized"),
                          ("Controller configuration","Controller configuration changed"),
                          ("Competing","Competing playback")):
        if str(exc).startswith(prefix):
            return reason
    if isinstance(exc,ScheduleError):
        return "Ownership, time or schedule validation failed"
    if isinstance(exc,EdgeError):
        return "Unexpected controller response"
    return "Worker execution failure"


def transient(exc):
    return (not isinstance(exc,BeforeDispatch) and
            (isinstance(exc,OSError) or isinstance(exc,TransportFailure) and
             exc.kind in ("TimeoutError","ConnectionError","OSError","HTTPException") or
             classify(exc) in ("Cloud unavailable","Controller unavailable","Clock not synchronized")))


def active(plan,now):
    hit=winner(plan,now)
    return plan["rules"][hit[1]] if hit else None


def outcome(plan,now):
    hit=winner(plan,now)
    if not hit:
        return None
    rule=plan["rules"][hit[1]]
    return (rule["identity"],rule.get("brightness"),
            window(plan,rule,hit[2],local_zone(plan["zone"])))


def adopt(e,s,user,plan):
    """One local admin decision for legacy definitions. Never enable disabled rows."""
    from .lighting import manual_read
    from .archives import snapshot
    require(available(e,s) and not s["authority"] and not s["pending"] and not s.get("scheduleFault"),
            "Resolve outstanding lighting alerts first.")
    check_clock(e.controller)
    preflight(plan,s,False)
    _,data=manual_read(e,s,absolute=True)
    require(type(data.get("state")) is int and data["state"]==0 and
            s.get("nativeFixed")==fixed(data)
            and all((s.get("nativeRead") or {}).get(k)==data[k] for k in ("daily","calendar")),
            "Controller settings changed. Refresh before enabling.")
    snapshot(e,s,"before-automation")
    s.update(isolation=configuration(data),automatic=True,awaitManual=None,recalculate=False,fallback=None,authority=True,
             held=None,retryAt=None,attempts=0,connection="Connected",cursor=e.clock().timestamp())
    begin(e,s,"Production schedules selected")
    update(e,s,plan,first=True)


def update(e,s,plan,*,first=False,edited=None):
    require(available(e,s) and s.get("automatic") and s["authority"] and
            not s["pending"] and not s.get("retryAt") and (first or s["piApproval"]==binding(s)),
            "Wait for recovery or resume scheduling first.")
    preflight(plan,s,False)
    now=e.clock()
    previous=outcome(s["plan"],now)
    proposed=active(plan,now)
    last=datetime.fromtimestamp(s["cursor"],UTC)
    require(now>=last and (now-last).days<3 and not next(events(s["plan"],last,now),None),
            "A lighting event is due. Refresh after it runs.")
    plan=dict(plan,owner="dashboard")
    changed=(bool(proposed) if first else previous!=outcome(plan,now) or
             bool(edited and proposed and proposed["identity"]==edited))
    s.update(plan=plan,cursor=now.timestamp())
    s["piApproval"]=binding(s)
    begin(e,s,"Active schedule revised" if changed else "Schedule saved")
    if changed:
        s.update(recalculate=True,manual=None)
    e.save(s)
    if changed:
        run(e,s)


def schedule_retry(e,s,reason):
    n=s.get("attempts",0)+1
    delay=min(300,15*2**min(n-1,5))
    s.update(attempts=n,retrySince=e.clock().timestamp(),retryAt=e.clock().timestamp()+delay,
             connection="Temporarily unavailable" if n==1 else "Reconnecting")
    trace(e,s,reason+" · read again in "+str(delay)+"s")
    e.save(s)


def stop(e,s,reason):
    message=reason+". Check lights and review in Settings."
    keep=approved(e,s)
    if keep:
        s["cursor"]=max(s["cursor"],e.clock().timestamp())
    s.update(authority=keep,piApproval=s.get("piApproval") if keep else None,awaitManual=None,
             held=message,scheduleFault=message,retryAt=None,
             connection="Action required",recalculate=False)
    trace(e,s,reason)
    e.save(s)


def run(e,s):
    """Resolve the current winner once, never replay a backlog."""
    now=e.clock()
    action="event"
    try:
        last=datetime.fromtimestamp(s["cursor"],UTC)
        if now<last:
            return stop(e,s,"Clock moved backwards")
        if (now-last).days>370:
            return stop(e,s,"Extended outage")
        event=next(events(s["plan"],last,now),None)
        if s["pending"] and not event:
            return
        if s.get("retryAt") and now.timestamp()<s["retryAt"]:
            retry_since=datetime.fromtimestamp(s.get("retrySince",s["cursor"]),UTC)
            if not next(events(s["plan"],retry_since,now),None):
                return
        if not event and not s.get("recalculate") and not s.get("retryAt"):
            if (now-last).total_seconds()>=21600:
                s.update(cursor=now.timestamp())
                e.save(s,public=False)
            return
        if not s.get("retryAt") and not s.get("recalculate"):
            begin(e,s,"Scheduled boundary "+event[0].isoformat())
        intended=active(s["plan"],now)
        action="Off" if not intended or intended["identity"]=="off" else "preset"
        if event:
            s["manual"]=None
        trace(e,s,"Checking clock, host and controller · "+action)
        check_clock(e.controller)
        if not available(e,s) or not s.get("isolation") or binding(s)!=s.get("piApproval"):
            return stop(e,s,"Internal authorization failed")
        row,data=e.review(s,True,boundary_due=True)
        trace(e,s,"Controller stable across two reads")
        check_clock(e.controller)
        stamp=e.clock()
        if stamp<now:
            return stop(e,s,"Clock moved backwards")
        rule=active(s["plan"],stamp) or {"identity":"off"}
        action="Off" if rule["identity"]=="off" else "preset"
        if s["pending"]:
            p=s["pending"]
            # A later opposite action is a new intent, never a retry. The
            # approved plan, identity, configuration and two reads must agree.
            if p.get("approved")!=binding(s) or p.get("requireReview") or (
                    (p["target"]["mode"]==0)==(action=="Off") and e.current(data)!=p["target"]):
                return stop(e,s,"Blocked scheduled "+action+" · previous command unresolved")
            trace(e,s,"Previous intent superseded at a new verified boundary")
            s.update(pending=None,awaitManual=None)
        if s.get("awaitManual") and guarded_hash(data)!=s["awaitManual"]:
            return stop(e,s,"Playback changed during recovery")
        target,ref=target_for(s,rule,data,False)
        s.update(recalculate=False,awaitManual=None,attempts=0,retryAt=None,connection="Connected",scheduleFault=None,held=None)
        if e.current(data)==target:
            s.update(cursor=stamp.timestamp(),manual=None,areaLayer=None,playbackOwner=None,
                     activeIdentity=rule["identity"] if target["mode"] else None)
            trace(e,s,"Readback already matches current schedule")
            return e.save(s)
        trace(e,s,"Current winner · "+("Off" if not target["mode"] else "preset"))
        e.dispatch(s,target,ref,row,data,stamp.timestamp(),rule["identity"])
    except Exception as exc:
        if not s["pending"] and transient(exc):
            return schedule_retry(e,s,classify(exc))
        stop(e,s,"Blocked scheduled "+action+" · "+classify(exc))


def reconcile(e,s):
    """Read only. An unmatched intent is never assumed undelivered."""
    pending=s["pending"]
    if not pending or pending.get("requireReview") or not available(e,s) or not s.get("isolation"):
        return False
    _,first=e.review(s)
    row,data=e.review(s)
    if not isolated(s,data) or guarded_hash(first)!=guarded_hash(data):
        pending["requireReview"]=True
        return False
    resume=bool(s.get("automatic") and pending.get("approved")==binding(s)
                and s.get("piApproval")==binding(s))
    if e.current(data)!=pending["target"]:
        expected=pending.get("awaitManual")
        if not (resume and expected and guarded_hash(data)==expected):
            if expected and guarded_hash(data)==pending.get("beforeMode"):
                pending["stablePrior"]=pending.get("stablePrior",0)+1
            if expected and guarded_hash(data)!=pending.get("beforeMode"):
                pending["requireReview"]=True
            elif (resume and expected and pending["stablePrior"]>=4 and
                  e.clock().timestamp()-pending["when"]>=180 and
                  guarded_hash(data)==pending.get("beforeMode")):
                # Mode update acknowledged, no effect ever sent. Retire this
                # occurrence as missed, never resend it or claim success.
                from .web import cache_review
                cache_review(e,s,row,data)
                msg="Scheduled activation missed · unchanged prior mode. Next boundary retained."
                s.update(pending=None,authority=True,connection="Connected",scheduleFault=msg,
                         held=None,manual=None,missed=msg)
                trace(e,s,msg)
                return True
            return False
        # The only write was a mode switch. Resume at the current winner after
        # another stable pair, with the original raw P4-1 expectation intact.
        s.update(recalculate=True,awaitManual=expected)
        trace(e,s,"Delayed Manual verified · no effect previously dispatched")
    s.update(pending=None,areaLayer=None,authority=resume or approved(e,s),held=None,scheduleFault=None,playback=e.current(data),
             review=digest(data),activeIdentity=None if s.get("awaitManual") else pending.get("identity"),playbackOwner=pending.get("owner"),
             connection="Connected",manual=None if pending.get("when") else s.get("manual"))
    trace(e,s,"Confirmed prior intent by two matching reads")
    e.save(s)
    return True


def maintain(e,startup=False):
    """Startup and outage probes are read-only, including crash reconciliation."""
    with e.session() as s:
        if not available(e,s) or s.get("retryAt") and s["authority"]:
            return
        if not startup and not s["pending"] and s.get("connection") not in ("Reconnecting","Temporarily unavailable"):
            return
        if s.get("probeAt",0)>e.clock().timestamp() and not startup:
            return
        if s["pending"] and (s["pending"].get("requireReview") or
                not startup and s.get("probeCount",0)>=4):
            return
        if s["pending"] and s["pending"].get("operation"):
            s["operation"]=s["pending"]["operation"]
            trace(e,s,"Recovery read")
        else:
            begin(e,s,"Startup verification" if startup else "Recovery read")
        try:
            if s["pending"]:
                if reconcile(e,s):
                    s.update(probeAt=0,probeCount=0)
                    e.save(s)
                    return
                s["connection"]="Action required" if (s.get("probeCount",0)>=3 or
                        s["pending"].get("requireReview")) else "Recovering"
                trace(e,s,"Pending intent could not be confirmed")
                s.update(probeCount=s.get("probeCount",0)+1,probeAt=e.clock().timestamp()+60)
            else:
                from .web import cache_review
                row,data=e.review(s)
                from .platform import wiring, manual_state
                if (not manual_state(data) or wiring(s,data)!=s["approvedWiring"] or
                        s["authority"] and not isolated(s,data)):
                    return stop(e,s,"Controller configuration changed")
                cache_review(e,s,row,data)
                s.update(probeCount=0,probeAt=0,connection="Connected")
                if not s.get("scheduleFault"):
                    s["held"]=None
                trace(e,s,"Verified controller")
        except Exception as exc:
            if transient(exc):
                s.update(probeCount=s.get("probeCount",0)+1,connection="Reconnecting",
                         probeAt=e.clock().timestamp()+min(300,30*2**min(4,s.get("probeCount",0))))
                if s["pending"] and s["probeCount"]>=4:
                    s["connection"]="Action required"
                trace(e,s,classify(exc))
            else:
                return stop(e,s,classify(exc))
        e.save(s)


def reclaim(e,s,data):
    if not s.get("fallback"):
        return
    require(available(e,s) and not s.get("scheduleFault") and not s["pending"] and s.get("automatic"),
            "Check ownership before resuming.")
    s["isolation"]=configuration(data)
    require(binding(s)==s["fallback"] and isolated(s,data),"Settings changed. Resume as administrator.")
    check_clock(e.controller)
    s.update(authority=True,piApproval=binding(s),fallback=None,cursor=e.clock().timestamp())
    trace(e,s,"Restored existing schedule ownership")


def status(e,s,view):
    """A plan grant and a healthy worker are separate facts. No device or user names."""
    now=e.clock()
    plan=s["plan"]
    hit=winner(plan,now)
    upcoming=view.get("next")
    def label(rule):
        if rule["identity"]=="off":
            return "Off"
        return "Controller preset" if rule["identity"].startswith("native:") else "Local preset"
    beat=e.heartbeat
    alive=bool(beat and 0<=(now-beat).total_seconds()<125)
    granted=approved(e,s) and s["authority"]
    total=sum(r["enabled"] for r in plan["rules"])
    connection=s.get("connection","Checking")
    if not granted:
        health="Paused" if not s["authority"] else "Authorization blocked"
    elif not alive:
        health="Worker heartbeat missing"
    elif s["pending"] or s.get("retryAt") or connection!="Connected":
        health="Action required" if connection=="Action required" else "Recovering"
    elif s.get("scheduleFault"):
        health="Missed action" if s.get("scheduleFault")==s.get("missed") else "Action required"
    else:
        health="Active" if total else "Idle"
    last=datetime.fromtimestamp(s["cursor"],UTC)
    expired=bool(s["manual"] and (now<last or (now-last).days>3 or next(events(plan,last,now),None)))
    manual=bool(granted and s["manual"] and not expired)
    pending=s["pending"]
    return dict(authorized=granted,health=health,enabled=total,windows=len(plan["rules"]),
                winner=dict(number=hit[1]+1,action=label(plan["rules"][hit[1]])) if hit else None,
                next=dict(time=upcoming["time"],action=label(upcoming)) if upcoming else None,
                override=manual,overrideUntil=upcoming["time"] if manual and upcoming else None,
                heartbeat=beat.isoformat() if beat else None,connection=connection,
                pending=("Scheduled" if pending.get("when") else "Interactive") if pending else None,
                recoveryReads=s.get("probeCount",0),retryAt=s.get("retryAt"))
