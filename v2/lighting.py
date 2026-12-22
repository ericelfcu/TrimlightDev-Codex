"""Preserve each unselected bulb. Simulator frames may exceed the Edge wire budget."""
from copy import deepcopy

from flask import abort

import trimlight_library as lib
from trimlight_companion import scheduled_target
from trimlight_edge import playback, scale, EdgeError, static_frame
from .designer import encode_frame, static_pixels
from trimlight_simulator import expand, pattern
from .platform import Simulator, manual_state, wiring
from .engine import digest


def current(engine, data):
    if isinstance(engine.controller, Simulator) and data["switchState"] == 1:
        return dict(mode=1, effect=deepcopy(data["currentEffect"]))
    try:
        return playback(data)
    except (EdgeError, ValueError, TypeError, KeyError):
        if not getattr(engine.controller,"manual_only",False) or data.get("switchState")!=1:
            raise
        # Unknown playback is never a match for an effect. Still allow explicit Off/Timer.
        return dict(mode=1, effect=None, unknown=True)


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
        total=layout[-1]["End"]
        frame=static_frame(effect,total) if effect else [0]*total
        zone=layout[index]
        frame[zone["Start"]-1:zone["End"]]=[color]*zone["Count"]
        needed=len(static_pixels(frame))
        lib.require(needed<=30,f"Keeping other bulbs unchanged needs {needed} segments. Edge allows 30. No change sent.")
        return encode_frame(frame,total)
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


def permitted(member):
    return not member.get("disabled") and (member["admin"] or member.get("liveAccess") is True)


def manual_read(e,s,*,absolute=False):
    lib.require(not s["pending"] and s.get("approvedWiring")
                and s["review"], "Review and verify the controller in Settings first.")
    from . import production
    try:
        row,data=e.review(s)
        if production.available(e,s) and digest(data)!=s["review"] and absolute:
            from .native import fixed,guarded_hash
            from .web import cache_review
            lib.require(manual_state(data) and wiring(s,data)==s["approvedWiring"] and
                        fixed(data)==s.get("nativeFixed") and all(
                        data[k]==(s.get("nativeRead") or {}).get(k) for k in ("daily","calendar")),
                        "Controller configuration changed. Check Settings.")
            _,again=e.review(s)
            lib.require(guarded_hash(data)==guarded_hash(again),
                        "Lighting is changing. Wait and try again.")
            cache_review(e,s,row,data)
    except (OSError,EdgeError) as exc:
        if production.available(e,s):
            production.begin(e,s,production.classify(exc))
            s.update(connection="Reconnecting" if production.transient(exc) else "Action required",probeAt=0)
            e.save(s)
        raise
    lib.require(manual_state(data) and digest(data)==s["review"] and
                wiring(s,data)==s["approvedWiring"],
                "Live state or wiring changed. No command sent. Review again.")
    return row,data


def switch(e,s,target):
    lib.require(type(target) is int and target in (0,1,2), "Choose Off, Manual or Timer.")
    row,data=manual_read(e,s,absolute=target==0)
    if target==2 and s.get("piManaged"):
        from . import native
        native.verify(e,s,data,native.baseline(e,s))
    lib.require(target!=data["switchState"],"Already in that mode.")
    return e.dispatch(s,dict(mode=target,effect="resume" if target==1 else None),None,row,data)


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
    if practice:
        row,data = e.review(s,True)
    else:
        if mode!="control" or not permitted(s["users"][user]):
            abort(403)
        row,data=manual_read(e,s,absolute=bool(identity) and "zone" not in b and not b.get("adjust"))
        from .production import available
        production=available(e,s)
        lib.require((production or data["switchState"]==1) and identity!="off",
                    "Use the separate mode controls on Home first.")
        if production and "zone" in b:
            lib.require(data["switchState"]!=2,"Turn off or choose a static preset first. Timer output is unknown.")
        lib.require(not current(e,data).get("unknown"),
                    "Unsupported current effect. Only Off or Native Timer is available.")
        if "zone" not in b and not b.get("adjust"):
            lib.require(set(b)<={"op","revision","confirm","identity","brightness"} and
                        type(identity) is str,"Choose one reviewed preset.")
    native = None
    if b.get("adjust") is True:
        lib.require(set(b) <= {"op","revision","confirm","adjust","brightness","speed","movement"}, "Choose one action.")
        target=current(e,data)
        lib.require(target["mode"]==1 and ("brightness" in b or "speed" in b or "movement" in b), "Turn the lights on to adjust brightness.")
        identity=s.get("activeIdentity")
        if "movement" in b:
            lib.require(not practice and target["effect"]["category"]==1,"Movement needs a custom pattern.")
            target["effect"]["mode"]=lib.number(b["movement"],0,16)
        if "speed" in b:
            lib.require(not practice and target["effect"]["category"]==1 and
                        target["effect"]["mode"]!=0,"Select a supported animated custom pattern.")
            target["effect"]["speed"]=lib.number(b["speed"])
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
    if not practice and production:
        from .production import reclaim
        reclaim(e,s,data)
    if not practice and layer(s) and b.get("adjust") is True and "movement" in b and b["movement"]!=data["currentEffect"]["mode"]:
        return combined(e,s,dict(op="areaApply",confirm=True,areas=layer(s)["areas"],
                                  movement=b["movement"],brightness=b.get("brightness"),speed=b.get("speed")),user,mode)
    return e.dispatch(s,target,native,row,data,identity=None if identity=="off" else identity,
                      area_layer=layer(s) if b.get("adjust") is True else None)


