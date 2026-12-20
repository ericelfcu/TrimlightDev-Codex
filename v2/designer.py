"""Compile shared patterns, preserving the richer V2 simulation tracks separately."""
from copy import deepcopy
from flask import abort
import trimlight_library as lib
from trimlight_edge import EdgeError, compile_live, scale
from trimlight_simulator import expand


def visible(s, identity, user):
    return bool(identity) and (not s.get("private", {}).get(identity) or
                               s["owners"].get(identity) == user)


def runs(frame):
    """Lossless run encoding, including frames exceeding the hardware limit."""
    pixels = []
    for rgb in frame:
        if not pixels or rgb != pixels[-1]["color"] or pixels[-1]["count"] == 60:
            pixels.append(dict(index=len(pixels), color=rgb, count=0, disable=False))
        pixels[-1]["count"] += 1
    return pixels


def repeat_unit(frame):
    """Shortest prefix repeating exactly through the final installed bulb."""
    borders = [0] * len(frame)
    for i in range(1,len(frame)):
        n = borders[i-1]
        while n and frame[n] != frame[i]:
            n = borders[n-1]
        borders[i] = n + int(frame[n] == frame[i])
    return frame[:len(frame)-borders[-1]]


def report(frame, power, mode, speed, segments, tracks, reason=""):
    if segments > 30:
        reason += f" This frame needs {segments} segments. Edge accepts 30. Use longer color runs."
    return dict(frame=[scale(c, power) for c in frame], baseFrame=frame, brightness=power,
                segments=segments, motion=mode, speed=speed, tracks=tracks,
                compatible=not reason, reason=reason.strip())


def compile_design(doc, draft):
    layout = lib.zones(doc["zones"])
    groups = doc.get("groups") or lib.initial_groups(layout)
    size = layout[-1]["End"]
    lib.require(isinstance(draft, dict) and set(draft) <=
                {"areas","whole","independent","brightness","mode","speed","offset","continuous","overrides"}, "Review the design fields.")
    lib.require(len(lib.encode(draft)) <= 64*1024, "Design is too large. Use fewer steps.")
    rows = draft.get("areas")
    lib.require(isinstance(rows,list) and 1 <= len(rows) <= len(groups),
                "Use at least one group and no more groups than available areas.")
    power = lib.number(draft.get("brightness"))
    mode = lib.number(draft.get("mode"), 0, 16)
    speed = lib.number(draft.get("speed"))
    frame = [0]*size
    assigned, tracks = set(), []
    whole, independent = draft.get("whole"), draft.get("independent", False)
    lib.require(type(whole) is bool and type(independent) is bool and
                (not whole or len(rows)==1 and not independent), "Use one sequence for Whole House.")
    offset = draft.get("offset",0)
    continuous = draft.get("continuous",False)
    edits = draft.get("overrides",[])
    lib.require(type(offset) is int and 0 <= offset < size and type(continuous) is bool and
                isinstance(edits,list) and len(edits)<=size, "Check offset and bulb edits.")
    for area in rows:
        lib.require(isinstance(area, dict) and area.keys() <= {"name","groups","steps","mode","speed"},
                    "Check group name, areas and colors.")
        if "name" in area:
            lib.label(area["name"])
        members = area.get("groups",[])
        lib.require(isinstance(members,list) and len(members)<=lib.MAX_BULBS and all(
            type(i) is int and 0 <= i < lib.MAX_BULBS for i in members), "Check area selection.")
        for field, maximum in (("mode",16), ("speed",255)):
            if field in area:
                lib.number(area[field],0,maximum)
        steps = area.get("steps")
        lib.require(isinstance(steps,list) and 1 <= len(steps) <= 30,
                    "Choose 1–30 colors for each group.")
        sequence = []
        for step in steps:
            lib.require(isinstance(step,dict) and set(step)=={"color","count"} and
                        type(step["count"]) is int and 1 <= step["count"] <= 60,
                        "Enter 1–60 bulbs per color.")
            sequence.extend([lib.color(step["color"])]*step["count"])
        shift = offset % len(sequence)
        sequence = sequence[-shift:] + sequence[:-shift]
        if whole:
            frame = [sequence[i % len(sequence)] for i in range(size)]
            continue
        lib.require(isinstance(area.get("groups"),list) and area["groups"],
                    "Choose at least one area in each group.")
        positions = []
        for index in area["groups"]:
            lib.require(type(index) is int and 0 <= index < len(groups), "Select an existing area.")
            lib.require(index not in assigned, "An area belongs to two groups. Remove one assignment.")
            assigned.add(index)
            for start, end in groups[index]["ranges"]:
                positions.extend(range(start-1,end))
                for i in range(start-1, end):
                    frame[i] = sequence[(i-start+1) % len(sequence)]
                if independent:
                    tracks.append(dict(start=start, end=end, mode=lib.number(area.get("mode"),0,16),
                                       speed=lib.number(area.get("speed"))))
        if continuous:
            for n,i in enumerate(sorted(positions)):
                frame[i] = sequence[n % len(sequence)]
    touched = set()
    for entry in edits:
        lib.require(type(entry) is list and len(entry)==3, "Use start, end and color.")
        a,b,color = entry
        lib.require(type(a) is int and type(b) is int and 1<=a<=b<=size and
                    touched.isdisjoint(range(a,b+1)), "Check for overlapping or invalid bulb edits.")
        touched.update(range(a,b+1))
        frame[a-1:b] = [lib.color(color)]*(b-a+1)
    if whole and not offset and not edits:
        colors = [step["color"] for step in steps]
        counts = [[step["count"], False] for step in steps]
    else:
        # Never infer a shorter animation cycle from one visible frame.
        unit = sequence if whole and not edits else frame
        if not mode and not independent and ("continuous" in draft or edits):
            unit = repeat_unit(unit)
        pixels = runs(unit)
        colors = [f'#{p["color"]:06X}' for p in pixels]
        counts = [[p["count"],False] for p in pixels]
    reason = "Independent movement is simulation only. Edge needs one shared movement and speed." if independent else ""
    preview = report(frame, power, mode, speed, len(counts), tracks, reason)
    raw = dict(Type="Pattern", Colors=colors, Segments=counts, Mode=mode, Speed=speed, Brightness=power)
    if not preview["compatible"]:
        # Identity carrier for V1-shaped records. A moving targeted frame fails closed
        # in compile_live, even if the V2 simulation metadata is lost.
        raw = dict(Type="Pattern", Colors=["Off"], Mode=1, Speed=0, Brightness=0,
                   Targets=[[1,size]], Description="Simulation only. Exact definition stored in V2 designer.")
    return raw, preview


