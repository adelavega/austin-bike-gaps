#!/usr/bin/env python3
"""Build the data behind the spending map on the landing page, and label every street on the gap map.

    PYTHONPATH=src python scripts/20_build_spending_map.py            # projects, gaps and labels (~10 s)
    PYTHONPATH=src python scripts/20_build_spending_map.py --streets  # also the detailed streets for zooming in (~40 s)

Inputs:
  - research/one_list.csv             the ranked spending list (atx_bike.greenways.together)
  - research/gap_status.csv           where every gap stands in it, and why (atx_bike.greenways.gaps)
  - research/funded_projects.csv      City projects that likely have money already, and not_funded_projects.csv, the ones that do not (atx_bike.greenways.funded)
  - research/high_cost_projects.csv   left-out projects that only their price keeps off the list (atx_bike.greenways.gaps big)
  - research/off_aaa_map.csv          projects mostly missing from the City's AAA map (atx_bike.greenways.city_maps)
  - research/greenways/routes.geojson the Neighborhood Bikeways
  - the street network and City layers under data/

Outputs:
  - docs/spending-map/data.js         city outline, water, freeways, projects and the worst gaps
  - docs/spending-map/streets.js      detailed streets in 3 km tiles, loaded after the page is up
  - docs/map.html                     the ``SPEND_STATUS`` line: gap -> where it stands
  - docs/data/gap_status.csv
  - research/greenways/route_parts.geojson   new and existing parts, street names and crossings of each bikeway
                                             (atx_bike.greenways.area_page reads the crossings)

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
from atx_bike.greenways import city_plan, funded
from atx_bike.packages import corrections as cr
from atx_bike.packages import traffic
from atx_bike.packages.buildability import Assume, parse_section
from atx_bike.spatial import load_austin_boundary

ROOT = Path(__file__).resolve().parents[1]
RESEARCH, DOCS = ROOT / "research", ROOT / "docs"
OUT = DOCS / "spending-map"
BUDGETS = (5, 10, 15, 25, 40, 999)
WORST = 300                    # how many of the worst gaps go on the map
TODAY = 25.124                 # percent of commutes up to 5 miles with an easy ride once current construction is done
START = 27.875                 # the same once the City projects that likely have money are built too (printed by ``together write``)
COMMUTERS = 127_703
PLACES = {"Downtown": (-97.7431, 30.2672), "The Domain": (-97.7253, 30.4020), "Airport": (-97.6664, 30.1975), "Slaughter Ln": (-97.7894, 30.1716), "Lakeline": (-97.7936, 30.4722)}
SHORT = dict(Street="St", Road="Rd", Drive="Dr", Lane="Ln", Boulevard="Blvd", Avenue="Ave", Parkway="Pkwy", Trail="Trl", Court="Ct", Place="Pl", Circle="Cir", Terrace="Ter", Highway="Hwy", Cove="Cv")
SIDE = dict(North="N", South="S", East="E", West="W")
NUMBER = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}
A = Assume()                   # the width and traffic rules behind each street's treatment
BORDER = {"six lanes": 25_000, "median": 20_000, "no median": 28_000}     # cars a day up to which a ruled-out road diet is borderline. Barton Springs Rd, a City pilot, had 26,000 to 28,000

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


def busy(w: str) -> str:
    """The traffic count inside a reason, rounded for reading."""
    n = re.search(r"([\d,]+) vehicles", w)
    return f"{round(float(n[1].replace(',', '')), -3):,.0f}" if n else ""


def off_street(units: pd.DataFrame) -> str:
    """Why a street needs a path behind the curb, as the start of a sentence: the reason that holds for most of its length."""
    path_, rows = "it needs a separate path behind the curb", []
    for r in units.itertuples():
        w, s = str(r.treatment_reason), parse_section(r.cross_section)
        n = re.search(r"([\d,]+) vehicles", w)
        cars = float(n[1].replace(",", "")) if n else 0.0
        size, kind, say = cars, "over", f"It carries more than 25,000 cars a day, so {path_}"
        if "mph is too fast" in w:
            size = float(w.split()[0])
            kind, say = "fast", f"At {size:.0f} mph, {path_}"
        elif "too narrow" in w:
            size = float(w.split()[0])
            kind, say = "narrow", f"The street is only {size:.0f} feet wide, too narrow for bike lanes, so {path_}"
        elif "no traffic count" in w:
            kind, say = "count", "It has no spare width, and no traffic count to show a lane could go, so we price a separate path behind the curb"
        elif w == cr.SHOULDERS:
            kind, say = "bridge", "The Williamson Creek bridge is wide enough for bike lanes behind posts or a curb, and all four car lanes stay. The shoulders get narrow at the north end, so the car lanes would shift into the unused strip between them. Only the 500 feet or so south of it need a path behind the curb"
        elif w.startswith("six car lanes"):
            kind, say = "six", f"It has six car lanes and about {round(cars, -3):,.0f} cars a day. We found no Austin street where the City has taken six lanes down to four, so {path_}"
        elif w.startswith("room for a road diet"):
            kind, say = "diet", f"About {round(cars, -3):,.0f} cars a day is too many to take out a car lane here, so {path_}"
            if cars < cr.DIET_CARS:                                            # ``corrections.SAME_JOB``
                say = "The rest of this street carries too many cars to take out a lane, and it would be built as one job, so we price a separate path behind the curb here too"
        elif "over the lane-removal cap" in w or w.startswith("no spare width"):
            kind, say = "busy", f"It has no spare width, and about {round(cars, -3):,.0f} cars a day is too many to take out a lane. So {path_}"
            if s and cars <= 25000:
                stay, turn = {3: 2, 4: 2, 5: 2, 6: 4, 7: 4, 8: 6}.get(s["nT"], s["nT"]), max(s["nC"], 0 if s["med"] or s["one_way"] else 1)
                room, need = r.pavement_width_ft - 10 * stay - 10 * turn, 7 if s["one_way"] else 14
                limit = stay * (A.diet_4u if s["nT"] <= 4 and not (s["nC"] or s["med"] or s["one_way"]) else A.diet_other)
                if room < need:
                    size, kind = r.pavement_width_ft, "width"
                    if stay == s["nT"]:
                        say = f"The street is {size:.0f} feet wide. Keeping {NUMBER[stay]} car lanes{' and a turn lane' if turn else ''} leaves about {room:.0f} feet for bikes, and protected lanes need about {need}. So {path_}"
                    else:
                        say = f"The street is {size:.0f} feet wide. Taking it from {NUMBER[s['nT']]} car lanes to {NUMBER[stay]}{' and a turn lane' if turn else ''} would leave about {room:.0f} feet for bikes, and protected lanes need about {need}. So {path_}"
                elif cars > limit:
                    say = f"It has no spare width, and about {round(cars, -2 if cars < limit + 1000 else -3):,.0f} cars a day is {'just ' if cars < limit + 2500 else ''}over our limit of {limit:,.0f} for taking out a lane here. So {path_}"
        rows.append((kind, size, r.miles, say))
    d = pd.DataFrame(rows, columns=["kind", "size", "mi", "say"])
    d = d[d["kind"] == d.groupby("kind")["mi"].sum().idxmax()].sort_values("size")
    return d["say"].iloc[int((d["mi"].cumsum() >= d["mi"].sum() / 2 - 1e-9).argmax())]


def maybe_diet(units: pd.DataFrame) -> pd.Series:
    """The blocks with room for a road diet and too many cars for one (``corrections.no_diet``), but not by much: up to ``BORDER``."""
    why = units["treatment_reason"]
    six, room_for_one = why.str.startswith("six car lanes"), why.str.startswith("room for a road diet")
    top = [BORDER["six lanes" if a else "median" if (parse_section(c) or {}).get("med") else "no median"] for a, c in zip(six, units["cross_section"])]
    return (six | room_for_one) & (units["aadt"] <= top)


def close_call(units: pd.DataFrame) -> str:
    """What would let bike lanes fit inside the street after all, if that takes only a small step past our rules. Empty if it does not.

    ``class_loose`` is the treatment under looser rules: a foot less per bike lane, a two-way lane on one side anywhere, and a third more cars per lane.
    That was worked out on the old traffic counts, so the cars are checked again here. Streets with room for a road diet but too many cars go by ``maybe_diet``."""
    why, mi = units["treatment_reason"], units["miles"]
    if mi[why.str.contains("^(?:six car lanes|room for a road diet)")].sum() > mi.sum() / 2:
        return "there is room for a road diet, and a traffic study could show that one works" if mi[maybe_diet(units)].sum() >= 0.75 * mi.sum() else ""
    rows = []
    for r in units[units["class_loose"].between(2, 5) & (units["aadt"] <= 25000) & ~why.str.contains("too fast")].itertuples():
        s = parse_section(r.cross_section)
        if not s:
            continue
        stay, turn = {3: 2, 4: 2, 5: 2, 6: 4, 7: 4, 8: 6}.get(s["nT"], s["nT"]), max(s["nC"], 0 if s["med"] or s["one_way"] else 1)
        limit = A.diet_4u if s["nT"] <= 4 and not (s["nC"] or s["med"] or s["one_way"]) else A.diet_other
        room, now, per = r.pavement_width_ft - 10 * stay - 10 * turn, r.pavement_width_ft - 10 * s["nT"] - 10 * s["nC"], r.aadt / stay
        if now < 10 and per > limit * 4 / 3:
            continue
        rows.append(("keep" if now >= 10 else "side" if 10 <= room < 14 and per <= limit else "cars" if room >= 14 else "other", r.miles, room, per, limit))
    d = pd.DataFrame(rows, columns=["kind", "mi", "room", "per", "limit"])
    share = d["mi"].sum() / mi.sum()
    if share < 0.75:
        return ""
    kind = d.groupby("kind")["mi"].sum().idxmax()
    d = d[d["kind"] == kind]
    return ("on most of it, " if share < 0.95 else "") + {"keep": "a 10-foot two-way bike lane on one side would fit without taking out a car lane, if the car lanes were narrowed to 10 feet",
            "side": f"a two-way bike lane on one side, about {d['room'].min():.0f} feet wide, would fit in the space one car lane frees up",
            "cars": f"bike lanes would fit if each car lane that stays carried up to {np.ceil(d['per'].max() / 100) * 100:,.0f} cars a day. Our limit is {d['limit'].min():,.0f}",
            "other": "with bike lanes a foot narrower, or a few more cars in each lane that stays, they would fit in the street"}[kind]


def partly(units: pd.DataFrame) -> str:
    """For a street that is not borderline as a whole: how much of it is, if that is at least a fifth."""
    mi = float(units["miles"][maybe_diet(units)].sum())
    return f"Part of it is borderline: about {mi:.1f} miles have room for a road diet, and a traffic study could show that one works there" if mi >= 0.2 * units["miles"].sum() else ""


def street_facts(P) -> pd.DataFrame:
    """What the City's records say about each block: lanes, width, traffic, and the treatment and price we settled on."""
    b = pd.read_parquet(CFG.outputs_dir / "packages" / "buildability" / "units_buildability.parquet")
    b = b.assign(treatment_reason=cr.reasons(), aadt=traffic.cars().reindex(b.index))
    return b[["treatment_reason", "cross_section", "pavement_width_ft", "aadt", "class_loose"]].join(P.units["miles"]).join(cr.load(keep_rail=True)[1][["treatment_class", "cost"]])