def layer(s):
    saved=s.get("areaLayer")
    return saved if saved and saved["review"]==s["review"] else None


def combined(e,s,b,user,mode):
    """Compile a temporary area composition against an immutable playback snapshot."""
    from .designer import compile_design, design, draft_preview
    from .production import available
    from .settings import areas
    from trimlight_edge import compile_live
    if (mode!="control" or not available(e,s) or not permitted(s["users"][user]) or
            s["pending"] or personal_owner(s) not in (None,user)):
        abort(403)
    actual=s.get("playback") or {}
    fx=actual.get("effect")
    dark=actual.get("mode")==0
    if dark:
        fx=dict(mode=0,category=1,speed=127,brightness=255,
                pixels=[dict(index=0,count=1,color=0,disable=False)])
    lib.require(s["review"] and (dark or actual.get("mode")==1) and fx and fx["category"]==1,
                "Activate a custom color preset first.")
    prior=layer(s)
    base=prior["base"] if prior else fx
    doc=s["record"]["document"]
    groups=areas(doc)
    changes=b["areas"]
    lib.require(type(changes) is dict and len(changes)<=len(groups) and len(lib.encode(changes))<=65536,"Check selected areas.")
    moves=lib.number(b["movement"],0,16)
    edits=[]
    for key,steps in changes.items():
        lib.require(key in {str(i) for i in range(len(groups))} and type(steps) is list and
                    1<=len(steps)<=30,"Choose valid areas and 1–30 colors.")
        colors=[]
        for step in steps:
            lib.require(type(step) is dict and set(step)=={"color","count"} and type(step["color"]) is str,
                        "Check area colors and lengths.")
            colors.extend([lib.color(step["color"])]*lib.number(step["count"],1,60))
        for first,last in groups[int(key)]["ranges"]:
            for bulb in range(first,last+1):
                value=f"#{colors[(bulb-first)%len(colors)]:06X}"
                if edits and edits[-1][1]+1==bulb and edits[-1][2]==value:
                    edits[-1][1]=bulb
                else:
                    edits.append([bulb,bulb,value])
    sequence=[dict(color="#000000" if p["disable"] else f'#{p["color"]:06X}',count=p["count"])
              for p in base["pixels"] if p["count"]]
    draft=dict(whole=True,mode=moves,
               brightness=fx["brightness"] if b.get("brightness") is None else lib.number(b["brightness"]),
               speed=fx["speed"] if b.get("speed") is None else lib.number(b["speed"]),
               areas=[dict(steps=sequence)],overrides=edits)
    if b["op"]=="areaPreview":
        return draft_preview(doc,draft)
    raw,preview=compile_design(doc,draft)
    if b["op"]=="areaSave":
        return design(e,s,dict(op="create",name=b["name"],draft=draft,shared=False),user)
    if b["op"]!="areaApply" or b.get("confirm") is not True:
        abort(403)
    lib.require(not dark or changes,"Select areas before switching on.")
    lib.require(preview["compatible"],preview["reason"])
    effect=compile_live(raw,lib.zones(doc["zones"])) if changes else dict(base,mode=moves,
            brightness=fx["brightness"],speed=fx["speed"])
    row,data=manual_read(e,s)
    lib.require(current(e,data)==actual,"Playback changed. Refresh before applying areas.")
    saved=dict(base=base,areas=changes) if changes else None
    return e.dispatch(s,dict(mode=1,effect=effect),None,row,data,area_layer=saved)
