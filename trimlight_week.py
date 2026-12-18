"""Weekly wall-clock calculations shared by preview and the authorized worker."""
from datetime import datetime, timedelta, timezone as utc_zone
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import trimlight_library as lib
from trimlight_library import require as check
from trimlight_simulator import bounded


def minutes(value):
    check(isinstance(value, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value, re.ASCII),
          "Use 24-hour HH:MM times.")
    return int(value[:2]) * 60 + int(value[3:])


def timezone(name):
    # Limit lookups to IANA names. Never allow relative paths or arbitrary files.
    check(isinstance(name, str) and len(name) <= 64 and re.fullmatch(r"[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*", name),
          "Invalid IANA time zone.")
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        raise lib.LibraryError("Unknown time zone. Install tzdata or correct the IANA name.") from None


def occurrences(rule):
    start, end = minutes(rule["start"]), minutes(rule["end"])
    length = (end-start) % 1440
    check(length > 0, "Start and end must differ.")
    for day in rule["days"]:
        yield bounded(day, 6)*1440 + start, length


def applies(rule, day):
    if day.weekday() not in rule["days"]:
        return False
    value = day.isoformat()
    first, last = rule.get("first",""), rule.get("last","")
    if rule.get("annual"):
        first, last, value = first[5:], last[5:], value[5:]
        if first > last:
            return value >= first or value <= last
    return (not first or first <= value) and (not last or value <= last)


def validate(plan):
    check(isinstance(plan, dict) and set(plan) == {"zone","owner","rules"}, "Invalid plan.")
    check(plan["owner"] in ("native","dashboard"), "Select a schedule owner.")
    timezone(plan["zone"])
    rules = plan["rules"]
    check(isinstance(rules, list) and len(rules) <= 32, "Use up to 32 windows.")
    required = {"days","start","end","identity","enabled"}
    optional = {"priority","first","last","annual","brightness"}
    occupied = []
    for rule in rules:
        check(isinstance(rule, dict) and required <= rule.keys() <= required | optional
              and type(rule["enabled"]) is bool and isinstance(rule["identity"], str)
              and re.fullmatch(r"[0-9a-f]{32}|off|native:[0-9]{1,3}:[0-9a-f]{64}",rule["identity"]),
              "Invalid schedule action.")
        priority = rule.get("priority",0)
        check(type(priority) is int and 0 <= priority <= 99, "Priority must be 0–99.")
        if "brightness" in rule:
            check(type(rule["brightness"]) is int and 0 <= rule["brightness"] <= 255
                  and ":" not in rule["identity"] and rule["identity"] != "off",
                  "Use a local preset to override brightness (0–255).")
        first, last = rule.get("first",""), rule.get("last","")
        for value in (first,last):
            check(isinstance(value,str), "Invalid calendar date.")
            if value:
                try:
                    check(re.fullmatch("20[0-9]{2}-[0-9]{2}-[0-9]{2}",value),"Choose dates in 2000–2099.")
                    datetime.fromisoformat(value)
                except ValueError:
                    raise lib.LibraryError("Invalid calendar date.") from None
        annual = rule.get("annual",False)
        check(type(annual) is bool and (bool(first and last) if annual else
              not first or not last or first <= last), "Review start and end dates. Annual windows need both.")
        days = rule["days"]
        check(isinstance(days,list) and 1 <= len(days) <= 7 and all(type(d) is int and 0<=d<=6 for d in days)
              and len(set(days)) == len(days), "Choose distinct weekdays.")
        # Conservative tie check, including Sunday into Monday. A different
        # priority resolves even potential conflicts across calendar ranges.
        for start, length in occurrences(rule):
            if rule["enabled"]:
                for other, offset, duration in occupied:
                    if priority != other.get("priority",0):
                        continue
                    if (start-offset)%10080 < duration or (offset-start)%10080 < length:
                        check(not conflicts(rule,other),
                              "Enabled schedule windows overlap. Choose different priorities.")
                occupied.append((rule,start,length))
    return plan