def built(units: pd.DataFrame) -> tuple[str, str]:
    """How a lane project would be built: "in" the street or "off" it, by where most of the money goes, and a sentence or two on why."""
    k = units.groupby("treatment_class")["cost"].sum()
    off = k.get(6, 0) > k.sum() / 2 and not (units["treatment_reason"] == cr.SHOULDERS).all()          # the bridge: most of its length is in the street
    said, out = {}, []
    for c, q in sorted(units.groupby("treatment_class"), key=lambda x: -x[1]["cost"].sum()):
        w = str(q.sort_values("miles")["treatment_reason"].iloc[-1])
        m = re.match(r"(\d) to (\d) through lanes( plus a turn lane)?", w)
        fit = busy(w) not in ("", "0") and (float(busy(w).replace(",", "")) <= cr.DIET_CARS or str(q.sort_values("miles")["cross_section"].iloc[-1]).startswith("OW"))      # not for the ones kept by choice
        said[c] = {1: "Lower the speed limit and calm the traffic" + (". It already has painted lanes" if "striped" in w else ""),
                   2: "Put posts or a curb on the painted lane that is already there. No car lane goes away",
                   3: "Narrow the car lanes to make room for a protected lane. No car lane goes away",
                   4: f"Turn car lanes into protected bike lanes: {m[1]} lanes for cars become {m[2]}{m[3] or ''}" + (f". About {busy(w)} cars a day still fit" if fit else "") if m else "Turn the right-turn lane along each curb into a protected bike lane. All four through lanes stay" if "right-turn lane" in w else "Turn a car lane into protected bike lanes",
                   5: "Turn a parking lane into a protected bike lane",
                   6: off_street(q) if c == 6 else "",
                   7: "The City's data has no street width here, so we do not know the treatment yet. The price is a placeholder"}[c]
        out.append(said[c] + ".")
    text = out[0] if len(out) == 1 else " ".join(["Part of it:" if i else "Most of it:", t[0].lower() + t[1:] if not t.startswith("The City") else t][j] for i, t in enumerate(out[:2]) for j in (0, 1))
    return "off" if off else "in", text


