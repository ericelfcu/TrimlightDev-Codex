"""Single local authority. No transport is constructed on import."""
from contextlib import contextmanager, closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import threading
import time

from trimlight_edge import TransportFailure, ActivationError
import trimlight_library as lib
import trimlight_storage as storage
import trimlight_week as week
from .scheduling import ScheduleError, window, target_for
from trimlight_edge import state_hash

UTC = timezone.utc


def now():
    return datetime.now(UTC)


def boundary(day, clock, zone):
    """First fold only. Advance nonexistent wall times to the first valid minute."""
    local = datetime.combine(day, datetime.strptime(clock, "%H:%M").time())
    for _ in range(1441):
        value = local.replace(tzinfo=zone, fold=0).astimezone(UTC)
        if value.astimezone(zone).replace(tzinfo=None) == local:
            return value
        local += timedelta(minutes=1)
    raise ValueError("Invalid wall time")


def events(plan, start, end):
    zone = week.timezone(plan["zone"])
    day = start.astimezone(zone).date() - timedelta(days=3)
    changes = {}
    while day <= end.astimezone(zone).date() + timedelta(days=1):
        for i, rule in enumerate(plan["rules"]):
            if not rule["enabled"] or not week.applies(rule, day):
                continue
            a,b = window(plan, rule, day, zone)
            if a >= b:
                continue
            key = (rule.get("priority", 0), i, day)
            changes.setdefault(a, []).append((key, True))
            changes.setdefault(b, []).append((key, False))
        day += timedelta(days=1)
    active = set()
    for instant, updates in sorted(changes.items()):
        prior = max(active, default=None)
        for key, add in updates:
            (active.add if add else active.discard)(key)
        winner = max(active, default=None)
        if start < instant <= end and prior != winner:
            yield instant, plan["rules"][winner[1]] if winner else {"identity": "off"}


def safe(data):
    rows = data.get("daily")
    return (type(rows) is list and len(rows) == 2 and
            all(isinstance(x, dict) and type(x.get("id")) is int and x.get("enable") is False for x in rows)
            and {x["id"] for x in rows} == {0, 1} and data.get("calendar") == []
            and type(data.get("switchState")) is int and data["switchState"] in (0, 1)
            and type(data.get("effects")) is list)


def digest(data):
    return lib.revision([state_hash(data), data.get("calendar"), data.get("ports"),
                         data.get("colorOrder"), data.get("ic")])


def initial():
    return dict(revision=0, authority=False, pin=None, cursor=0, pending=None, held=None,
                plan=dict(zone="UTC", owner="native", rules=[]), users={}, owners={}, manual=None,
                record=None, review=None, baseline=None, history=[], simulated=None)


def pi_enabled(controller):
    return getattr(controller, "pi_scheduler", False) is True


def check_clock(controller):
    check = getattr(controller,"clock_ready",None)
    if pi_enabled(controller) and (not check or not check()):
        raise ScheduleError("Pi clock not synchronized. Check network time and review scheduling.")


def binding(s):
    fields=[s["pin"], s.get("approvedWiring"), s["plan"], s.get("hostApproval"), s.get("isolation")]
    if s.get("trial"):
        fields.append(["supervised",*(s["trial"][k] for k in ("start","stop","expires"))])
    return lib.revision(fields)


