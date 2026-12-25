"""Validate, forecast and administer effective schedule boundaries.

The calendar, browser forecast and worker use the same UTC event stream.
Live scheduling requires explicit approval on the managed Pi.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
import math

from flask import abort

import trimlight_library as lib
import trimlight_week as week
from trimlight_companion import scheduled_target
from trimlight_edge import EdgeError

UTC = timezone.utc
EXTRA = {"name", "startSolar", "endSolar", "startOffset", "endOffset"}


class ScheduleError(ValueError):
    """Only static guidance is emitted to the API."""


def require(ok, message):
    if not ok:
        raise ScheduleError(message)


def validate(plan):
    require(type(plan) is dict and isinstance(plan.get("rules"), list)
            and len(plan["rules"]) <= 32, "Use up to 32 schedule windows.")
    loc = plan.get("location")
    if "location" in plan:
        require(type(loc) is dict and set(loc) == {"latitude", "longitude"} and
                all(type(loc[k]) in (float, int) and -limit <= loc[k] <= limit
                    for k, limit in (("latitude",60),("longitude",180))),
                "Enter latitude from −60 to 60 and longitude from −180 to 180.")
    basic = {k:v for k,v in plan.items() if k != "location"}
    basic["rules"] = []
    for rule in plan["rules"]:
        require(isinstance(rule, dict), "Choose a schedule.")
        if "name" in rule and rule["name"] != "":
            require(isinstance(rule["name"], str) and rule["name"].strip()
                    and rule["name"].isprintable() and len(rule["name"]) <= 64,
                    "Use a short schedule name (1–64 printable characters).")
        parsed = {k:v for k,v in rule.items() if k not in EXTRA}
        for side in ("start", "end"):
            event = rule.get(side+"Solar")
            amount = rule.get(side+"Offset", 0)
            require(type(amount) is int and -180 <= amount <= 180,
                    "Set a solar offset from −180 to 180 minutes.")
            if side+"Solar" in rule:
                require(loc and event in ("sunrise","sunset"),
                        "Choose sunrise or sunset and specify the household location.")
            else:
                require(amount == 0, "Offsets apply only to sunrise and sunset.")
        if rule.get("startSolar") or rule.get("endSolar"):
            require((rule.get("startSolar"),rule.get("startOffset",0)) !=
                    (rule.get("endSolar"),rule.get("endOffset",0)),
                    "Choose different start and end events.")
            # Variable daylight times can overlap on a future date. Require a
            # distinct priority rather than predicting safety from one week.
            if rule.get("enabled"):
                require(all(other is rule or not other.get("enabled")
                            or other.get("priority",0) != rule.get("priority",0)
                            for other in plan["rules"] if isinstance(other, dict)),
                        "Use a distinct priority for each enabled sunrise or sunset window.")
            week.minutes(parsed.get("start"))
            week.minutes(parsed.get("end"))
            parsed.update(start="00:00",end="00:01")
        basic["rules"].append(parsed)
    week.validate(basic)
    return plan


@lru_cache(maxsize=4096)
def solar(day, kind, zone, lat, lon):
    """NOAA fractional-year approximation, standard refraction, nearest minute."""
    gamma = 2*math.pi*(day.timetuple().tm_yday-1)/day.replace(month=12,day=31).timetuple().tm_yday
    c,s = math.cos,math.sin
    eq = 229.18*(0.000075+0.001868*c(gamma)-0.032077*s(gamma)
                 -0.014615*c(2*gamma)-0.040849*s(2*gamma))
    dec = (0.006918-0.399912*c(gamma)+0.070257*s(gamma)
           -0.006758*c(2*gamma)+0.000907*s(2*gamma)
           -0.002697*c(3*gamma)+0.00148*s(3*gamma))
    phi = math.radians(lat)
    ha = math.degrees(math.acos((c(math.radians(90.833))-s(phi)*s(dec))/(c(phi)*c(dec))))
    minutes = round(720-4*lon-eq+(-4 if kind=="sunrise" else 4)*ha)
    instant = datetime(day.year,day.month,day.day,tzinfo=UTC)+timedelta(minutes=minutes)
    return instant + (day-instant.astimezone(zone).date())


def point(plan, rule, side, day, zone):
    if rule.get(side+"Solar"):
        loc = plan["location"]
        instant = solar(day,rule[side+"Solar"],zone,loc["latitude"],loc["longitude"])
        return instant + timedelta(minutes=rule.get(side+"Offset",0))
    from .engine import boundary
    return boundary(day,rule[side],zone)


def window(plan, rule, day, zone):
    a = point(plan, rule, "start", day, zone)
    b = point(plan, rule, "end", day, zone)
    solar_rule = rule.get("startSolar") or rule.get("endSolar")
    if (solar_rule and b < a) or (not solar_rule and rule["end"] < rule["start"]):
        b = point(plan,rule,"end",day+timedelta(days=1),zone)
    return a,b


def winner(plan, instant):
    zone = week.timezone(plan["zone"])
    today = instant.astimezone(zone).date()
    hits = []
    for offset in range(-3,2):
        day = today + timedelta(days=offset)
        for i,r in enumerate(plan["rules"]):
            if r["enabled"] and week.applies(r, day):
                a,b = window(plan,r,day,zone)
                if a <= instant < b:
                    hits.append((r.get("priority",0),i,day))
    return max(hits,default=None)


def target_for(s,rule,data,practice):
    identity = rule["identity"]
    require(not s.get("private",{}).get(identity),
            "Share this preset before scheduling it, or choose a different shared preset.")
    if s.get("simulationOnly",{}).get(identity):
        require(practice,"This preset is simulation only. Choose a compatible preset.")
    if practice and identity != "off" and not identity.startswith("native:"):
        from .designer import practice_target
        target = practice_target(s, identity)
        if "brightness" in rule:
            target["effect"]["brightness"] = rule["brightness"]
        return target, None
    return scheduled_target(s["record"],rule,data)


def preflight(plan,s,practice):
    try:
        validate(plan)
        for rule in plan["rules"]:
            identity = rule["identity"]
            require(not s.get("private",{}).get(identity),
                    "Share a personal preset before scheduling it.")
            if rule["enabled"]:
                target_for(s,rule,dict(effects=s.get("nativeRaw") or []),practice)
    except ScheduleError:
        raise
    except lib.LibraryError as exc:
        raise ScheduleError(str(exc)) from None
    except (EdgeError,ValueError,TypeError,KeyError,IndexError):
        raise ScheduleError("Check times, weekdays and the selected preset. Re-select missing or unsupported designs.") from None


@lru_cache(maxsize=32)
def forecast(plan_text, minute):
    from .engine import events
    plan=json.loads(plan_text)
    start=datetime.fromtimestamp(minute*60,UTC)
    week_end=start+timedelta(days=7)
    zone=week.timezone(plan["zone"])
    changes=[]
    for when,rule in events(plan,start,start+timedelta(days=370)):
        if when > week_end and changes:
            break
        changes.append(dict(time=when.astimezone(zone).isoformat(),identity=rule["identity"],
                            name=rule.get("name",""),event="Off" if rule["identity"]=="off" else "Start"))
    return (changes[0] if changes else None,
            [c for c in changes if datetime.fromisoformat(c["time"]) <= week_end])


def week_windows(plan, instant):
    """Nominal windows by actual household start date, before priority resolution."""
    zone=week.timezone(plan["zone"])
    today=instant.astimezone(zone).date()
    rows=[]
    # Offsets may shift a start onto the previous or following local date.
    for delta in range(-1,8):
        day=today+timedelta(days=delta)
        for i,rule in enumerate(plan["rules"]):
            if not rule["enabled"] or not week.applies(rule,day):
                continue
            start,end=window(plan,rule,day,zone)
            local=start.astimezone(zone)
            if 0 <= (local.date()-today).days < 7:
                rows.append(dict(index=i,start=local.isoformat(),end=end.astimezone(zone).isoformat(),
                                 skipped=end<=start))
    return sorted(rows,key=lambda r:r["start"])


def info(e,s,mode):
    plan=s["plan"]
    instant=e.clock()
    next_action,week_events=forecast(json.dumps(plan),int(instant.timestamp()//60))
    status = "Running" if s["authority"] else "Paused"
    if not any(r["enabled"] for r in plan["rules"]):
        status+=" · No enabled schedules"
    pi=mode=="control" and getattr(e.controller,"pi_scheduler",False) is True
    if pi:
        native="Both daily rules must be disabled, calendar empty and mode Manual or Off. The automatic worker never edits native rules."
    elif mode=="practice":
        native="Practice only. Real controller timers are untouched."
    elif s.get("conflict"):
        native="Native timer, calendar or incomplete state detected. Automation blocked."
    else:
        native="Physical automation unavailable. Native rules stay on the controller."
    hit=winner(plan,instant) if s["authority"] else None
    return dict(piScheduler=pi,timerBackup=bool(s.get("nativeChecksum")),
                activeWindow=plan["rules"][hit[1]].get("name") if hit else None,
                currentRule=plan["rules"][hit[1]]["identity"] if hit else "off",
                plan=plan,next=next_action,weekEvents=week_events,weekWindows=week_windows(plan,instant),nativeStatus=native,
                scheduleNow=instant.astimezone(week.timezone(plan["zone"])).isoformat(),
                automationStatus=status)


def command(e,s,b,user,mode):
    from .engine import events, binding, pi_enabled
    from . import native
    pi=mode=="control" and pi_enabled(e.controller)
    op=b["op"]
    if not s["users"][user]["admin"] and op!="toggle":
        abort(403)
    practice=mode=="practice"
    from . import production
    automatic=pi and s.get("automatic") and s["authority"] and not s.get("trial")
    if op=="pause":
        s.update(authority=False,piApproval=None,awaitManual=None,retryAt=None,fallback=None,recalculate=False,held="Automation paused. Scheduled Off will not run.")
        e.note(s,user+" paused automation")
        return e.save(s)
    if op=="reconcile":
        if b.get("confirm") is not True:
            abort(403)
        return e.reconcile(s)
    require(not s["pending"],"Review and reconcile the interrupted command first.")
    if op=="timerBackup":
        if not pi or s["authority"] or b.get("confirm") is not True:
            abort(403)
        from .lighting import manual_read
        _,data=manual_read(e,s)
        native.capture(e,s,data)
        e.note(s,"Verified timer backup "+s["timerBackup"])
        return e.save(s)
    if op=="resumeNow":
        if not pi or not s["authority"] or b.get("confirm") is not True:
            abort(403)
        row,data=e.review(s,True)
        now=e.clock()
        last=datetime.fromtimestamp(s["cursor"],UTC)
        require(0 <= (now-last).total_seconds() <= 172800 and not list(events(s["plan"],last,now)),
                "An event may be due. Refresh first.")
        hit=winner(s["plan"],now)
        rule=s["plan"]["rules"][hit[1]] if hit else {"identity":"off"}
        require(b.get("identity")==rule["identity"],"Schedule changed. Refresh first.")
        target,reference=target_for(s,rule,data,False)
        e.note(s,user+" resumed current schedule")
        return e.dispatch(s,target,reference,row,data,now.timestamp(),rule["identity"])
    if op=="approve":
        if not (practice or pi and b.get("handoff")=="PI OWNS LIGHTS") or b.get("confirm") is not True:
            abort(403)
        require(not s["authority"],"Automation is already running.")
        require(any(r["enabled"] for r in s["plan"]["rules"]),"Enable at least one schedule before resuming.")
        preflight(s["plan"],s,practice)
        # V1 migrated plans can say 'native'. Only explicit approval changes
        # application ownership. No native timer command is ever issued.
        s["plan"]["owner"]="dashboard"
        if pi:
            native.approve(e,s)
        e.note(s,user+" approved "+("Pi" if pi else "practice")+" automation")
        return e.approve(s)
    if op=="validatePlan":
        try:
            preflight(b["plan"],s,practice)
        except ScheduleError as exc:
            return dict(valid=False,error=str(exc))
        return dict(valid=True)
    if op=="toggle":
        i=b["index"]
        require(type(i) is int and 0<=i<len(s["plan"]["rules"]) and type(b["enabled"]) is bool,
                "Select an existing schedule to enable or disable.")
        plan=deepcopy(s["plan"])
        rule=plan["rules"][i]
        was=rule["enabled"]
        rule["enabled"]=b["enabled"]
        if s["authority"] and not automatic:
            instant=e.clock()
            last=datetime.fromtimestamp(s["cursor"],UTC)
            require(0 <= (instant-last).total_seconds() <= (172800 if pi else 120) and not list(events(s["plan"],last,instant)),
                    "An event is due or overdue. Refresh and review before toggling.")
            require(winner(plan,instant)==winner(s["plan"],instant),
                    "This would change an active window. Wait until it ends or ask an administrator to pause.")
        name=rule.get("name") or f"Window {i+1}"
        message=f"{user} · {name} · {'enabled' if was else 'disabled'} → {'enabled' if b['enabled'] else 'disabled'}"
    else:
        require(op=="plan" and (not s["authority"] or automatic),"Pause automation before editing schedules.")
        plan=b["plan"]
        message=user+" saved schedule definitions"
    preflight(plan,s,practice)
    if automatic:
        e.note(s,message)
        return production.update(e,s,plan)
    if pi and op=="plan" and b.get("automatic") is True:
        return production.adopt(e,s,user,plan)
    s["plan"]=plan
    if pi and s["authority"]:
        require(any(r["enabled"] for r in plan["rules"]),"Ask an administrator to pause before disabling the last window.")
        # The prior plan has been scanned up to this instant. Never backfill
        # a newly enabled rule from the previous idle checkpoint.
        s["cursor"]=instant.timestamp()
        s["piApproval"]=binding(s)
    e.note(s,message)
    e.save(s)
