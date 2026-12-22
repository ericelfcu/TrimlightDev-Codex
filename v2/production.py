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
    if changed:
        s.pop("correction",None)
        s.pop("lateGuard",None)
    s.update(plan=plan,cursor=now.timestamp())
    s["piApproval"]=binding(s)
    for key in ("correction","lateGuard"):
        if s.get(key):
            s[key]["grant"]=s["piApproval"]
    begin(e,s,"Active schedule revised" if changed else "Schedule saved")
    if changed:
        s.update(recalculate=True,manual=None)
    e.save(s)
    if changed:
        run(e,s)


def schedule_retry(e,s,reason):
    n=s.get("attempts",0)+1
    now=e.clock()
    due=minute_after(now)+min(240,60*(2**min(n-1,3)-1))
    s.update(attempts=n,retrySince=now.timestamp(),retryAt=due,
             connection="Temporarily unavailable" if n==1 else "Reconnecting")
    trace(e,s,reason+f" · next check {due}")
    e.save(s)


def stop(e,s,reason):
    message=reason+". Check lights and review in Settings."
    s.pop("correction",None)
    s.pop("lateGuard",None)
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
    event=None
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
        repair=s.get("correction")
        watch=s.get("lateGuard")
        if event:
            if repair:
                trace(e,s,"Window changed · abandoned obsolete correction")
            s.pop("correction",None)
            s.pop("lateGuard",None)
        elif repair or watch:
            task=repair or watch
            if s["manual"] or task["grant"]!=binding(s):
                return stop(e,s,"Recovery authorization changed")
            if now.timestamp()<task["due"]:
                return
            begin(e,s,"Corrective review" if repair else "Late mode check")
        elif not s.get("recalculate") and not s.get("retryAt"):
            if (now-last).total_seconds()>=21600:
                s.update(cursor=now.timestamp())
                e.save(s,public=False)
            return
        if event and not s.get("retryAt") and not s.get("recalculate"):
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
        trace(e,s,f'Automatic review · mode {data["switchState"]} · desired {action}')
        crossed=next(events(s["plan"],now,stamp),None)
        if crossed:
            s.pop("correction",None)
            s.pop("lateGuard",None)
        guard=None
        if event or crossed:
            guard=(s["pending"] or {}).get("awaitManual") or (repair or {}).get("expected")
            s["awaitManual"]=None
        elif repair:
            if guarded_hash(data) not in (repair["before"],repair["expected"]) and not (
                    action=="Off" and data["switchState"]==0):
                return stop(e,s,"Playback changed before correction")
            trace(e,s,f'Correction {repair["attempt"]} of {len(BACKOFF)} · desired {action}')
        elif watch:
            if data["switchState"]==0:
                watch["remaining"]-=1
                if not watch["remaining"]:
                    s.pop("lateGuard",None)
                else:
                    watch["due"]=minute_after(stamp)
                s.update(connection="Connected",retryAt=None,attempts=0)
                trace(e,s,"Off still verified")
                return e.save(s)
            if action!="Off" or guarded_hash(data)!=watch["expected"]:
                return stop(e,s,"Unexpected playback after Off")
            s.pop("lateGuard",None)
            trace(e,s,"Delayed Manual detected · current winner Off")
        if s["pending"]:
            p=s["pending"]
            # Only adopt a new boundary with fresh stable evidence. Never
            # replay a possibly sent effect to resolve an ambiguous intent.
            if p.get("approved")!=binding(s) or (
                    p.get("requireReview") and action!="Off") or (
                    (p["target"]["mode"]==0)==(action=="Off") and e.current(data)!=p["target"]
                    and not (p.get("acknowledged") and guarded_hash(data) in
                             (p["beforeMode"],p.get("awaitManual")))):
                return stop(e,s,"Blocked scheduled "+action+" · previous command unresolved")
            trace(e,s,"Previous intent superseded at a new verified boundary")
            s.update(pending=None,awaitManual=None)
        if s.get("awaitManual") and guarded_hash(data)!=s["awaitManual"]:
            return stop(e,s,"Playback changed during recovery")
        target,ref=target_for(s,rule,data,False)
        s.update(recalculate=False,awaitManual=None,attempts=0,retryAt=None,connection="Connected",scheduleFault=None,held=None)
        if e.current(data)==target:
            s.pop("correction",None)
            if guard and not target["mode"]:
                s["lateGuard"]=dict(expected=guard,grant=binding(s),remaining=3,due=minute_after(stamp))
                trace(e,s,"Off verified · watching for delayed Manual")
            s.update(cursor=stamp.timestamp(),manual=None,areaLayer=None,playbackOwner=None,
                     activeIdentity=rule["identity"] if target["mode"] else None)
            trace(e,s,"Readback already matches current schedule")
            return e.save(s)
        trace(e,s,"Current winner · "+("Off" if not target["mode"] else "preset"))
        e.dispatch(s,target,ref,row,data,stamp.timestamp(),rule["identity"])
    except Exception as exc:
        if transient(exc) and (not s["pending"] or event):
            return schedule_retry(e,s,classify(exc))
        stop(e,s,"Blocked scheduled "+action+" · "+classify(exc))


# Minutes after each accepted, unconfirmed absolute mode update. Each fresh
# corrective command must independently earn its own budget.
BACKOFF=(2,5,15)


