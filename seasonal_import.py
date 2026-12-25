"""Local Pi administrator tool. Read JSON on stdin. No service or controller startup."""
import argparse
from contextlib import closing
from copy import deepcopy
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import trimlight_library as lib
import trimlight_storage as storage
from v2 import archives, designer, pi, settings
from v2.archives import require

MODES = {"Static": 0, "Stars": 5, "Breath": 6}


def percent(n):
    require(type(n) is int and 0 <= n <= 100, "Expected a whole percent.")
    return (255*n + 50)//100


def plan(original, pack, static=False, align=False):
    if align:
        require(not static and lib.revision(pack) ==
                "466b50a8aeeb421493dd28a9256a7f3b6f4e85473813c4a33e21e60240ff7651",
                "Use the original Christmas collection for the alignment update.")
    require(type(pack) is dict and set(pack) == {
        "version", "category", "zones", "bulbs", "groups", "presets"
    } and type(pack["version"]) is int and pack["version"] == 1, "Unknown collection format.")
    category = lib.label(pack["category"])
    state = deepcopy(original)
    doc = state["record"]["document"]
    zones = lib.zones(doc["zones"])
    require(type(pack["zones"]) is type(pack["bulbs"]) is int and
            len(zones) == pack["zones"] and zones[-1]["End"] == pack["bulbs"],
            "Household zone or bulb total differs.")
    areas = settings.areas(doc)
    indexes = {}
    for z in zones:
        matches = [i for i, a in enumerate(areas) if a["ranges"] == [[z["Start"], z["End"]]]]
        require(len(matches) == 1, "Physical run has been split or merged. Review mapping.")
        i, = matches
        indexes[z["Zone"]] = i
        print(z["Zone"], z["Name"], "/", areas[i]["name"], z["Start"], "-", z["End"], "count", z["Count"])

    shortcuts = state.setdefault("shortcuts", [])
    selected = {}
    require(type(pack["groups"]) is dict and 1 <= len(pack["groups"]) <= 32)
    for name, ids in pack["groups"].items():
        lib.label(name)
        require(type(ids) is list and ids and all(type(i) is int and i in indexes for i in ids)
                and len(set(ids)) == len(ids), "Check physical zone numbers.")
        members = selected[name] = [indexes[i] for i in ids]
        for item in shortcuts:
            require(item["name"].casefold() != name.casefold() or set(item["groups"]) == set(members),
                    "Group name already has different assignments: " + name)
        equivalent = next((g for g in shortcuts if set(g["groups"]) == set(members)), None)
        print(name, ids, "reuse " + equivalent["name"] if equivalent else "new")
        if align:
            require(equivalent, "Missing or changed shortcut: " + name)
        if not equivalent:
            shortcuts.append(dict(name=name, groups=members))
    require(len(shortcuts) <= 32, "Too many reusable groups.")
    require(type(pack["presets"]) is list and 1 <= len(pack["presets"]) <= 32)
    seen = set()
    for item in pack["presets"]:
        require(type(item) is dict and set(item) == {"name","movement","speed","brightness","areas"}
                and type(item["areas"]) is dict and item["movement"] in MODES, "Invalid preset.")
        variant = static and item["movement"] != "Static"
        name = lib.label(lib.label(item["name"]) + (" (Static)" if variant else ""))
        require(name.casefold() not in seen, "Duplicate preset name.")
        seen.add(name.casefold())
        motion = "Static" if static else item["movement"]
        draft = dict(whole=False, continuous=True, independent=False, offset=0, overrides=[],
                     brightness=percent(item["brightness"]), speed=percent(item["speed"]),
                     mode=MODES[motion], areas=[])
        for group, steps in item["areas"].items():
            require(group in selected and type(steps) is list and
                    all(type(step) is list and len(step)==2 for step in steps), "Check group and color steps.")
            draft["areas"].append(dict(name=group, groups=selected[group], offset=0,
                steps=[dict(color=c, count=n) for c,n in steps]))
        require({i for a in draft["areas"] for i in a["groups"]} == set(indexes.values()),
                "Assign every zone exactly once.")
        if align:
            prior = deepcopy(draft)
            for area in draft["areas"]:
                if len(area["steps"]) > 1:
                    area["alignment"] = "alternate"
        raw, report = designer.compile_design(doc, draft)
        if align:
            for group, steps in item["areas"].items():
                for ordinal, number in enumerate(sorted(pack["groups"][group])):
                    z = zones[number-1]
                    color = lib.color(steps[ordinal % len(steps)][0])
                    require(report["baseFrame"][z["Start"]-1:z["End"]] == [color]*z["Count"],
                            "Unexpected bulb color in zone " + str(number))
        print(name, motion, f'{item["brightness"]}% brightness, {item["speed"]}% speed,',
              report["segments"], "of 30 segments")
        require(report["compatible"], report["reason"])
        raw["Category"] = category
        wire = designer.compile_live(raw, zones)
        require(len(wire["pixels"]) == report["segments"] and
                designer.decode_static(dict(wire, mode=0), pack["bulbs"]) == report["baseFrame"]
                and all(wire[k] == draft[k] for k in ("mode","brightness","speed")),
                "Compiled lighting differs from the requested design.")
        print("  Base frame:", " ".join(f'{p["count"]}x#{p["color"]:06X}' for p in designer.runs(report["baseFrame"])))
        record = state["record"]
        existing = next((n for n in doc["presets"] if n.casefold() == name.casefold()), None)
        if align:
            require(existing == name, "Missing original shared preset: " + name)
            key = record["identities"][name]
            saved = state.get("designs", {}).get(key)
            require(not state.get("private", {}).get(key) and saved in (prior, draft) and
                    doc["presets"][name] == dict(designer.compile_design(doc, saved)[0], Category=category),
                    "Original preset changed. No overwrite: " + name)
            if saved != draft:
                doc = lib.change(doc, "edit", dict(name=name, source=name, preset=raw))
                state["record"] = lib.snapshot(doc, record, "edit")
                require(state["record"]["identities"] == record["identities"], "Identity changed.")
                state["designs"][key] = draft
                references = sum(r["identity"] == key for r in state["plan"]["rules"])
                print("  Update in place. Schedule references:", references)
                continue
        if existing:
            key = record["identities"][existing]
            require(existing == name and doc["presets"][name] == raw and
                    state.get("designs", {}).get(key) == draft and not state.get("private", {}).get(key),
                    "Existing preset differs. No overwrite: " + name)
            print("  Already shared, skipped.")
            continue
        doc = lib.change(doc, "create", dict(name=name, source=None, preset=raw))
        record = state["record"] = lib.snapshot(doc, record, "create")
        key = record["identities"][name]
        state.setdefault("designs", {})[key] = draft
        state.setdefault("private", {})[key] = False
    require(len(lib.encode(state["designs"])) <= 2*1024*1024, "Designer storage full.")
    return archives.validate_state(state)