def missing_from_aaa() -> dict[tuple[str, str], str]:
    """For each project mostly missing from the City's AAA map: how much of it is missing."""
    say = lambda on: "Not on the City's AAA map" if on < 0.05 else f"About {round(100 - 100 * on, -1):.0f}% missing from the City's AAA map"
    return {(r["street"], short(r["from"])): say(float(r["on_aaa_map"])) for r in csv.DictReader((RESEARCH / "off_aaa_map.csv").open(encoding="utf-8"))}


def projects(P, geo, plan) -> list[dict]:
    routes = gpd.read_file(RESEARCH / "greenways/routes.geojson").set_index("name")
    links = gpd.read_parquet(CFG.outputs_dir / "greenways" / "links.parquet").to_crs(CFG.metric_crs).set_index("link_id")
    metric = routes.geometry.to_crs(CFG.metric_crs)
    eid = pd.Series(np.arange(len(P.edge_id)), index=P.edge_id.astype(str))
    b, aaa = street_facts(P), missing_from_aaa()
    out = []
    for r in csv.DictReader((RESEARCH / "one_list.csv").open(encoding="utf-8")):
        lane = r["kind"] == "protected lane"
        x = dict(k="l" if lane else "q", s=r["name"], a=r["from"], b=r["to"], m=round(float(r["miles"]), 2), c=float(r["cost_musd"]), r=float(r["running_cost_musd"]), n=round(float(r["more_easy_commuters"])),
                 t=r["work"], q=r["question_or_catch"])
        if lane:
            ids = [int(u) for u in r["units"].split()]
            g = geo[np.isin(P.edge_unit, ids)]
            assert len(g), r["name"]
            how = built(b.loc[ids])
            x |= dict(y=how[0], h=how[1], p=path(g), o=spot(g))
            city, no = plan(shapely.union_all(g)), funded.why_not(r["name"], P.units.loc[ids, "miles"])
        else:
            q, whole = routes.loc[r["name"]], metric[r["name"]]
            new = [*geo[eid.reindex((q.streets_built or "").split()).dropna().astype(int)], *links.geometry.reindex((q.links_built or "").split()).dropna()]
            x |= dict(y="nb", h=r["work"], p=path(new), o=spot([whole]), e=path([whole.difference(shapely.union_all(new).buffer(12))], least=40))
            city, no = plan(whole), funded.why_not(r["name"], {})
        if city:
            x["cp"] = city_plan.sentence(city, x["y"] == "off")
            x["cn"] = city["name"]
        if no:
            x["cp"] = no                       # a City project without money for building says more than a place on the plan
        if (r["name"], short(r["from"])) in aaa:
            x["na"] = aaa[r["name"], short(r["from"])]
        out.append(x)
    return out


