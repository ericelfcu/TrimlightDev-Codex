"""Private household preferences, staff controls, and safe logical-area changes."""
from base64 import b64decode
from copy import deepcopy
from hashlib import sha256
import re
import secrets
from flask import abort
from werkzeug.security import check_password_hash, generate_password_hash

import trimlight_library as lib
from trimlight_library import require

DEFAULTS = dict(theme="system", brightness=None, colors=[], recent=[])
PHOTO_LIMIT = 15
JPEG = "data:image/jpeg;base64,"


def image_key(item):
    return sha256(item["image"].encode("ascii")).hexdigest()


def valid_thumbnail(value):
    return isinstance(value,str) and len(value)<=48_000 and _jpeg(value,160)


def info(e, s, user):
    member = s["users"][user]
    result = dict(preferences={**DEFAULTS, **member.get("preferences", {})},
                  shortcuts=s.get("shortcuts", []), photoLimit=PHOTO_LIMIT,
                  photos=[dict(name=p["name"],key=image_key(p),mapped=[i for i,line in enumerate(p["points"]) if line]) for p in s.get("photos", [])])
    if member["admin"]:
        result["roofAnchors"]=s.get("roofAnchors",[])
        result["members"] = [dict(name=name, admin=x["admin"], scheduleAccess=x.get("scheduleAccess") is True, liveAccess=x.get("liveAccess") is True, disabled=x.get("disabled", False))
                             for name, x in s["users"].items()]
    return result


def preferences(member, body):
    prefs = member.setdefault("preferences", {})
    if "theme" in body:
        require(body["theme"] in ("system", "light", "dark"), "Select an appearance.")
        prefs["theme"] = body["theme"]
    if "brightness" in body:
        n = body["brightness"]
        require(n is None or type(n) is int and 1 <= n <= 255, "Use a nonzero brightness or saved levels.")
        prefs["brightness"] = n
    for k in ("colors","recent"):
        if k in body:
            values = body[k]
            require(isinstance(values,list) and len(values)<=16 and all(
                isinstance(c,str) and re.fullmatch("#[0-9a-fA-F]{6}",c) for c in values),
                "Use up to 16 six-digit hex colors.")
            prefs[k] = list(dict.fromkeys(c.lower() for c in values))


def reset(member, password):
    require(isinstance(password,str) and 14 <= len(password) <= 128,
            "Use 14–128 characters for the new password.")
    member.update(hash=generate_password_hash(password),token=secrets.token_hex(16))


def _jpeg(image,maximum=1920):
    # The browser decodes and re-encodes photos onto a bounded canvas without EXIF.
    # Never interpret an upload as a filesystem path, HTML, an SVG, or an external URL.
    if not isinstance(image,str) or not image.startswith(JPEG) or len(image)>2_800_000:
        return False
    try:
        data = b64decode(image[len(JPEG):],validate=True)
    except ValueError:
        return False
    if len(data)>2*1024*1024 or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        return False
    i, frame = 2, False
    while i+4<=len(data) and data[i]==255:
        marker = data[i+1]
        length = int.from_bytes(data[i+2:i+4],"big")
        if length<2 or i+length+2>len(data):
            return False
        if marker==0xda:
            return frame
        if marker in (0xc0, 0xc2):
            if frame or length<11 or any(not 0<int.from_bytes(data[j:j+2],"big")<=maximum
                                        for j in (i+5,i+7)):
                return False
            frame = True
        elif marker == 0xe2 and length >= 16 and data[i+4:i+16] == b"ICC_PROFILE\0":
            # Browser canvas exports may carry a color profile (APP2).
            pass
        elif marker not in (0xe0,0xdb,0xc4,0xdd,0xee):
            return False
        i+=length+2
    return False


def areas(doc):
    return doc.get("groups") or lib.initial_groups(lib.zones(doc["zones"]))