def run(root, pack, static=False, apply=None, align=False):
    old = pi.read_state(root)
    require(old.get("schema") == archives.SCHEMA and old["record"], "Expected a configured V2 household.")
    token = lib.revision([pack, static, align, old["plan"], old["record"], old.get("shortcuts", []), old.get("pin"),
                          old.get("approvedWiring")])[:16]
    new = plan(old, pack, static, align)
    if new == old:
        print("Already installed. No changes.")
        return
    if apply is None:
        print("Preview only. Confirm all names, physical ranges and group assignments.")
        print("Shared movement. Stars and Breath behavior remains unverified. Preview code:", token)
        return token
    require(apply == token, "Preview changed. Review again.")
    require(not old["pending"] and not old.get("nativeIntent"), "Wait for outstanding operations.")
    new["revision"] += 1
    payload = lib.encode(new)
    require(len(payload) + 1024 <= archives.LIMIT, "Insufficient backup capacity.")
    path = root / "edge" / "household.sqlite"
    with storage.exclusive(path), closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True)) as db:
        db.execute("PRAGMA synchronous=FULL")
        with db:
            db.execute("BEGIN IMMEDIATE")
            def read():
                return archives.parse(db.execute("SELECT body FROM household WHERE id=1").fetchone()[0])
            require(read() == old, "Household changed during compilation. Retry preview.")
            folder = archives.private_directory(root/"snapshots")
            backup = folder/archives.filename("household")
            with tempfile.TemporaryDirectory(dir=folder) as stage:
                tmp = Path(stage)/"snapshot"
                archives.write_archive(tmp, old, False)
                require(not os.path.lexists(backup))
                storage.publish(tmp, backup, initial=True)
            require(archives.read_archive(backup, False) == old, "Backup verification failed.")
            print("Verified backup", backup, flush=True)
            db.execute("UPDATE household SET body=? WHERE id=1", (payload.decode(),))
            require(archives.validate_state(read()) == new, "Import verification failed.")
    print("Shared presets saved. Refresh the library. No activation requested.")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--align-christmas", action="store_true")
    parser.add_argument("--static", action="store_true")
    parser.add_argument("--apply")
    args = parser.parse_args()
    try:
        data = sys.stdin.buffer.read(65537)
        require(len(data) <= 65536, "Collection exceeds 64 KiB.")
        run(pi.ROOT, archives.parse(data), args.static, args.apply, args.align_christmas)
    except lib.LibraryError as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit("Check collection and storage. " + type(exc).__name__)
