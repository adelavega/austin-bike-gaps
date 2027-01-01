"""Data files for the bikeway pages: streets, options and curb-level ground for each area.

    python -m atx_bike.greenways.area_page grover     # after area_options grover

Each map is turned so its route runs as straight up the screen as it can, north end first. Units are feet.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import geopandas as gpd
import numpy as np
import shapely

from atx_bike.greenways.area_model import CASES, HOME, Route, model
from atx_bike.greenways.area_net import AREAS
from atx_bike.greenways.area_options import OPTIONS, setup
from atx_bike.greenways.diverter_net import FT
from atx_bike.greenways.diverter_page import Frame, curbs, ground, ints, rows

OUT = Path("data/outputs/greenways/five_streets")
CROSSINGS = {"wilson": ["W Oltorf at Wilson"], "nwhills": ["RM 2222 at Highland Hills Cir", "Balcones at Parkcrest"]}  # in the order of route_parts.geojson


def lean(line):
    """How far the route leans east of north, in degrees: the turn that makes it narrowest on the page."""
    p = np.array([c for g in shapely.get_parts(line) for c in g.segmentize(200).coords])
    p = p - p.mean(0)
    d = p[p[:, 1].argmax()] - p[p[:, 1].argmin()]
    start = np.degrees(np.arctan2(d[0], d[1]))
    t = start + np.arange(-40, 41)
    width = [np.ptp(p[:, 0] * np.cos(np.radians(a)) - p[:, 1] * np.sin(np.radians(a))) for a in t]
    return float(t[int(np.argmin(width))])


def corners(m, R):
    """Streets met along the route: feet from the start, name, and whether it is a big street."""
    s, inc = m.s, m.T["inc"]
    on = set(s.name.values[R.seg])
    out = []
    for at, n in zip(R.at, R.path):
        for i in inc.get(n, []):
            if s.name[i] and s.name[i] not in on and (not out or all(x[1] != s.name[i] for x in out[-3:])):
                out.append([int(at), s.name[i], int(m.rank[i] >= 4)])
    return out


def marks(area, F):
    """New big-street crossings on the route: where they are on the page, and a name for each."""
    g = gpd.read_file("research/greenways/route_parts.geojson").to_crs(FT)
    g = g[(g["what"] == "crossing") & (g["name"] == AREAS[area]["route"])]
    names = CROSSINGS.get(area, [])
    assert len(g) == len(names), f"{area}: {len(g)} crossings on the map, {len(names)} named here"
    return [[round(q.x), round(q.y), name] for q, name in zip((F.geom(x) for x in g.geometry), names)]


def write(area):
    m = model(area)
    s = m.s
    out = OUT / area
    got = json.loads((HOME / area / "options.json").read_text())
    R0 = Route(m)
    line = lambda R: shapely.line_merge(shapely.union_all(s.geometry.values[R.seg]))
    base = line(R0)
    F = Frame(None, o=base.centroid.coords[0], turn=lean(base))
    routes = {k: setup(m, o)[0] for k, o in OPTIONS[area].items()}
    every = shapely.union_all([line(R) for R in [R0, *routes.values()]])
    P = SimpleNamespace(m=m)
    for reach in (850, 700, 600):  # feet of detail on each side; less on the long routes, to keep the file small for phones
        w = F.geom(every.buffer(reach))
        g = ground(P, F, w, HOME / area, out)
        if (out / "ground.json").stat().st_size < 1.2e6:
            break
    on = sorted({int(b) for R in [R0, *routes.values()] for b in R.blocks} | {x["block"] for k in routes for x in got[k]["spots"] if x["kind"] == "full"})
    cb = curbs(P, F, g[g.k == "r"].geometry, on, w=w, most=56)
    units = np.round(m.z.units.values).astype(int)
    dist = s.geometry.interpolate(0.5, normalized=True).distance(every).values
    recs = []
    for i, r in enumerate(s.itertuples()):
        rec = {"n": r.name, "b": int(r.block), "h": int(r.half), "k": 4 if m.rank[i] >= 4 else (1 if dist[i] < 1500 else 2), "g": int(r.gate != ""), "ow": int(r.ow), "u": int(units[i]), "m": round(r.m, 1), "f": int(dist[i] > 2200), "p": ints(F.geom(r.geometry).simplify(1.5).coords)}
        if np.isfinite(m.width[i]):
            rec["w"] = int(m.width[i])
        if m.humps0[i] > 0:
            rec["q"] = round(float(m.humps0[i]), 2)
        if int(r.block) in cb and r.half != 2:
            rec["c"] = cb[int(r.block)]
        recs.append(rec)
    rows(out / "streets.json", recs)
    b = F.geom(base).bounds
    lines = [{"area": area, "marks": marks(area, F), "turn": round(np.degrees(np.arctan2(-F.R[0, 1], F.R[0, 0]))), "box": [round(v) for v in b], "homes": [int(x) for x in m.homes], "today": {c: got["today"][c]["v"] for c in CASES}}]
    for k, R in routes.items():
        o = got[k]
        rec = {"key": k, **{q: o[q] for q in ("name", "pick", "spots", "plan", "cost", "seg", "fwd", "at", "kind", "now")}, "cross": corners(m, R)}
        for c in CASES:
            rec[c] = o[c]
        lines.append(rec)
    rows(out / "plans.json", lines)
    print(area, "turn", lines[0]["turn"], "box", lines[0]["box"], "blocks with curbs", len(cb), "of", len(on))


if __name__ == "__main__":
    write(sys.argv[1])
