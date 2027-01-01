#!/usr/bin/env python3
"""Build the data behind the spending map on the landing page, and label every street on the gap map.

    PYTHONPATH=src python scripts/20_build_spending_map.py            # projects, gaps and labels (~10 s)
    PYTHONPATH=src python scripts/20_build_spending_map.py --streets  # also the detailed streets for zooming in (~40 s)

Inputs:
  - research/one_list.csv             the ranked spending list (atx_bike.greenways.together)
  - research/gap_status.csv           where every gap stands in it, and why (atx_bike.greenways.gaps)
  - research/greenways/routes.geojson the eleven Neighborhood Bikeways
  - the street network and City layers under data/

Outputs:
  - docs/spending-map/data.js         city outline, water, freeways, projects and the worst gaps
  - docs/spending-map/streets.js      detailed streets in 3 km tiles, loaded after the page is up
  - docs/map.html                     the ``SPEND_STATUS`` line: gap -> where it stands
  - docs/data/gap_status.csv
  - research/greenways/route_parts.geojson   new and existing parts, street names and crossings for each bikeway's page
                                             (read by scripts/19_build_spending_and_bikeways.py)

The page itself is docs/index.html, with docs/spending-map/map.js and map.css. They are edited by hand.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from atx_bike.config import load_config
from atx_bike.packages import corrections as cr
from atx_bike.spatial import load_austin_boundary

ROOT = Path(__file__).resolve().parents[1]
RESEARCH, DOCS = ROOT / "research", ROOT / "docs"
OUT = DOCS / "spending-map"
BUDGETS = (5, 10, 15, 25, 40, 999)
WORST = 300                    # how many of the worst gaps go on the map
START = 25.124                 # percent of commutes up to 5 miles with an easy ride once current construction is done
COMMUTERS = 127_703
PLACES = {"Downtown": (-97.7431, 30.2672), "The Domain": (-97.7253, 30.4020), "Airport": (-97.6664, 30.1975), "Slaughter Ln": (-97.7894, 30.1716), "Lakeline": (-97.7936, 30.4722)}
SHORT = dict(Street="St", Road="Rd", Drive="Dr", Lane="Ln", Boulevard="Blvd", Avenue="Ave", Parkway="Pkwy", Trail="Trl", Court="Ct", Place="Pl", Circle="Cir", Terrace="Ter", Highway="Hwy", Cove="Cv")
SIDE = dict(North="N", South="S", East="E", West="W")

CFG = load_config()
AUSTIN = load_austin_boundary(CFG).to_crs(CFG.metric_crs).geometry.iloc[0]
X0, Y0, X1, Y1 = AUSTIN.bounds


def path(gs, tol: float = 2, unit: float = 1, *, close: bool = False, least: float = 0) -> str:
    """SVG path data in whole steps of ``unit`` meters from the city's top left corner."""
    g = shapely.union_all(np.atleast_1d(np.asarray(gs, object)))
    parts = [r for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" for r in (p.exterior, *(h for h in p.interiors if h.length > 2500))] if close else list(getattr(shapely.line_merge(g), "geoms", [shapely.line_merge(g)]))
    out = []
    for p in parts:
        if p.length < least:
            continue
        a = shapely.get_coordinates(p.simplify(tol))
        a = (np.column_stack([a[:, 0] - X0, Y1 - a[:, 1]]) / unit).round().astype(int)
        d = np.diff(a, axis=0)
        d = d[d.any(axis=1)]
        if len(d):
            out.append(f"M{a[0][0]} {a[0][1]}l" + " ".join(f"{i} {j}" for i, j in d).replace(" -", "-") + ("z" if close else ""))
    return "".join(out)


def spot(gs) -> list[int]:
    """Middle and size, in map units of 10 m."""
    b = shapely.total_bounds(gs)
    return [round(((b[0] + b[2]) / 2 - X0) / 10), round((Y1 - (b[1] + b[3]) / 2) / 10), round(max(b[2] - b[0], b[3] - b[1]) / 10)]


def base() -> dict:
    """City outline, lakes, freeways and a few place names."""
    read = lambda f: gpd.read_parquet(CFG.raw_dir / "coa" / f).to_crs(CFG.metric_crs)
    box = AUSTIN.envelope.buffer(1500)
    lakes = shapely.make_valid(read("lakes.parquet").geometry.union_all()).buffer(8).buffer(-8).intersection(box)
    st = read("asmp_street_network.parquet")
    fast = st[(st["STREET_LEVEL"] == 5) & ~st["NAME"].fillna("").str.upper().str.contains("RAMP|TURNAROUND|FRONTAGE|SVRD")]
    fast = shapely.line_merge(fast.geometry.union_all().intersection(box))
    pt = gpd.GeoSeries(gpd.points_from_xy([p[0] for p in PLACES.values()], [p[1] for p in PLACES.values()]), crs=4326).to_crs(CFG.metric_crs)
    return {"w": round((X1 - X0) / 10), "h": round((Y1 - Y0) / 10), "city": path([AUSTIN], 60, 10, close=True, least=1500), "lake": path([lakes], 9, 10, close=True, least=900),
            "fw": path([g for g in fast.geoms if g.length >= 300], 6), "at": {k: [round((p.x - X0) / 10), round((Y1 - p.y) / 10)] for k, p in zip(PLACES, pt)}}


def network(P, cols=()) -> gpd.GeoDataFrame:
    e = gpd.read_parquet(CFG.processed_dir / "austin_network_edges.parquet", columns=["edge_id", *cols, "geometry"]).to_crs(CFG.metric_crs)
    return e.set_index("edge_id").loc[P.edge_id].reset_index()


def projects(P, geo) -> list[dict]:
    routes = gpd.read_file(RESEARCH / "greenways/routes.geojson").set_index("name")
    links = gpd.read_parquet(CFG.outputs_dir / "greenways" / "links.parquet").to_crs(CFG.metric_crs).set_index("link_id")
    metric = routes.geometry.to_crs(CFG.metric_crs)
    eid = pd.Series(np.arange(len(P.edge_id)), index=P.edge_id.astype(str))
    out = []
    for r in csv.DictReader((RESEARCH / "one_list.csv").open(encoding="utf-8")):
        lane = r["kind"] == "protected lane"
        x = dict(k="l" if lane else "q", s=r["name"], a=r["from"], b=r["to"], m=round(float(r["miles"]), 2), c=float(r["cost_musd"]), r=float(r["running_cost_musd"]), n=round(float(r["more_easy_commuters"])),
                 t=r["work"], q=r["question_or_catch"])
        if lane:
            g = geo[np.isin(P.edge_unit, [int(u) for u in r["units"].split()])]
            assert len(g), r["name"]
            x |= dict(p=path(g), o=spot(g))
        else:
            q, whole = routes.loc[r["name"]], metric[r["name"]]
            new = [*geo[eid.reindex((q.streets_built or "").split()).dropna().astype(int)], *links.geometry.reindex((q.links_built or "").split()).dropna()]
            x |= dict(p=path(new), o=spot([whole]), e=path([whole.difference(shapely.union_all(new).buffer(12))], least=40))
        out.append(x)
    return out


def route_pages(P, geo) -> None:
    """For the page of each bikeway: which part is new, which is there already, street names and new crossings."""
    routes = gpd.read_file(RESEARCH / "greenways/routes.geojson").set_index("name")
    links = gpd.read_parquet(CFG.outputs_dir / "greenways" / "links.parquet").to_crs(CFG.metric_crs).set_index("link_id")
    metric = routes.geometry.to_crs(CFG.metric_crs)
    eid = pd.Series(np.arange(len(P.edge_id)), index=P.edge_id.astype(str))
    e = network(P, ("name", "highway"))
    e = e[e["name"].notna()]
    big = e["highway"].astype(str).str.contains("trunk|primary|secondary|tertiary")
    rows = []
    for name, q in routes.iterrows():
        whole = metric[name]
        new = shapely.union_all([*geo[eid.reindex((q.streets_built or "").split()).dropna().astype(int)], *links.geometry.reindex((q.links_built or "").split()).dropna()])
        rows.append({"name": name, "what": "build", "text": "", "geometry": shapely.line_merge(new).simplify(2)})
        there = [g for g in shapely.get_parts(whole.difference(new.buffer(12))) if g.length > 40]
        if there:
            rows.append({"name": name, "what": "there", "text": "", "geometry": shapely.MultiLineString(there).simplify(2)})
        rows += [{"name": name, "what": "crossing", "text": "", "geometry": shapely.Point(*map(float, p.split(",")))} for p in (q.signals_built or "").split()]
        # names: the route's own streets first, then the big streets around it, each where there is room
        on, near, used = whole.buffer(15), whole.buffer(650), []
        own = e[e.within(on)].assign(size=lambda d: d.length).groupby("name")["size"].sum().sort_values(ascending=False)
        around = e[big & e.intersects(near) & ~e["name"].isin(own.index)].assign(size=lambda d: d.length).groupby("name")["size"].sum().sort_values(ascending=False)
        for s in [*own[own > 250].index[:5], *around.index[:12]]:
            g = shapely.line_merge(shapely.union_all(e.loc[e["name"] == s].geometry.values).intersection(on if s in own.index else near))
            p = max(shapely.get_parts(g), key=lambda p: p.length).interpolate(0.5, normalized=True)
            if all(p.distance(o) > max(350, whole.length / 9) for o in used) and len(used) < 9:
                used.append(p)
                rows.append({"name": name, "what": "label", "text": short(str(s)), "geometry": p})
    f = RESEARCH / "greenways/route_parts.geojson"
    f.unlink(missing_ok=True)
    gpd.GeoDataFrame(rows, crs=CFG.metric_crs).to_crs(4326).to_file(f, driver="GeoJSON", COORDINATE_PRECISION=5)
    print(f"[SpendingMap] Wrote {f.relative_to(ROOT)} ({f.stat().st_size / 1e3:.0f} KB)")


def money(c: float) -> str:
    return f"${c * 1000:,.0f}k" if c < 0.995 else f"${c:.1f}M"


def reason(r) -> str:
    """One or two plain sentences on where a gap stands."""
    mi, c, w = r.miles, r.cost_musd, r.why_this_price
    if r.status == "building":
        return "Already finished or under construction, so it needs no new money."
    if r.status == "rail":
        return "Held back. Light rail or the I-35 project will rebuild this street, so a bike lane built now could be torn out."
    if r.status == "bridge":
        return "Left out because the Pfluger bike bridge is right beside it."
    if r.status == "noplan":
        return "Not in the City's Bike Plan. Our spending list only picks from streets the plan already names."
    if pd.isna(r.commuters):
        return "We have not yet measured what it would add on its own."
    few = "fewer than 50" if r.commuters < 50 else f"about {round(r.commuters, -1):,.0f}"
    if r.treatment_class != 6:
        return f"Cheap enough to build, at about {money(c)}. On its own it would give an easy ride to {few} more commuters, too few to make the list."
    n = re.search(r"([\d,]+) vehicles", w)
    cars = f"{round(float(n[1].replace(',', '')), -3):,.0f}" if n else ""
    if "mph is too fast" in w:
        why = f"At {w.split()[0]} mph, it needs a separate path behind the curb"
    elif "too narrow" in w:
        why = "The street is too narrow for bike lanes, so it needs a separate path behind the curb"
    elif "no traffic count" in w:
        why = "It has no spare width, and no traffic count to show a lane could go, so we price a separate path behind the curb"
    elif "over the lane-removal cap" in w:
        why = f"It has no spare width, and about {cars} cars a day is too many to take out a lane. It needs a separate path behind the curb"
    else:
        why = "It carries more than 25,000 cars a day, so it needs a separate path behind the curb"
    end = f"That costs about {money(c)} for {mi:.1f} miles and would give an easy ride to {few} more commuters."
    return f"{why}. {end}" + (" At a quick-build price it would make the first $40M." if r.status == "cost" else " Even at a quick-build price it would miss the first $40M.")


def gaps(P, geo, st: pd.DataFrame) -> list[dict]:
    """The worst gaps that are not on the list."""
    out = []
    for r in st.head(WORST)[lambda x: ~x["status"].isin(["first", "second", "later"])].itertuples():
        g = geo[np.isin(P.edge_unit, np.flatnonzero((P.units["segment_id"] == r.segment_id).to_numpy()))]
        out.append(dict(i=r.segment_id, n=r.gap_rank, s=r.street, st=r.status, w=reason(r), p=path(g), o=spot(g)))
    return out


def tiers(L: list[dict]) -> list[list]:
    t = []
    for b in BUDGETS:
        q = [x for x in L if x["r"] <= b]
        n = sum(x["n"] for x in q)
        t.append([b, len(q), sum(x["k"] == "l" for x in q), sum(x["k"] == "q" for x in q), round(sum(x["m"] for x in q)), n, round(START + 100 * n / COMMUTERS)])
    return t


def short(s: str) -> str:
    """West 38th Street -> W 38th St. Leaves names like West Avenue or North Street alone."""
    w = s.split()
    if len(w) > 2 and w[0] in SIDE:
        w[0] = SIDE[w[0]]
    if len(w) > 1:
        w[-1] = SHORT.get(w[-1], w[-1])
    return " ".join(w)


def streets(P) -> None:
    """Every street for the zoomed-in map, in 3 km tiles with one name per street and tile."""
    e = network(P, ("name", "highway"))
    hw = e["highway"].astype(str)
    big = hw.str.contains("trunk|primary|secondary|tertiary")
    e["kind"], e["big"] = np.select([big, hw.str.contains("residential|unclassified|living")], ["m", "l"], ""), big
    e = e[e["kind"] != ""]
    c = e.geometry.interpolate(0.5, normalized=True)
    e["tile"] = ((c.x - X0) // 3000).astype(int).astype(str) + "_" + ((Y1 - c.y) // 3000).astype(int).astype(str)
    tiles = []
    for _, t in e.groupby("tile"):
        b = t.total_bounds
        row = {"b": [int((b[0] - X0) / 10) - 1, int((Y1 - b[3]) / 10) - 1, int((b[2] - X0) / 10) + 1, int((Y1 - b[1]) / 10) + 1]}
        row |= {k: path(g.geometry.values, *((8, 2) if k == "l" else (3, 1))) for k, g in t.groupby("kind")}
        n = []
        for (s, main), g in t[t["name"].notna()].groupby(["name", "big"]):
            m = shapely.line_merge(shapely.union_all(g.geometry.values))
            m = max(getattr(m, "geoms", [m]), key=lambda p: p.length)
            if m.length > 150:
                q = m.interpolate(0.5, normalized=True)
                n.append([short(str(s)), int((q.x - X0) / 10), int((Y1 - q.y) / 10), int(main), m.length])
        row["n"] = [i[:4] for i in sorted(n, key=lambda i: (-i[3], -i[4]))]
        tiles.append(row)
    f = OUT / "streets.js"
    f.write_text("addStreets(" + json.dumps(tiles, separators=(",", ":")).replace('},{"b"', '},\n{"b"') + ");\n", encoding="utf-8")
    print(f"[SpendingMap] Wrote {f.relative_to(ROOT)} ({f.stat().st_size / 1e6:.2f} MB, {len(tiles)} tiles)")


def label_gap_map(st: pd.DataFrame) -> None:
    """Tell the gap map where each of its streets stands: [status, place on the list]."""
    f = DOCS / "map.html"
    s = f.read_text(encoding="utf-8")
    line = "const SPEND_STATUS = " + json.dumps({r.segment_id: [r.status, int(r.list_place)] if r.list_place != "" else [r.status] for r in st.itertuples()}, separators=(",", ":")) + ";"
    s, n = re.subn(r"^const SPEND_STATUS = .*;$", lambda _: line, s, flags=re.M)
    assert n == 1, "docs/map.html needs one SPEND_STATUS line"
    f.write_text(s, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    P, _ = cr.load(keep_rail=True)
    geo = network(P).geometry.values
    st = pd.read_csv(RESEARCH / "gap_status.csv", keep_default_na=False, na_values={"commuters": [""]})      # worst first
    L = projects(P, geo)
    worst = st["status"].head(WORST).value_counts()
    D = base() | {"t": tiers(L), "start": round(START), "worst": {k: int(n) for k, n in worst.items()}, "list": L, "gaps": gaps(P, geo, st)}
    f = OUT / "data.js"
    f.write_text("const D=" + json.dumps(D, separators=(",", ":"), ensure_ascii=False).replace('},{"k"', '},\n{"k"').replace('},{"i"', '},\n{"i"') + ";\n", encoding="utf-8")
    print(f"[SpendingMap] Wrote {f.relative_to(ROOT)} ({f.stat().st_size / 1e3:.0f} KB): {len(L)} projects, {len(D['gaps'])} of the {WORST} worst gaps not on the list")
    for t in D["t"]:
        print("  ", t)
    route_pages(P, geo)
    if "--streets" in sys.argv:
        streets(P)
    label_gap_map(st)
    shutil.copy2(RESEARCH / "gap_status.csv", DOCS / "data" / "gap_status.csv")


if __name__ == "__main__":
    main()
