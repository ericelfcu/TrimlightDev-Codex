"""Preserve each unselected bulb. Simulator frames may exceed the Edge wire budget."""
from copy import deepcopy

from flask import abort

import trimlight_library as lib
from trimlight_companion import scheduled_target
from trimlight_edge import playback, scale, paint
from trimlight_simulator import expand, pattern
from .platform import Simulator


def current(engine, data):
    if isinstance(engine.controller, Simulator) and data["switchState"] == 1:
        return dict(mode=1, effect=deepcopy(data["currentEffect"]))
    return playback(data)


def patch_area(actual, layout, index, rgb, level, practice):
    effect = actual["effect"]
    if effect:
        lib.require(effect["mode"] == 0 and effect["category"] == 1 and not effect.get("tracks"),
                    "Choose a static pattern or turn off first. This change would interrupt motion.")
    color = lib.color(rgb)
    if not practice:
        lib.require(not effect or effect["brightness"] == 255,
                    "Set global brightness to 100% before changing a physical area.")
        lib.require(level == 255, "Independent physical brightness is unverified. Choose 100%.")
        return paint(actual,layout,[dict(zone=index+1,color=rgb,brightness=level)])
    total = layout[-1]["End"]
    base = expand(effect) if effect else [0]
    frame = [scale(base[i % len(base)], effect["brightness"]) if effect else 0 for i in range(total)]
    zone = layout[index]
    frame[zone["Start"]-1:zone["End"]] = [scale(color,level)]*zone["Count"]
    result = pattern([])
    runs = result["pixels"]
    for value in frame:
        if not runs or runs[-1]["count"] == 60 or runs[-1]["color"] != value:
            runs.append(dict(index=len(runs),count=0,disable=False,color=value))
        runs[-1]["count"] += 1
    return result


def personal_owner(s):
    key = s.get("activeIdentity")
    if s.get("private", {}).get(key):
        return s["owners"][key]
    return s.get("playbackOwner")


def activate(e,s,b,user,mode):
    from .designer import visible, practice_target
    if b.get("confirm") is not True or mode=="observe" or s["pending"]:
        abort(403)
    practice = mode=="practice" and isinstance(e.controller,Simulator)
    identity = b.get("identity")
    if identity and identity!="off" and not identity.startswith("native:"):
        if identity not in s["record"]["identities"].values() or not visible(s,identity,user):
            abort(403)
        if not practice and s.get("simulationOnly",{}).get(identity):
            abort(422)
    if ("zone" in b or b.get("adjust") is True) and personal_owner(s) not in (None,user):
        abort(403)
    row,data = e.review(s,True)
    native = None
    if b.get("adjust") is True:
        lib.require(set(b) <= {"op","revision","confirm","adjust","brightness"}, "Choose one action.")
        target=current(e,data)
        lib.require(target["mode"]==1 and "brightness" in b, "Turn the lights on to adjust brightness.")
        identity=s.get("activeIdentity")
    elif "zone" in b:
        lib.require(set(b) <= {"op","revision","confirm","zone","color","level"}, "Choose one area action.")
        layout=lib.zones(s["record"]["document"]["zones"])
        index=lib.number(b["zone"],0,len(layout)-1)
        effect=patch_area(current(e,data),layout,index,b["color"],lib.number(b["level"]),practice)
        target=dict(mode=1,effect=effect)
        prefs=s["users"][user].setdefault("preferences",{})
        c=b["color"].lower()
        if c.startswith("#"):
            prefs["recent"]=list(dict.fromkeys([c]+prefs.get("recent",[])))[:16]
    elif practice and identity in s["record"]["identities"].values():
        target=practice_target(s,identity)
    else:
        target,native=scheduled_target(s["record"],dict(identity=identity),data)
    if "brightness" in b:
        lib.require(target["mode"]==1,"Brightness cannot be applied to Off.")
        target["effect"]["brightness"]=lib.number(b["brightness"])
        native=None
    return e.dispatch(s,target,native,row,data,identity=None if identity=="off" else identity)