def route_pages(P, geo) -> None:
    """For the block-by-block models: which part is new, which is there already, street names and new crossings."""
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


SAFETY = {s for r in csv.DictReader((RESEARCH / "high_cost_projects.csv").open(encoding="utf-8")) if r.get("kept_for") == "safety" for s in r["segments"].split()}


def reason(r, units: pd.DataFrame) -> str:
    """One or two plain sentences on where a gap stands."""
    mi, c = r.miles, r.cost_musd
    if r.status == "building":
        return "Already finished or under construction, so it needs no new money."
    if r.status == "rail":
        return "Held back. Light rail or the I-35 project will rebuild this street, so a bike lane built now could be torn out."
    if r.status == "bridge":
        return "Left out because the Pfluger bike bridge is right beside it."
    if r.status == "frontage":
        return "Left out. This is a freeway frontage road, so TxDOT plans it along with the freeway."
    if r.status == "noplan":
        return "Not in the City's Bike Plan. Our spending list only picks from streets the plan already names."
    if pd.isna(r.commuters):
        return "We have not yet measured what it would add on its own."
    few = "fewer than 50" if r.commuters < 50 else f"about {round(r.commuters, -1):,.0f}"
    if r.treatment_class != 6:
        return f"Cheap enough to build, at about {money(c)}. On its own it would give an easy ride to {few} more commuters, too few to make the list."
    near = close_call(units)
    diet = units["treatment_reason"].str.contains("^(?:six car lanes|room for a road diet)").any()
    why = off_street(units) + (f". It is borderline: {near}" if near and diet else f". {partly(units)}" if not near and partly(units) else "")
    end = f"That costs about {money(c)} for {mi:.1f} miles and would give an easy ride to {few} more commuters."
    return f"{why}. {end}" + (" We keep it on the high-cost list for safety, as part of a longer project." if r.segment_id in SAFETY else " At a quick-build price it would make the first $40M." if r.status == "cost" else " Even at a quick-build price it would miss the first $40M.")