def raw_preview(doc, raw):
    """Render legacy definitions without reserializing, flattening or changing their storage."""
    layout = lib.zones(doc["zones"])
    size = layout[-1]["End"]
    effect = lib.compile_preset(raw, layout)
    if effect["category"] == 0:
        return dict(report([],effect["brightness"],effect["mode"],effect["speed"],0,[]), builtin=True)
    seq = expand(effect)
    frame = [seq[i % len(seq)] for i in range(size)]
    tracks = []
    power = effect["brightness"]
    if "overrides" in effect:
        frame = [scale(c,power) for c in frame]
        power = 255
        for region in effect["overrides"]:
            start, length, sub = region["start"], region["count"], region["effect"]
            seq = expand(sub)
            frame[start:start+length] = [scale(seq[i % len(seq)],sub["brightness"]) for i in range(length)]
            tracks.append(dict(start=start+1,end=start+length,mode=sub["mode"],speed=sub["speed"]))
    if "targets" in effect:
        selected = lib.bulbs_in(effect["targets"],size)
        frame = [c if i in selected else 0 for i,c in enumerate(frame,1)]
    reason = ""
    try:
        count = len(compile_live(raw,layout)["pixels"])
    except (ValueError, EdgeError):
        count = len(runs(frame))
        reason = "Layered playback cannot be compiled exactly for this controller."
    return report(frame,power,effect["mode"],effect["speed"],count,tracks,reason)


def preview_data(s, name):
    record = s["record"]
    doc = record["document"]
    identity = record["identities"][name]
    draft = s.get("designs",{}).get(identity)
    if draft:
        return compile_design(doc,draft)[1]
    lib.require(not s.get("simulationOnly",{}).get(identity), "Simulation details missing. Restore a verified backup.")
    return raw_preview(doc,doc["presets"][name])