def conflicts(a,b):
    if a.get("annual") or b.get("annual"):
        return True
    for left,right in ((a,b),(b,a)):
        if left.get("last") and right.get("first"):
            end = datetime.fromisoformat(left["last"]+"T"+left["end"])
            if left["end"] < left["start"]:
                end += timedelta(days=1)
            if end <= datetime.fromisoformat(right["first"]+"T"+right["start"]):
                return False
    return True


def active(plan, now):
    local = now.astimezone(timezone(plan["zone"]))
    minute = local.hour*60 + local.minute
    result, best = None, -1
    for index,rule in enumerate(plan["rules"]):
        if not rule["enabled"] or rule.get("priority",0) <= best:
            continue
        start, end = minutes(rule["start"]), minutes(rule["end"])
        elapsed = (minute-start) % 1440
        if elapsed < (end-start) % 1440:
            day = (local-timedelta(minutes=elapsed)).date()
            if applies(rule,day):
                result, best = (index,day.isoformat()), rule.get("priority",0)
    return result


def changes(plan, now, steps):
    """Walk real UTC minutes, including both folds. Cache only one local day."""
    rules = sorted(enumerate(plan["rules"]),key=lambda item:item[1].get("priority",0))
    if not any(r["enabled"] for _,r in rules):
        return
    zone = timezone(plan["zone"])
    cursor = now.replace(second=0,microsecond=0)
    day = None
    for step in range(steps):
        local = cursor.astimezone(zone)
        if day != local.date():
            day = local.date()
            slots = [None]*1440
            for i,r in rules:
                if not r["enabled"]:
                    continue
                start, end = minutes(r["start"]), minutes(r["end"])
                if end < start and applies(r,day-timedelta(days=1)):
                    slots[:end] = [i]*end
                if applies(r,day):
                    stop = end if end > start else 1440
                    slots[start:stop] = [i]*(stop-start)
        index = slots[local.hour*60+local.minute]
        if not step or index != previous:
            yield dict(time=local.isoformat(timespec="minutes"), abbreviation=local.tzname(),
                       identity=plan["rules"][index]["identity"] if index is not None else None)
        previous = index
        cursor += timedelta(minutes=1)


def next_change(plan, now):
    utc = now.astimezone(utc_zone.utc)
    events = changes(plan,utc,8*1440+1)
    next(events,None)
    event = next(events,None)
    if event or not any(r["enabled"] and (r.get("first") or r.get("last")) for r in plan["rules"]):
        return event
    # Skip whole empty days between now and a distant holiday.
    zone = timezone(plan["zone"])
    day = utc.astimezone(zone).date()+timedelta(days=8)
    for _ in range(1462):
        if any(r["enabled"] and applies(r,day) for r in plan["rules"]):
            start = datetime.combine(day,datetime.min.time(),zone).astimezone(utc_zone.utc)
            events = changes(plan,start-timedelta(minutes=1),26*60)
            next(events,None)
            event = next(events,None)
            if event and datetime.fromisoformat(event["time"]) > utc:
                return event
        day += timedelta(days=1)
    return None


def forecast(plan, date, identities):
    validate(plan)
    check(all(not r["enabled"] or r["identity"] == "off" or r["identity"].startswith("native:") or r["identity"] in identities for r in plan["rules"]),
          "Select a current preset for each enabled window.")
    check(isinstance(date,str) and re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}",date),
          "Use a starting date from 2000 through 2099.")
    zone=timezone(plan["zone"])
    start=datetime.strptime(date,"%Y-%m-%d").replace(tzinfo=zone)
    stop=start+timedelta(days=8)
    utc=start.astimezone(utc_zone.utc)
    steps=int((stop.astimezone(utc_zone.utc)-utc).total_seconds()/60)
    events=list(changes(plan,utc,steps))
    boundary=stop.astimezone(utc_zone.utc)
    for event in reversed(events):
        instant=datetime.fromisoformat(event["time"])
        event["minutes"]=int((boundary-instant).total_seconds()/60)
        boundary=instant
    return events