def gaps(P, geo, st: pd.DataFrame, plan) -> list[dict]:
    """The worst gaps that are neither on the list nor likely to have money already."""
    out, b = [], street_facts(P)
    for r in st.head(WORST)[lambda x: ~x["status"].isin(["first", "second", "later", "funded"])].itertuples():
        ids = np.flatnonzero((P.units["segment_id"] == r.segment_id).to_numpy())
        g = geo[np.isin(P.edge_unit, ids)]
        out.append(dict(i=r.segment_id, n=r.gap_rank, s=r.street, st=r.status, w=reason(r, b.loc[ids]), p=path(g), o=spot(g)))
        if r.status != "building" and (city := funded.why_not(r.street, P.units.loc[ids, "miles"]) or city_plan.sentence(plan(shapely.union_all(g)), b.loc[ids, "treatment_class"].mode()[0] == 6)):
            out[-1]["cp"] = city
    return out


def hurt_since(r) -> str:
    return f"Since 2021, {r['killed_or_seriously_hurt']} people walking, biking or scootering have been killed or seriously hurt along it, {r['killed']} of them killed"


def high_cost(P, geo, plan) -> list[dict]:
    """Projects that help many people and would be on the list if they did not need a path behind the curb. Most commuters first."""
    out, b, aaa = [], street_facts(P), missing_from_aaa()
    for r in csv.DictReader((RESEARCH / "high_cost_projects.csv").open(encoding="utf-8")):         # most commuters first. Their numbers on the maps follow this order
        ids = [int(u) for u in r["units"].split()]
        g, near = geo[np.isin(P.edge_unit, ids)], close_call(b.loc[ids])
        mi, c = float(r["miles"]), float(r["cost_musd"])
        why = f"{off_street(b.loc[ids])}. Lanes inside the street would cost about {money(0.6 * mi)}, and at that price it would make the first $40M."
        if r["kept_for"] == "safety":                                          # ``gaps.SAFETY``
            why = f"{off_street(b.loc[ids])}. It is here for safety. {hurt_since(r)}. On price alone it just misses our cutoff for this list."
        part = "" if near else partly(b.loc[ids])
        if near:
            why += f" But it is borderline: {near}."
        elif part:
            why += f" {part}."
        out.append(dict(s=r["street"], a=short(r["from"]), b=short(r["to"]), m=round(mi, 2), c=c, n=round(float(r["commuters"])), w=why, near=1 if near else 2 if part else 0, g=r["segments"].split(), p=path(g), o=spot(g)))
        if city := funded.why_not(r["street"], P.units.loc[ids, "miles"]) or city_plan.sentence(plan(shapely.union_all(g)), not near):
            out[-1]["cp"] = city
        if (r["street"], short(r["from"])) in aaa:
            out[-1]["na"] = aaa[r["street"], short(r["from"])]
    return out