def practice_target(s, identity):
    record = s["record"]
    name, = [name for name,key in record["identities"].items() if key == identity]
    preview = preview_data(s,name)
    if preview["compatible"]:
        doc = record["document"]
        effect = compile_live(doc["presets"][name], lib.zones(doc["zones"]))
    else:
        effect = dict(category=1,mode=preview["motion"],brightness=preview["brightness"],
                      speed=preview["speed"],pixels=runs(preview["baseFrame"]),tracks=preview["tracks"])
    return dict(mode=1,effect=effect)


def design(engine,s,b,user):
    op = b["op"]
    record = s["record"]
    doc = record["document"]
    if op=="preview" and "draft" in b:
        return compile_design(doc,b["draft"])[1]
    if op not in ("create","edit","delete","share","preview"):
        abort(400)
    name = lib.label(b["name"])
    source = name if op in ("preview","share") else b.get("source")
    identity = record["identities"].get(source)
    if source is not None and not visible(s,identity,user):
        abort(403)
    if op=="preview":
        raw = doc["presets"][name]
        if "mode" in b:
            return raw_preview(doc,dict(raw,Mode=b["mode"],Speed=b["speed"],Brightness=b["brightness"]))
        return preview_data(s,name)
    if op!="create":
        if not identity or not s["users"][user]["admin"] and s["owners"].get(identity)!=user:
            abort(403)
        if any(rule["identity"]==identity for rule in s["plan"]["rules"]):
            abort(409, "A schedule uses this preset. Choose a variation or change the schedule first.")
    private = s.setdefault("private",{})
    shared = b.get("shared",op!="create" and not private.get(identity))
    lib.require(type(shared) is bool,"Choose Personal or Shared.")
    if op!="create" and op!="delete" and not shared and s["owners"].get(identity)!=user:
        abort(403)
    data = dict(name=name, source=source)
    designs = s.setdefault("designs",{})
    simulation = s.setdefault("simulationOnly",{})
    draft = b.get("draft")
    report_data = None
    if op=="delete":
        if name!=source:
            abort(403)
        data["confirm"]=b["confirm"]
    elif op=="share":
        key=identity
    elif draft is not None:
        raw,report_data = compile_design(doc,draft)
        if op=="edit":
            original = doc["presets"][source]
            for key in ("Description","Tags","Category","Favorite"):
                if key in original:
                    raw[key]=original[key]
        data["preset"]=raw
    elif op=="create" and "native" in b:
        row,=[x for x in s["native"] if x.get("scheduleID")==b["native"] and x.get("local")]
        data["preset"]=deepcopy(row["local"])
    elif source:
        raw=deepcopy(doc["presets"][source])
        draft=deepcopy(designs.get(identity))
        if "mode" in b:
            lib.require(draft is None,"Reopen the designer to adjust this preset.")
            raw.update(Mode=b["mode"],Speed=b["speed"],Brightness=b["brightness"])
        data["preset"]=raw
        if draft:
            report_data=compile_design(doc,draft)[1]
    else:
        abort(400)
    if op not in ("share","delete") and "category" in b:
        if b["category"]=="":
            data["preset"].pop("Category",None)
        else:
            data["preset"]["Category"]=lib.label(b["category"])
    if op!="share":
        new=lib.snapshot(lib.change(doc,op,data),record,op)
        s["record"]=new
        if op=="delete":
            if s.get("activeIdentity")==identity and private.get(identity):
                s["playbackOwner"]=s["owners"][identity]
            for mapping in (s["owners"],designs,private,simulation):
                mapping.pop(identity,None)
        else:
            key=new["identities"][name]
            if op=="create":
                s["owners"][key]=user
            if draft is not None:
                designs[key]=draft
                if report_data["compatible"]:
                    simulation.pop(key,None)
                else:
                    simulation[key]=report_data["reason"]
    lib.require(len(lib.encode(designs)) <= 2*1024*1024,
                "Designer storage is full. Remove an unused design before saving.")
    if op!="delete":
        private[key]=not shared
    if op=="delete" or not shared:
        for username,u in s["users"].items():
            if identity in u["favorites"] and (op=="delete" or op!="create" and username!=user):
                u["favorites"].remove(identity)
    engine.note(s,user+" · "+op+" preset"+("" if op=="delete" else (" · shared" if shared else " · personal")))
    engine.save(s)