def validate_photo(item, doc):
    require(set(item)=={"name","image","points"} and _jpeg(item["image"]),
            "Choose a JPEG, PNG or WebP photo. Save a smaller image if it exceeds 2 MiB.")
    lib.label(item["name"])
    groups = areas(doc)
    points = item["points"]
    require(isinstance(points,list) and len(points)==len(groups) and all(
        isinstance(line,list) and len(line)!=1 for line in points),
        "Place at least two points on each mapped area or leave it empty.")
    lib.validate_groups([dict(g,points=line) for g,line in zip(groups,points)],
                        lib.zones(doc["zones"])[-1]["End"])


def _index(index, seq):
    require(type(index) is int and 0<=index<len(seq), "Refresh and choose an existing item.")
    return index


def change_areas(s, body):
    from .designer import compile_design
    require(not s["authority"] and not s["pending"],
            "Pause scheduling and resolve uncertain commands before editing areas.")
    record = s["record"]
    doc = record["document"]
    total = lib.zones(doc["zones"])[-1]["End"]
    old = areas(doc)
    groups = body["groups"]
    lib.validate_groups(groups,total)
    require(len(groups)<=128,"Use at most 128 logical areas.")
    new = lib.change(doc,"project",dict(groups=groups,motions=doc.get("motions",{})))
    old_bulbs = [lib.bulbs_in(g["ranges"],total) for g in old]
    new_bulbs = [lib.bulbs_in(g["ranges"],total) for g in groups]
    changed = old_bulbs != new_bulbs
    tracks = deepcopy(s.get("designs",{}))
    shortcuts = deepcopy(s.get("shortcuts",[]))
    photos = deepcopy(s.get("photos",[]))

    def remap(indices):
        bulbs = set().union(*(old_bulbs[i] for i in indices))
        require(all(not b & bulbs or b<=bulbs for b in new_bulbs),
                "An existing design or shortcut would move to different bulbs. Adjust its assignments first.")
        return [i for i,b in enumerate(new_bulbs) if b<=bulbs]

    if changed:
        s["areaLayer"]=None
        for draft in tracks.values():
            if draft["whole"]:
                continue
            before=compile_design(doc,draft)[1]
            for area in draft["areas"]:
                area["groups"]=remap(area["groups"])
            after=compile_design(new,draft)[1]
            require(before==after,"This change would shift a color sequence. Keep its original boundary.")
        for shortcut in shortcuts:
            shortcut["groups"]=remap(shortcut["groups"])
        for i,group in enumerate(old):
            if old_bulbs[i] not in new_bulbs:
                require(not group["points"] and not any(p["points"][i] for p in photos),
                        "A mapped area would lose its path. Back up and clear that area’s points first.")
        for p in photos:
            p["points"]=[p["points"][old_bulbs.index(b)] if b in old_bulbs else [] for b in new_bulbs]
    impact = dict(bulbs=total, before=len(old), after=len(groups), shortcuts=len(shortcuts),
                  photos=len(photos), schedules=len(s["plan"]["rules"]))
    if body.get("confirm") is not True:
        return impact
    record["document"]=new
    s.update(designs=tracks,shortcuts=shortcuts,photos=photos)