def paid(P, geo, st: pd.DataFrame) -> list[dict]:
    """City projects that likely have money already. The line is the part our maps count as a gap."""
    out = []
    for r in funded.rows():
        ids = [int(u) for u in r["units"].split()]
        g = geo[np.isin(P.edge_unit, ids) & ~(P.edge_calm | P.edge_pipeline)]
        gap = [s.segment_id for s in st[st["status"] == "funded"].itertuples() if {int(u) for u in str(s.units).split()} & set(ids)]
        out.append(dict(s=r["street"], a=r["from"], b=r["to"], m=float(r["miles"]), n=int(r["commuters"]), h=r["builds"], w=r["stage"], c=r["money"], t=r["dates"], u=r["source"], g=gap, p=path(g), o=spot(g)))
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
    plan = city_plan.Plan()
    L = projects(P, geo, plan)
    worst = st["status"].head(WORST).value_counts()
    D = base() | {"t": tiers(L), "start": START, "today": TODAY, "worst": {k: int(n) for k, n in worst.items()}, "list": L, "high": high_cost(P, geo, plan), "paid": paid(P, geo, st), "gaps": gaps(P, geo, st, plan)}
    f = OUT / "data.js"
    f.write_text("const D=" + json.dumps(D, separators=(",", ":"), ensure_ascii=False).replace('},{"k"', '},\n{"k"').replace('},{"i"', '},\n{"i"').replace('},{"s"', '},\n{"s"') + ";\n", encoding="utf-8")
    print(f"[SpendingMap] Wrote {f.relative_to(ROOT)} ({f.stat().st_size / 1e3:.0f} KB): {len(L)} projects, {len(D['high'])} high-cost projects, {len(D['paid'])} City projects with money, {len(D['gaps'])} of the {WORST} worst gaps not on the list")
    for t in D["t"]:
        print("  ", t)
    route_pages(P, geo)
    if "--streets" in sys.argv:
        streets(P)
    label_gap_map(st)
    shutil.copy2(RESEARCH / "gap_status.csv", DOCS / "data" / "gap_status.csv")


if __name__ == "__main__":
    main()