def minute_after(now):
    return (int(now.timestamp()//60)+1)*60


def reviewed_match(e,s,row,data):
    """Same refresh and target comparison as admin Review + Reconcile.
    Only the administrator may accept arbitrary differing playback.
    """
    from .web import cache_review
    target=s["pending"]["target"]
    cache_review(e,s,row,data)
    actual=s["playback"]
    return actual==target or (target.get("effect")=="resume" and actual["mode"]==1)


def reconcile(e,s):
    """Read only. A separate worker tick decides whether a write is safe."""
    p=s["pending"]
    if not p or p.get("requireReview") or not available(e,s) or not s.get("isolation"):
        return False
    _,first=e.review(s)
    row,data=e.review(s)
    current=guarded_hash(data)
    if not isolated(s,data) or guarded_hash(first)!=current:
        p["requireReview"]=True
        trace(e,s,"Automatic review blocked · configuration or playback conflict")
        return False
    now=e.clock()
    resume=bool(s["authority"] and approved(e,s) and p.get("approved")==binding(s))
    trace(e,s,f'Automatic review · prior {p.get("prior","unknown")} · current {data["switchState"]} · intended {p["target"]["mode"]}')
    if p.get("awaitManual") and current not in (p["beforeMode"],p["awaitManual"]):
        p["requireReview"]=True
        trace(e,s,"Unexpected playback during mode recovery")
        return False
    if reviewed_match(e,s,row,data):
        s.update(activeIdentity=p.get("identity"),playbackOwner=p.get("owner"),areaLayer=None)
        trace(e,s,"Confirmed prior intent by two matching reads")
    elif resume and p.get("awaitManual")==current:
        s.update(recalculate=True,awaitManual=current)
        trace(e,s,"Delayed Manual verified · no effect previously dispatched")
    elif resume and p.get("acknowledged") and p.get("beforeMode")==current:
        # Separate worker cycles, not consecutive requests or a rapid reboot.
        if "firstStable" not in p:
            p["firstStable"]=now.timestamp()
        if now.timestamp()-p["firstStable"]<30 or now.timestamp()-p["when"]<60:
            trace(e,s,"Unchanged prior mode · awaiting independent review")
            return False
        attempt=p["corrections"]
        s.update(pending=None,manual=None,held=None,connection="Connected",scheduleFault=None)
        if attempt>=len(BACKOFF):
            msg="Scheduled "+("Off" if not p["target"]["mode"] else "activation")+" unconfirmed after corrections. Check lights."
            s.update(connection="Action required",scheduleFault=msg,held=msg)
            trace(e,s,msg)
            return True
        due=(int(p["when"]//60)+BACKOFF[attempt])*60
        s["correction"]=dict(before=current,expected=p.get("awaitManual"),
                             grant=binding(s),due=due,attempt=attempt+1)
        trace(e,s,f'Reconciled unchanged prior mode · correction {attempt+1} due {int(due)}')
        return True
    else:
        if p.get("beforeMode") and current!=p["beforeMode"]:
            p["requireReview"]=True
            trace(e,s,"Recovery blocked · unexpected playback")
        return False
    s.update(pending=None,held=None,scheduleFault=None,connection="Connected",
             manual=None if p.get("when") else s.get("manual"))
    return True


def maintain(e,startup=False):
    """Startup and outage probes are read-only, including crash reconciliation."""
    with e.session() as s:
        if not available(e,s) or s.get("retryAt") and s["authority"] and not s["pending"]:
            return
        if not startup and not s["pending"] and s.get("connection") not in ("Reconnecting","Temporarily unavailable"):
            return
        if s.get("probeAt",0)>e.clock().timestamp() and not startup and s.get("probeCount",0):
            return
        if s["pending"] and (s["pending"].get("requireReview") or
                s["pending"].get("when") and not s["authority"]):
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
                blocked=s["pending"].get("requireReview") or (
                    s.get("probeCount",0)>=3 and not s["pending"].get("acknowledged"))
                s["connection"]="Action required" if blocked else "Recovering"
                trace(e,s,"Pending intent could not be confirmed")
                due=minute_after(e.clock())+(240 if blocked else 0)
                s.update(probeCount=s.get("probeCount",0)+1,probeAt=due)
                if s["pending"].get("requireReview"):
                    trace(e,s,"Review required")
                else:
                    trace(e,s,f'Next read-only review {due}')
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
                trace(e,s,classify(exc)+f' · next probe {int(s["probeAt"])}')
            else:
                if s["pending"]:
                    s["pending"]["requireReview"]=True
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
    elif connection in ("Reconnecting","Temporarily unavailable"):
        health="Controller unavailable"
    elif s.get("correction"):
        health="Scheduled action delayed"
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
    due=s.get("retryAt") or (s.get("correction") or s.get("lateGuard") or {}).get("due")
    if not due and (connection=="Reconnecting" or pending and not pending.get("requireReview")):
        due=s.get("probeAt") or None
    return dict(authorized=granted,health=health,enabled=total,windows=len(plan["rules"]),
                winner=dict(number=hit[1]+1,action=label(plan["rules"][hit[1]])) if hit else None,
                next=dict(time=upcoming["time"],action=label(upcoming)) if upcoming else None,
                override=manual,overrideUntil=upcoming["time"] if manual and upcoming else None,
                heartbeat=beat.isoformat() if beat else None,connection=connection,
                pending=("Scheduled" if pending.get("when") else "Interactive") if pending else None,
                desired=label(plan["rules"][hit[1]]) if granted and hit else "Off" if granted and total else None,
                previousMode=pending.get("prior") if pending else None,
                currentMode=(s.get("playback") or {}).get("mode"),
                correction=(s.get("correction") or {}).get("attempt"),
                workerAlive=alive,recoveryReads=s.get("probeCount",0),
                retryAt=due)