def command(e, s, b, user, mode):
    member=s["users"][user]
    op=b["op"].split(".",1)[1]
    message=op
    if op=="readPhoto":
        photos=s.get("photos",[])
        return photos[_index(b["index"],photos)]
    if op=="thumbnails":
        return {image_key(p):s.get("thumbnails",{}).get(image_key(p)) for p in s.get("photos",[])}
    if op in ("preferences","colors"):
        preferences(member,b)
    elif op=="password":
        if not isinstance(b.get("current"),str) or len(b["current"])>128 or not check_password_hash(member["hash"],b["current"]):
            abort(403)
        reset(member,b["password"])
    elif not member["admin"]:
        abort(403)
    elif op=="anchors":
        from .architecture import anchors
        anchors(b["anchors"],lib.zones(s["record"]["document"]["zones"])[-1]["End"])
        require(b.get("confirm") is True,"Confirm household anchor changes.")
        s["roofAnchors"]=deepcopy(b["anchors"])
    elif op in ("reset","enable","role","liveAccess","scheduleAccess"):
        name=b["name"]
        if name==user or b.get("confirm") is not True:
            abort(403)
        other=s["users"][name]
        if op=="scheduleAccess":
            if (mode!="control" or not getattr(e.controller,"pi_scheduler",False) or other["admin"]
                    or other.get("disabled") or not other.get("liveAccess") or type(b.get("allow")) is not bool):
                abort(403)
            other["scheduleAccess"]=b["allow"]
            message="Granted schedule switches" if b["allow"] else "Revoked schedule switches"
        if op=="liveAccess":
            if mode!="control" or other["admin"] or other.get("disabled") or type(b.get("allow")) is not bool:
                abort(403)
            other["scheduleAccess"]=False
            other["liveAccess"]=b["allow"]
            message="Granted live lighting" if b["allow"] else "Revoked live lighting"
        if op=="reset":
            reset(other,b["password"])
        if op=="role":
            require(type(b["admin"]) is bool, "Select a role.")
            other["admin"]=b["admin"]
            other["scheduleAccess"]=False
            other["liveAccess"]=False
        if op=="enable":
            other["disabled"]=False
        other["token"]=secrets.token_hex(16)
        message+=" · "+name
    elif op=="movePhoto":
        photos=s["photos"]
        source=_index(b["index"],photos)
        target=_index(b["target"],photos)
        photos.insert(target,photos.pop(source))
    elif op=="photo":
        photos=s.setdefault("photos",[])
        item=b["photo"]
        validate_photo(item,s["record"]["document"])
        if b.get("index") is None:
            require(len(photos)<PHOTO_LIMIT,"All 15 photograph slots are in use. Replace or remove a view first.")
            photos.append(item)
        else:
            photos[_index(b["index"],photos)]=item
        if "thumbnail" in b:
            require(valid_thumbnail(b["thumbnail"]), "Invalid photograph thumbnail.")
            s.setdefault("thumbnails",{})[image_key(item)]=b["thumbnail"]
    elif op in ("removePhoto","removeShortcut"):
        require(b.get("confirm") is True, "Confirm removal first.")
        items=s["photos" if op=="removePhoto" else "shortcuts"]
        items.pop(_index(b["index"],items))
    elif op=="shortcut":
        items=s.setdefault("shortcuts",[])
        name=lib.label(b["name"])
        index=_index(b["index"],items) if "index" in b else len(items)
        require(index<32 and all(i==index or x["name"].casefold()!=name.casefold()
                                 for i,x in enumerate(items)),
                "Use a unique area group name. Up to 32 are supported.")
        groups=areas(s["record"]["document"])
        ids=b["groups"]
        require(isinstance(ids,list) and 1<=len(ids)<=len(groups),"Select at least one area.")
        members=sorted({_index(i,groups) for i in ids})
        require(len(members)==len(ids),"Select each area once.")
        items[index:index+1]=[dict(name=name,groups=members)]
    elif op=="areas":
        impact=change_areas(s,b)
        if impact:
            return impact
    else:
        abort(400)
    if op in ("photo","removePhoto") and "thumbnails" in s:
        keep={image_key(p) for p in s["photos"]}
        s["thumbnails"]={k:v for k,v in s["thumbnails"].items() if k in keep}
    if (s.get("isolation") or s.get("fallback")) and (op=="role" or op=="password" and member["admin"]
                               or op in ("reset","enable") and other["admin"]):
        s.update(authority=False,piApproval=None,fallback=None,scheduleFault="Administrator security changed. Review and reapprove scheduling.")
        e.note(s,s["scheduleFault"])
    if op!="colors":
        e.note(s, user+" · "+message)
    e.save(s)