class Engine:
    def __init__(self, directory, controller, clock=now, pause=time.sleep):
        self.root = Path(directory).absolute()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = self.root / "household.sqlite"
        if (self.root.resolve() != self.root or self.path.is_symlink() or
                os.name != "nt" and (self.root.stat().st_uid != os.getuid() or self.root.stat().st_mode & 0o077)):
            raise PermissionError("Use a private data folder")
        self.controller, self.clock, self.pause = controller, clock, pause
        self.heartbeat=None
        self.trial_deadline=None
        self.lock = threading.RLock()
        with self.session() as s:
            from .production import approved
            # Legacy ACT failures and manual reconciliation dropped the run flag
            # but retained the bound grant. Explicit pause/release revokes it.
            if (not s["authority"] and approved(self,s) and
                    (s.get("pending") or s.get("review")) and not s.get("fallback")):
                s.update(authority=True)
                self.note(s,"Recovered previously approved schedule authority")
                self.save(s)
            self.running = s["authority"]
            if s.get("trial") and s["authority"]:
                message="Supervised test interrupted. Check lights. Automatic Off cancelled."
                s.update(authority=False,piApproval=None,scheduleFault=message,held=message)
                self.note(s,message)
                self.save(s)
            if s["authority"] and not (getattr(controller,"automation_allowed", False) or
                    pi_enabled(controller) and s.get("piApproval")==binding(s) and (s["review"] or approved(self,s))
                    and (s.get("piManaged") or s.get("isolation") and s.get("hostApproval")) and s["plan"]["owner"]=="dashboard"):
                s.update(authority=False,held="Physical automation is locked. No schedules will run.")
                self.note(s,s["held"])
                self.save(s)
            if s.get("nativeIntent"):
                s.update(authority=False,held="Unresolved native timer change. Review before recovery.")
                self.save(s)
            if s.get("pending"):
                s["authority"]=approved(self,s)
                if s["pending"].get("when") and s["pending"].get("target",{}).get("mode")==0:
                    s["scheduleFault"]="Scheduled Off interrupted. Check lights and reconcile."
                self.note(s, "Interrupted command. Review playback before continuing.")
                self.save(s)

    @contextmanager
    def session(self):
        with self.lock, storage.exclusive(self.path), closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("CREATE TABLE IF NOT EXISTS household(id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
            row = db.execute("SELECT body FROM household WHERE id=1").fetchone()
            s = json.loads(row[0]) if row else initial()
            self.db = db
            from .archives import upgrade
            upgrade(self,s)
            self.controller.selected = s["pin"]
            if hasattr(self.controller, "bind"):
                self.controller.bind(s, self.save)
            yield s

    def save(self, s, public=True):
        if not s["authority"]:
            s.pop("correction",None)
            s.pop("lateGuard",None)
        if not s["authority"] and s.get("trial"):
            s.update(trial=None,piApproval=None)
            self.trial_deadline=None
        if public:
            s["revision"] += 1
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO household VALUES(1,?)",
                            (json.dumps(s, allow_nan=False, separators=(",", ":")),))

        self.running = s["authority"]

    def note(self, s, message):
        s["history"] = [[self.clock().isoformat(), message]] + s["history"][:499]

    def review(self, s, automated=False, *, boundary_due=False):
        for delay in (0, 1, 3):
            if delay:
                self.pause(delay)
            try:
                row, data = self.controller.read()
                break
            except (OSError, TransportFailure):
                if delay == 3:
                    raise
        if automated and s.get("isolation"):
            from .native import isolated, guarded_hash
            if not isolated(s,data) or s.get("piApproval")!=binding(s):
                raise ScheduleError("Controller configuration or approval changed. Check lights.")
            # Accept an outside playback change only at an approved boundary.
            # Confirm stability and identity a second time before adopting it.
            row,second=self.review(s)
            if not isolated(s,second) or guarded_hash(second)!=guarded_hash(data):
                raise ScheduleError("Competing playback change. Check lights.")
            if s.get("trial"):
                from .native import local_date
                local_date(second,self.clock(),s["plan"]["zone"])
            if s["review"]!=digest(second):
                if not boundary_due:
                    raise ScheduleError("Playback changed. Review again before resuming.")
                self.note(s,"Stable external playback reviewed at scheduling boundary")
                s.update(review=digest(second),playback=self.current(second),activeIdentity=None)
            return row,second
        if automated and (not safe(data) or digest(data) != s["review"]):
            raise ScheduleError("Review the controller again. Playback changed or native timers are active.")
        return row, data

    def current(self, data):
        from .lighting import current
        return current(self, data)

    def approve(self, s):
        if s["authority"] or not (getattr(self.controller,"automation_allowed", False) or pi_enabled(self.controller)):
            raise ScheduleError("Already running or physical automation locked.")
        if s["pending"] or not s["record"] or not s["pin"] or s["plan"]["owner"] != "dashboard":
            raise ScheduleError("Set up and review the controller before resuming.")
        _, data = self.review(s, True)
        if pi_enabled(self.controller):
            from .platform import wiring
            from .archives import snapshot
            if not s.get("approvedWiring") or wiring(s,data)!=s["approvedWiring"] or not s.get("timerBackup"):
                raise ScheduleError("Save a timer backup and verify the approved wiring first.")
            check_clock(self.controller)
            snapshot(self,s,"before-automation")
            from . import native
            _,last=self.review(s,True)
            native.verify(self,s,last,native.expected_rules(s))
            if not s.get("piManaged") or native.stage(self,s)!="accepted":
                raise ScheduleError("Pi handoff not authorized.")
            s["piApproval"]=binding(s)
        s.update(authority=True, scheduleFault=None, held=None, manual=None, cursor=self.clock().timestamp())
        self.note(s, "Scheduling ownership accepted")
        self.save(s)

    def dispatch(self, s, target, native, row, data, when=None, identity=None, area_layer=None):
        from .platform import manual_state, wiring, ModeUnconfirmed
        physical = getattr(self.controller, "manual_only", False)
        primary = physical and s["authority"] and bool(s.get("isolation"))
        valid = manual_state if physical and (primary or not s["authority"]) else safe
        if physical and s["authority"] and (target["mode"]==2 or not pi_enabled(self.controller)
                or s.get("piApproval")!=binding(s)):
            raise ScheduleError("Pause Pi scheduling before returning to the native timer.")
        if physical and s["authority"]:
            from .native import fixed, isolated
            if primary:
                if not isolated(s,data):
                    raise ScheduleError("Native configuration drift. Review controller.")
            elif not s.get("piManaged") or fixed(data)!=s.get("nativeBaseline") or type(data.get("state")) is not int or data["state"]!=0:
                raise ScheduleError("Controller settings changed. Check native timers and ownership.")
        if physical and (not s["pin"] or
                         not s.get("approvedWiring") or wiring(s,data)!=s["approvedWiring"]):
            raise ScheduleError("Verify the selected live controller and wiring in Settings.")
        if not getattr(self.controller,"writable",True) or s["pending"] or digest(data) != s["review"] or not valid(data):
            raise ValueError("Review playback and native timers")
        if when:
            check_clock(self.controller)
        elif s["authority"] and s.get("automatic") and s.get("recalculate"):
            raise ScheduleError("A verified schedule transition is in progress. Refresh shortly.")
        stamp = self.clock().timestamp()
        if not when and s["authority"]:
            last = datetime.fromtimestamp(s["cursor"], UTC)
            current = datetime.fromtimestamp(stamp, UTC)
            if current-last > timedelta(days=2) or next(events(s["plan"],last,current),None):
                raise ScheduleError("A scheduled change is due. Refresh and check lighting before another command.")
        if when and (not (getattr(self.controller,"automation_allowed", False) or pi_enabled(self.controller)) or
                     not s["authority"] or not 0 <= stamp - when < 60):
            raise ValueError("Event expired")
        if when and next(events(s["plan"],datetime.fromtimestamp(when,UTC),
                                datetime.fromtimestamp(stamp,UTC)),None):
            raise ScheduleError("Schedule changed during verification. Check lights.")
        if stamp < s["cursor"]:
            raise ValueError("Clock moved backwards")
        # A partial adjustment retains the original pattern, even after deletion.
        from .lighting import personal_owner
        owner = None
        if physical and target["mode"]!=1:
            # Returning to Manual may redisplay the prior personal pattern.
            owner = personal_owner(s)
        if target["mode"] == 1:
            if s.get("private", {}).get(identity):
                owner = s["owners"][identity]
            elif not identity and not when:
                owner = personal_owner(s)
        from .production import begin, trace, approved
        if physical:
            if not when:
                begin(self,s,"Manual override" if s["authority"] else "Interactive action")
            trace(self,s,f'Mode {data["switchState"]} to {target["mode"]}')
        if physical and when and s.get("automatic") and target["mode"]==1:
            trace(self,s,"Scheduled saved effect" if native is not None else "Scheduled custom preview")
        s.update(probeAt=0,probeCount=0)
        correction=s.pop("correction",None)
        s["pending"] = dict(target=target, when=when, native=native, owner=owner, identity=identity,operation=s.get("operation"),
                            approved=s.get("piApproval") if s["authority"] else None)
        s["cursor"] = max(s["cursor"], stamp)
        if not when:
            s.update(manual=stamp,retryAt=None,attempts=0)
            if correction:
                trace(self,s,"Manual override cancelled scheduled correction")
            s.pop("lateGuard",None)
        self.note(s, "Dispatch intent " + ("scheduled" if when else "manual"))
        self.save(s)
        try:
            options = {"scheduled": True} if physical and when else {}
            if physical:
                options["log"]=lambda text:trace(self,s,text)
                if when:
                    def fresh():
                        current=self.clock().timestamp()
                        return (0<=current-when<60 and self.trial_valid(s,current)
                                and not next(events(s["plan"],datetime.fromtimestamp(when,UTC),
                                                    datetime.fromtimestamp(current,UTC)),None))
                    options["fresh"]=fresh
            if primary and when:
                options["isolated"]=True
                self.note(s,"Scheduled mode check "+str(data["switchState"])+" → "+str(target["mode"]))
            result = self.controller.apply(row, data, target, native, **options)
            actual = self.current(result)
            matched = actual == target
            if physical and target.get("effect")=="resume":
                matched = actual["mode"]==1
            if (not valid(result) or not matched or primary and not isolated(s,result)
                    or any(result.get(k) != data.get(k) for k in ("effects","ports","daily","calendar","ic","colorOrder"))):
                raise ValueError()
        except Exception as problem:
            s.update(authority=approved(self,s), held="Outcome uncertain. Inspect controller and reconcile before resuming.")
            if physical:
                s.update(review=None, playback=None, activeIdentity=None)
                if isinstance(problem, ActivationError):
                    s["held"]=str(problem)
                    if not problem.attempted:
                        s["pending"]=None
            if when and approved(self,s) and isinstance(problem,ModeUnconfirmed) and s["pending"]:
                from .native import guarded_hash
                s["held"]=str(problem).split(" No automatic retry.")[0]+" Automatic review pending."
                s["pending"].update(beforeMode=guarded_hash(data), prior=data["switchState"],
                                    acknowledged=True, corrections=correction["attempt"] if correction else 0)
                if target["mode"]==1:
                    s["pending"]["awaitManual"]=guarded_hash(dict(data,switchState=1))
            if when:
                s["scheduleFault"]=("Scheduled Off unconfirmed. Check the lights. " if target["mode"]==0 else "Scheduled playback unconfirmed. ")+s["held"]
            if physical:
                trace(self,s,s["held"] if isinstance(problem,ActivationError) else "Readback mismatch")
                s["connection"]="Action required"
                if s["pending"] and s.get("automatic") and when:
                    if isinstance(problem,ModeUnconfirmed) or (
                            isinstance(problem,ActivationError) and str(problem).startswith(("[ACT-02","[ACT-05","[ACT-06"))):
                        from .production import minute_after
                        s.update(connection="Recovering",probeAt=minute_after(self.clock()))
                        trace(self,s,f'Automatic review due {s["probeAt"]}')
                    else:
                        s["pending"]["requireReview"]=True
            else:
                self.note(s,s["held"])
            self.save(s)
            return False
        s["areaLayer"]=dict(area_layer,review=digest(result)) if area_layer else None
        s.update(pending=None, playbackOwner=owner, review=digest(result), playback=self.current(result),
                 activeIdentity=identity if target["mode"] == 1 else None)
        if s["authority"] and s.get("automatic"):
            s.update(scheduleFault=None,held=None)
        if when:
            s["manual"] = None
            if s.get("trial"):
                if target["mode"]==0:
                    s.update(authority=False,held="Supervised Off verified. Scheduling paused.")
                    self.note(s,s["held"])
                else:
                    s["trial"]["started"]=True
        label = {0:"Off", 2:"Native Timer"}.get(target["mode"],
                    "Manual mode" if target.get("effect")=="resume" else "effect")
        if physical:
            s["connection"]="Connected"
            trace(self,s,"Readback matched "+label)
        else:
            self.note(s, "Readback matched " + label)
        self.save(s)
        return True

    def reconcile(self, s):
        from .production import reviewed_match
        row,data=self.review(s)
        if not s["pending"] or digest(data) != s["review"]:
            raise ValueError("Review first")
        matched=reviewed_match(self,s,row,data)
        self.note(s, "Reviewed matching playback" if matched else "Administrator accepted different playback")
        if matched:
            s["playbackOwner"] = s["pending"].get("owner")
        from .production import approved
        keep=approved(self,s)
        s.update(pending=None, authority=keep, connection="Connected",scheduleFault=None,
                 activeIdentity=None, held=None if keep else "Scheduling paused. Review ownership.")
        self.save(s)

    def trial_valid(self,s,stamp):
        return not s.get("trial") or (self.trial_deadline is not None and
                time.monotonic()<self.trial_deadline and stamp<s["trial"]["expires"])

    def tick(self):
        with self.session() as s:
            self.heartbeat=self.clock()
            if (not s["authority"] or not getattr(self.controller, "writable", True)
                    or not (getattr(self.controller, "automation_allowed", False) or pi_enabled(self.controller))):
                return
            if s.get("automatic") and not s.get("trial") and pi_enabled(self.controller):
                from .production import run
                return run(self,s)
            if s["pending"]:
                return
            instant = self.clock()
            last = datetime.fromtimestamp(s["cursor"], UTC)
            if instant < last:
                s.update(authority=False, held="Clock moved backwards. Check time synchronization.")
                s["scheduleFault"]=s["held"]
                self.note(s,s["held"])
                self.save(s)
                return
            if instant == last:
                return
            due=[]
            try:
                if not self.trial_valid(s,instant.timestamp()):
                    raise ScheduleError("Supervised test expired. Off unconfirmed. Inspect lights.")
                if instant - last > timedelta(days=2):
                    raise ScheduleError("Long outage. Off may have been missed. Check lights before reapproval.")
                due = list(events(s["plan"], last, instant))
                if not due:
                    # The database includes the photo gallery. Avoid rewriting it
                    # every minute on SD storage. Re-scan idle time after restart.
                    checkpoint = timedelta(hours=6) if pi_enabled(self.controller) else timedelta(minutes=1)
                    if instant - last >= checkpoint:
                        s["cursor"] = instant.timestamp()
                        self.save(s, public=False)
                    return
                when, rule = due[-1]
                if len(due) > 1 or instant - when >= timedelta(minutes=1):
                    raise ScheduleError("Missed Off. Check lights and turn off manually if needed before reapproval."
                                        if rule["identity"]=="off" else "Stale events. Review lights and approve future events again.")
                trial=s.get("trial")
                if trial and (when.timestamp()!=trial["stop" if trial["started"] else "start"] or
                              (rule["identity"]=="off")!=trial["started"]):
                    raise ScheduleError("Unexpected supervised boundary. Verify lights manually.")
                row, data = self.review(s, True, boundary_due=True)
                from .platform import Simulator
                target, native = target_for(s, rule, data, isinstance(self.controller, Simulator))
                name = rule.get("name") or next((n for n, key in s["record"]["identities"].items()
                                                 if key == rule["identity"]), rule["identity"][:12])
                self.note(s, "Due " + name + " " + when.isoformat())
                self.dispatch(s, target, native, row, data, when.timestamp(), rule["identity"])
            except Exception as exc:
                message = str(exc) if isinstance(exc, ScheduleError) else "Missed boundary, failed read or changed ownership. Check lights and timers."
                if any(rule["identity"]=="off" for _,rule in due) and "Missed Off" not in message:
                    message="Scheduled Off unconfirmed. Check lights and turn off manually if needed. "+message
                s.update(authority=False, held=message,scheduleFault=message)
                self.note(s, s["held"])
                self.save(s)
