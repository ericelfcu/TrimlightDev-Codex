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


def validate(plan):
    check(isinstance(plan, dict) and set(plan) == {"zone","owner","rules"}, "Invalid plan.")
    check(plan["owner"] in ("native","dashboard"), "Select a schedule owner.")
    timezone(plan["zone"])
    rules = plan["rules"]
    check(isinstance(rules, list) and len(rules) <= 32, "Use up to 32 weekly rules.")
    occupied = set()
    for rule in rules:
        check(isinstance(rule, dict) and set(rule) == {"days","start","end","identity","enabled"}
              and type(rule["enabled"]) is bool and isinstance(rule["identity"], str)
              and re.fullmatch("[0-9a-f]{32}", rule["identity"]), "Invalid weekly rule.")
        days = rule["days"]
        check(isinstance(days, list) and 1 <= len(days) <= 7 and all(type(d) is int for d in days)
              and len(set(days)) == len(days), "Choose distinct weekdays.")
        for start, length in occurrences(rule):
            if rule["enabled"]:
                for minute in range(start, start+length):
                    key = minute % 10080
                    check(key not in occupied, "Enabled schedule windows overlap.")
                    occupied.add(key)
    return plan


def active(plan, now):
    local = now.astimezone(timezone(plan["zone"]))
    minute = local.weekday()*1440 + local.hour*60 + local.minute
    for i, rule in enumerate(plan["rules"]):
        if rule["enabled"]:
            for start, length in occurrences(rule):
                elapsed = (minute-start) % 10080
                if elapsed < length:
                    return i, (local - timedelta(minutes=elapsed)).date().isoformat()
    return None


def changes(plan, now, steps):
    """Walk actual UTC minutes so gaps and repeated wall times follow active()."""
    if not any(rule["enabled"] for rule in plan["rules"]):
        return None
    zone = timezone(plan["zone"])
    slots = [None] * 10080
    for index, rule in enumerate(plan["rules"]):
        if rule["enabled"]:
            for start, length in occurrences(rule):
                for offset in range(length):
                    slots[(start+offset) % 10080] = index
    cursor = now.replace(second=0, microsecond=0)
    for step in range(steps):
        local = cursor.astimezone(zone)
        index = slots[local.weekday()*1440 + local.hour*60 + local.minute]
        if not step or index != previous:
            yield dict(time=local.isoformat(timespec="minutes"), abbreviation=local.tzname(),
                        identity=plan["rules"][index]["identity"] if index is not None else None)
        previous = index
        cursor += timedelta(minutes=1)


def next_change(plan, now):
    events = changes(plan, now.astimezone(utc_zone.utc), 8*1440+1)
    next(events, None)
    return next(events, None)


def forecast(plan, date, identities):
    validate(plan)
    check(all(not r["enabled"] or r["identity"] in identities for r in plan["rules"]),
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
