"""Compile shared-motion designs once for preview, manual actions and schedules."""
from flask import abort
import trimlight_library as lib
from trimlight_edge import compile_live, static_frame, scale
from trimlight_simulator import expand


def compile_design(doc, draft):
    layout=lib.zones(doc["zones"])
    groups=doc.get("groups") or lib.initial_groups(layout)
    size=layout[-1]["End"]
    rows=draft["areas"]
    if not isinstance(rows,list) or not 1<=len(rows)<=len(groups):
        raise ValueError()
    power=lib.number(draft["brightness"])
    mode=lib.number(draft["mode"],0,16)
    speed=lib.number(draft["speed"])
    frame=[0]*size
    assigned=set()
    whole=draft["whole"]
    if type(whole) is not bool or whole and len(rows)!=1:
        raise ValueError()
    for area in rows:
        steps=area["steps"]
        if not isinstance(steps,list) or not 1<=len(steps)<=30:
            raise ValueError()
        sequence=[]
        for step in steps:
            sequence.extend([lib.color(step["color"])]*lib.number(step["count"],1,60))
        if whole:
            frame=[sequence[i%len(sequence)] for i in range(size)]
        else:
            if not isinstance(area["groups"],list) or not area["groups"]:
                raise ValueError()
            for index in area["groups"]:
                if index in assigned:
                    raise ValueError()
                assigned.add(index)
                group=groups[lib.number(index,0,len(groups)-1)]
                for start,end in group["ranges"]:
                    for i in range(start-1,end):
                        frame[i]=sequence[(i-start+1)%len(sequence)]
    if whole:
        colors=[step["color"] for step in steps]
        counts=[[step["count"],False] for step in steps]
    else:
        colors,counts=[],[]
        for rgb in frame:
            code=f"#{rgb:06X}"
            if not colors or code!=colors[-1] or counts[-1][0]==60:
                colors.append(code)
                counts.append([0,False])
            counts[-1][0]+=1
    raw=dict(Type="Pattern",Colors=colors,Segments=counts,Mode=mode,Speed=speed,Brightness=power)
    return raw,dict(frame=[scale(c,power) for c in frame],segments=len(counts),motion=mode,
                    compatible=len(counts)<=30)


def design(engine,s,b,user):
    op=b["op"]
    record=s["record"]
    doc=record["document"]
    if op=="preview":
        if "draft" in b:
            return compile_design(doc,b["draft"])[1]
        layout=lib.zones(doc["zones"])
        raw=doc["presets"][b["name"]]
        effect=compile_live(raw,layout)
        size=layout[-1]["End"]
        if effect["category"]==0:
            return dict(frame=[],segments=0,motion=effect["mode"],compatible=True,builtin=True)
        return dict(frame=static_frame(dict(effect,mode=0),size),
                    motion=effect["mode"],segments=len(effect["pixels"]),compatible=True)
    if op not in ("create","edit","delete"):
        abort(400)
    source=b.get("source")
    identity=record["identities"].get(source)
    if op!="create":
        if not identity or not s["users"][user]["admin"] and s["owners"].get(identity)!=user:
            abort(403)
        if any(rule["identity"]==identity for rule in s["plan"]["rules"]):
            abort(409)
    data=dict(name=b["name"],source=source)
    draft=b.get("draft")
    if op=="delete":
        if b["name"]!=source:
            abort(403)
        data["confirm"]=b["confirm"]
    elif draft is not None:
        raw,report=compile_design(doc,draft)
        if not report["compatible"]:
            abort(422)
        data["preset"]=raw
    elif op=="create" and "native" in b:
        row,=[x for x in s["native"] if x.get("scheduleID")==b["native"] and x.get("local")]
        data["preset"]=row["local"]
    elif source:
        raw=doc["presets"][source].copy()
        if "mode" in b:
            raw.update(Mode=b["mode"],Speed=b["speed"],Brightness=b["brightness"])
        data["preset"]=raw
        draft=s.get("designs",{}).get(identity)
    else:
        abort(400)
    new=lib.snapshot(lib.change(doc,op,data),record,op)
    designs=s.setdefault("designs",{})
    if op=="delete":
        s["owners"].pop(identity,None)
        designs.pop(identity,None)
        for u in s["users"].values():
            if identity in u["favorites"]:
                u["favorites"].remove(identity)
    else:
        key=new["identities"][data["name"]]
        if op=="create":
            s["owners"][key]=user
        if draft is not None:
            designs[key]=draft
    s["record"]=new
    engine.note(s,user+" · "+op)
    engine.save(s)
