"""Static architectural patterns. Coordinates are physical, never logical-area indices."""

import trimlight_library as lib
from .archives import require


def integer(n, lo, hi):
    require(type(n) is int and lo <= n <= hi, f"Use a whole number from {lo} to {hi}.")
    return n


def anchors(rows, size):
    # Twice the one-based bulb coordinate. Odd numbers are the gaps.
    require(type(rows) is list and len(rows) <= 2*size-1, "Check roof anchors.")
    seen = set()
    for row in rows:
        require(type(row) is dict and set(row) in ({"name","at"},{"name","at","priority"})
                and row.get("priority","normal") in ("low","normal","high"), "Invalid roof anchor.")
        lib.label(row["name"])
        at = integer(row["at"], 2, 2*size)
        require(at not in seen, "Two anchors have the same position.")
        seen.add(at)
    return sorted(seen)


def rgb_value(value):
    require(type(value) is str and value.startswith("#"), "Use #RRGGBB colors.")
    return lib.color(value)


def dim(rgb, factor):
    # Multiply all local percentages before rounding once. The master remains global.
    return sum(((((rgb >> shift) & 255)*factor + 500000)//1000000) << shift
               for shift in (16,8,0))


def spacing(length, accent, fill, minimum=1):
    """Mirror spacer lengths around the midpoint, keeping both end accents fixed."""
    if length == 0:
        return []
    # Nearest feasible number of intervals, leaving at least one spacer bulb per gap.
    require(length>=minimum,"Too little room between anchors for all color bands.")
    count = min((length+accent)//(accent+minimum),
                max(1, (length+accent+(accent+fill)//2)//(accent+fill)))
    width, extra = divmod(length-(count-1)*accent, count)
    # A single unpaired remainder in an even number of gaps goes on the center accent.
    center = extra % 2 if count % 2 == 0 else 0
    gaps = [width]*count
    if count % 2:
        gaps[count//2] += extra % 2
    pairs = extra//2
    for i in range(pairs):
        j = (2*i+1)*(count//2)//(2*pairs)
        gaps[j] += 1
        gaps[-1-j] += 1
    result = []
    for i,n in enumerate(gaps):
        if i:
            result.extend([0]*(accent + int(center and i==count//2)))
        result.extend([1]*n)
    return result


def peaks(size, points, counts):
    require(points and len(counts)>=2, "Peak alignment needs roof anchors and at least two colors.")
    accent = counts[0]
    side = [i for i in range(1,len(counts)-1) for _ in range(counts[i])]
    fill = 2*len(side)+counts[-1]
    tail = side + [len(counts)-1]*counts[-1] + side[::-1] + [0]*accent
    frame = []
    changes = []
    for at in points:
        # Six bulbs straddle a gap. A bulb-centered apex adds the center bulb.
        width = accent + (accent+at+1)%2
        start = (at-width-1)//2
        require(start>=len(frame) and start+width<=size,
                "Peak accents overlap or extend beyond the installation. Shorten the first run.")
        gap = start-len(frame)
        if not frame:
            frame.extend(tail[i%len(tail)] for i in reversed(range(gap)))
        else:
            require(gap>0, "Adjacent peaks need space for the remaining colors.")
            from itertools import groupby
            for spacer, run in groupby(spacing(gap,accent,fill,2*len(side)+1)):
                n = sum(1 for _ in run)
                if spacer:
                    frame.extend(side + [len(counts)-1]*(n-2*len(side)) + side[::-1])
                else:
                    frame.extend([0]*n)
        frame.extend([0]*width)
        if width!=accent:
            changes.append(at/2)
    frame.extend(tail[i%len(tail)] for i in range(size-len(frame)))
    return frame,changes


def prepare(doc,draft):
    require(set(draft)=={"whole","architecture"} and draft["whole"] is True,
            "Use the architectural editor.")
    require(len(lib.encode(draft))<=64*1024, "Design is too large. Use fewer overrides.")
    spec=draft["architecture"]
    require(type(spec) is dict and set(spec)-{"choice"}=={"version","alignment","master","palette","zones","bulbs","anchors"}
            and integer(spec["version"],1,1)==1, "Check architectural pattern format.")
    layout=lib.zones(doc["zones"])
    size=layout[-1]["End"]
    starts=[z["Start"] for z in layout]
    master=integer(spec["master"],0,100)
    points=anchors(spec["anchors"],size)
    palette=spec["palette"]
    require(type(palette) is list and 1<=len(palette)<=30, "Choose 1–30 colors.")
    colors, counts, levels = [], [], []
    for step in palette:
        require(type(step) is dict and set(step)=={"color","count","level"}, "Check each color.")
        colors.append(rgb_value(step["color"]))
        counts.append(integer(step["count"],1,60))
        levels.append(integer(step["level"],0,100))
    zone_levels=spec["zones"]
    require(type(zone_levels) is list and len(zone_levels)==len(layout), "Check physical zone levels.")
    for pct in zone_levels:
        integer(pct,0,100)
    edits={}
    require(type(spec["bulbs"]) is list and len(spec["bulbs"])<=size, "Check bulb overrides.")
    for edit in spec["bulbs"]:
        require(type(edit) is dict and set(edit)=={"id","color","level"}, "Check each bulb override.")
        bulb=integer(edit["id"],1,size)
        require(bulb not in edits,"Duplicate bulb override.")
        edits[bulb]=(None if edit["color"] is None else rgb_value(edit["color"]),
                     integer(edit["level"],0,100))
    from .optimization import Renderer
    return Renderer(spec,size,points,counts,colors,levels,master,starts,edits)


def compile_architecture(doc,draft):
    from .designer import compile_design
    renderer=prepare(doc,draft)
    spec=renderer.spec
    size,points,counts=renderer.size,renderer.points,renderer.counts
    layout=lib.zones(doc["zones"])
    alignment=spec["alignment"]
    require(("choice" in spec)==(alignment=="optimized"),"Select a pattern first.")
    changes=[]
    if alignment=="optimized":
        pattern,changes=renderer.pattern(spec["choice"])
    elif alignment=="peak":
        pattern,changes=peaks(size,points,counts)
    else:
        require(alignment in ("continuous","zone"), "Check pattern alignment.")
        unit=[i for i,count in enumerate(counts) for _ in range(count)]
        pattern=[unit[(b-(1 if alignment=="continuous" else z["Start"]))%len(unit)]
                 for z in layout for b in range(z["Start"],z["End"]+1)]
    overrides=[]
    for bulb,rgb in enumerate(renderer.render(pattern),1):
        color=f"#{rgb:06X}"
        if overrides and overrides[-1][2]==color:
            overrides[-1][1]=bulb
        else:
            overrides.append([bulb,bulb,color])
    raw,preview=compile_design(doc,dict(whole=True,mode=0,speed=127,
        brightness=renderer.power,areas=[dict(steps=[dict(color="#000000",count=1)])],
        overrides=overrides))
    if alignment=="optimized":
        require(preview["compatible"] and len(set(preview["frame"]))>=2,"This selection no longer fits. Search again.")
        preview["alignment"]=renderer.measure(preview["frame"])
    preview["expanded"]=changes
    return raw,preview
