"""Bounded search over complete static Edge motifs. No device operations."""
from bisect import bisect_right
from itertools import islice
from functools import lru_cache

from trimlight_edge import scale
from trimlight_library import LibraryError
from .architecture import dim, integer, peaks, prepare
from .archives import require
from .designer import compile_design, static_pixels

WEIGHTS = {"low": 1, "normal": 3, "high": 9}


class Renderer:
    def __init__(self, spec, size, points, counts, colors, levels, master, starts, edits):
        self.spec, self.size, self.points, self.counts = spec, size, points, counts
        self.power = (master*255+50)//100
        self.rows = []
        cache = {}
        for bulb in range(1,size+1):
            replacement,level = edits.get(bulb,(None,100))
            zone = spec["zones"][bisect_right(starts,bulb)-1]
            key = replacement,level*zone
            if key not in cache:
                cache[key] = tuple(dim(c if replacement is None else replacement,l*level*zone)
                                   for c,l in zip(colors,levels))
            self.rows.append(cache[key])
        self.expected = [scale(dim(colors[0],levels[0]*spec["zones"][bisect_right(starts,b)-1]*100),
                               self.power) for b in range(1,size+1)]

    def render(self,pattern):
        return [row[i] for row,i in zip(self.rows,pattern,strict=True)]

    def pattern(self,choice):
        require(self.points and len(self.counts)>=2,"Choose at least two colors and save a roof anchor.")
        if choice=="exact":
            return peaks(self.size,self.points,self.counts)
        require(type(choice) is dict and set(choice) in ({"phase","gaps"},{"phase","gaps","extra"}),"Select a valid motif.")
        gaps=choice["gaps"]
        require(type(gaps) is list and 1<=len(gaps)<=30//len(self.counts),"Check motif length.")
        front=[i for i,n in enumerate(self.counts[:-1]) for _ in range(n)]
        unit=[]
        extra=integer(choice.get("extra",0),0,min(2,len(gaps)))
        for j,length in enumerate(gaps):
            if j<extra:
                unit.append(0)
            unit.extend(front)
            unit.extend([len(self.counts)-1]*integer(length,1,60))
        phase=integer(choice["phase"],0,len(unit)-1)
        return [unit[(i+phase)%len(unit)] for i in range(self.size)],[]

    def measure(self,frame):
        # Count actual accent bulbs on either side, excluding a bulb-centered apex.
        left=[0]
        for color,expected in zip(frame,self.expected):
            left.append(left[-1]+1 if color==expected and expected else 0)
        right=[0]*(self.size+1)
        for i in reversed(range(self.size)):
            if left[i+1]:
                right[i]=right[i+1]+1
        result=[]
        for a in self.spec["anchors"]:
            at=a["at"]
            mid=at//2
            gap=at%2
            l,r=left[mid-1+gap],right[mid]
            center=bool(l and r) if gap else bool(left[mid])
            target=(self.counts[0]+gap)//2
            error=abs(l-target)+abs(r-target)+abs(l-r)+4*(not center)
            result.append(dict(at=at,left=l,right=r,center=center,target=target,error=error,
                               priority=a.get("priority","normal")))
        return result


def candidates(renderer):
    """Simple rotations, alternating spacers and longer cycles with a corrective gap."""
    yield "exact"
    counts=renderer.counts
    base=sum(counts[:-1])
    fill=counts[-1]
    options=[fill+d for d in (0,-1,1,-2,2,-3,3,-4,4) if 1<=fill+d<=60]
    for gap in options:
        for phase in range(base+gap):
            yield dict(gaps=[gap],phase=phase)
    # Pin a first accent to each candidate center. Include both half-step roundings.
    order=sorted(renderer.spec["anchors"],key=lambda a:(-WEIGHTS[a.get("priority","normal")],a["at"]))
    # Widen the first one or two accents where parity needs an extra center bulb.
    widths=[0,1,2] if any((a["at"]+counts[0]+1)%2 for a in order) else [0]
    for n in range(1,30//len(counts)+1):
        for gap in options:
            for extra in widths:
                if extra>n or (extra==0 and (gap==fill or n==1)):
                    continue
                gaps=[gap]+[fill]*(n-1)
                period=n*(base+fill)+gap-fill+extra
                phases=set()
                for a in order[:8]:
                    for j,start in enumerate((0,base+gap+int(extra>0))[:n]):
                        width=counts[0]+int(j<extra)
                        for rounding in (0,1):
                            phase=(start-(a["at"]-width-1+rounding)//2)%period
                            if phase not in phases:
                                phases.add(phase)
                                yield dict(gaps=gaps,phase=phase,extra=extra)


def search(doc,draft):
    r=prepare(doc,draft)
    require(r.spec["alignment"]=="optimized" and "choice" not in r.spec and r.points
            and len(r.counts)>=2,"Choose two or more colors and save at least one anchor.")
    limit=min(1200,450000//r.size,100000//len(r.points))
    best=[]
    tested=0
    scaled=lru_cache(maxsize=4096)(lambda rgb:scale(rgb,r.power))
    for index,choice in enumerate(islice(candidates(r),limit)):
        tested+=1
        try:
            pattern,_=r.pattern(choice)
        except LibraryError:
            if choice=="exact":
                continue
            raise
        base=r.render(pattern)
        pixels=static_pixels(base)
        if len(pixels)>30:
            continue
        frame=[scaled(c) for c in base]
        if len(set(frame))<2 or any(frame==item[1] for item in best):
            continue
        details=r.measure(frame)
        loss=sum(WEIGHTS[p["priority"]]*p["error"] for p in details)
        # Mean absolute gap deviation in hundredths of a bulb. Exact is scored
        # using the actual interior spacing of its redistributed palette.
        if choice=="exact":
            from itertools import groupby
            gaps=[sum(1 for _ in run) for color,run in groupby(pattern) if color==len(r.counts)-1]
            if pattern[0]==len(r.counts)-1:
                gaps=gaps[1:]
            if pattern[-1]==len(r.counts)-1:
                gaps=gaps[:-1]
        else:
            gaps=choice["gaps"]
        deviation=round(100*sum(abs(n-r.counts[-1]) for n in gaps)/max(1,len(gaps)))
        key=(loss,deviation,len(pixels),index)
        best.append((key,frame,choice))
        best.sort(key=lambda item:item[0])
        del best[3:]
    results=[]
    for (loss,deviation,segments,_),frame,choice in best:
        selected=dict(draft,architecture=dict(r.spec,choice=choice))
        _,report=compile_design(doc,selected)
        require(report["compatible"] and report["frame"]==frame and report["segments"]==segments,
                "The compiled pattern differs from the selected preview.")
        results.append(dict(choice=choice,loss=loss,deviation=deviation/100,segments=segments,
                            frame=frame,alignment=report["alignment"]))
    return dict(options=results,tested=tested,limit=limit)
