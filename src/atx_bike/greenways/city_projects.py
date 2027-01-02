"""How much each City bikeway adds for its length and cost: finished since 2015, being built, funded, or in the City's 2026 mobility plan.

Every project is taken off the map, one at a time, and the trips that used it find their next-best route. What they lose is what the
project is worth. That is done twice:

  easier riding   the street goes back to how it felt with no bikeway at all
  connections     the street goes back to a busy street with no bikeway, even if it was quiet, so only its place in the network counts

and in three settings, because a project can look useless only because its neighbors are missing or already there:

  all             everything built, funded or in the 2026 plan is there
  plan            the whole Bike Plan is there and every big-street crossing is fixed
  half1 .. half6  a random half of the other projects is there (three pairs, each pair covering every project once)

A project keeps its best setting. Near the city's edge it is also measured with commutes that start or end outside Austin, and keeps the better result.
The bar is what the last projects into our first $40M add per dollar (``BAR``, copied from ``gaps.cuts`` on January 2, 2027). It is not read live, so
the page's words hold until someone moves it. After a re-rank: copy the new value, run ``write``, and update the words the tests point to.

    python -m atx_bike.greenways.city_projects build               # match City projects to streets (~1 min)
    python -m atx_bike.greenways.city_projects measure all 0 2     # one setting, part 0 of 2; add "wide" for the trips beyond the city (1 to 4 min each)
    python -m atx_bike.greenways.city_projects everything 4        # all of it, four at a time (~15 min)
    python -m atx_bike.greenways.city_projects write               # docs/data/city_projects.csv, city_projects_not_ranked.csv and docs/city-projects/data.js

``research/city_project_facts.csv`` is edited by hand: plain names, which City entries are the same project, what kind each is, and its cost where a
City bond record clearly matches. Only names, dates, status and money are read from the City's tracker and bond map, which also name staff.
"""

from __future__ import annotations

import csv
import json
import pickle
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from ..config import load_config
from ..spatial import load_austin_boundary, match_lines_locally
from . import choose as ch
from . import network as gn
from . import search as se
from . import together as tg

ROOT = Path(__file__).resolve().parents[3]
RESEARCH, DOCS = ROOT / "research", ROOT / "docs"
FACTS, OUT, LEFT = RESEARCH / "city_project_facts.csv", DOCS / "data" / "city_projects.csv", DOCS / "data" / "city_projects_not_ranked.csv"
TABLE, RUNS = ch.OUT / "city_projects.pkl", ch.OUT / "city_projects"
MILE = 1609.344
BAR = 349.8640                                             # benefit per $M
SINCE, SHORTEST = 2015, 0.25                                    # first year counted; shorter pieces cannot be scored fairly per mile
PER_MILE = {"lane": 0.60, "nb": 0.25, "path": 2.5}              # $M. Paths: what the City's own plain path projects have cost, not our $6M for building one from scratch
OTHERS = {"private": "Private", "agency": "Texas Dep|Mobility Auth|State|Travis|Capital Metro|University"}
SETTINGS = ["all", "plan", *(f"half{i}" for i in range(1, 7))]
EDGE = 0.95                                                     # measured with the wider trips too when less than this share of the area within a mile is in the city
NEAR_CRASH = 30.0                                               # metres
HURT = [f"{who}_{what}_count" for who in ("bicycle", "pedestrian", "micromobility") for what in ("death", "serious_injury")]


@cache
def facts() -> dict[str, dict]:
    return {r["key"]: r for r in csv.DictReader(FACTS.open())}


# --- matching City projects to streets -----------------------------------------------------------------------------
def lines(crs) -> gpd.GeoDataFrame:
    """Every protected lane, neighborhood bikeway and shared path: the tracker, the funded projects, and the 2026 plan."""
    B = gpd.read_parquet(load_config().raw_dir / "coa" / "moped_built_lines.parquet").to_crs(crs)
    B = B[B.geometry.notna() & ~B.geometry.is_empty].reset_index(drop=True)
    c, year = B["component_name_full"], pd.to_datetime(B["substantial_completion_date"], unit="ms").dt.year
    kind = np.select([c.str.startswith("Bike Lane - Protected"), c.str.startswith("Neighborhood Bikeway"), c.str.startswith("Trail - Shared Use")], ["lane", "nb", "path"], "")
    built = gpd.GeoDataFrame({"kind": kind, "src": "built", "key": B["project_id"].astype(int).astype(str), "name": B["project_name"], "lead": B["project_lead"], "year": year,
                              "phase": B["current_phase_name_simple"]}, geometry=B.geometry, crs=crs)[(kind != "") & ~(year < SINCE)]
    from . import funded as fu
    money = {r["key"]: r for r in fu.rows()}
    F = gpd.read_file(fu.LINES).to_crs(crs)
    x = [money[k] for k in F["key"]]
    paid = gpd.GeoDataFrame({"kind": ["path" if "ath" in r["builds"] and "anes" not in r["builds"] else "lane" for r in x], "src": "funded", "key": ["F-" + r["key"] for r in x],
                             "name": [f"{r['street']} from {r['from']} to {r['to']}" for r in x], "lead": "", "phase": [r["stage"] for r in x]}, geometry=F.geometry, crs=crs)
    L = gpd.read_file(RESEARCH / "mobility_plan_2026.geojson").to_crs(crs)
    d = L["design"].fillna("")
    L = L[(L["program"] == "bikeways") & d.str.contains("Protected|Neighborhood|Shared Use") & ~L["phase"].isin(["Complete", "Construction", "On hold"])]
    d = L["design"]
    plan = gpd.GeoDataFrame({"kind": np.select([d.str.contains("Protected"), d.str.contains("Neighborhood")], ["lane", "nb"], "path"), "src": "plan", "key": "L-" + L["name"],
                             "name": L["name"], "lead": "", "phase": L["phase"]}, geometry=L.geometry, crs=crs)
    C = gpd.GeoDataFrame(pd.concat([built, paid, plan], ignore_index=True), geometry="geometry", crs=crs).explode(index_parts=False).reset_index(drop=True)
    return C.assign(mi=C.length / MILE)


def center_miles(shape) -> float:
    """Miles of street, counting a divided road drawn as two lines once."""
    if shape.geom_type != "LineString":
        shape = shapely.line_merge(shape)
    n = max(4, int(shape.length / 25))
    at, both = np.linspace(0, shape.length, n, endpoint=False) + shape.length / n / 2, 0
    for p, q in zip(shapely.line_interpolate_point(shape, at - 2), shapely.line_interpolate_point(shape, at + 2)):
        dx, dy = q.x - p.x, q.y - p.y
        h = np.hypot(dx, dy)
        if 1 <= h <= 6:
            nx, ny, x, y = -dy / h, dx / h, (p.x + q.x) / 2, (p.y + q.y) / 2
            both += shapely.MultiLineString([[(x + s * nx * r, y + s * ny * r) for r in (6, 45)] for s in (1, -1)]).intersects(shape)
    return shape.length / MILE * (1 - 0.5 * both / n)


def build() -> pd.DataFrame:
    from ..network.lts import score_dataframe_lts
    from ..packages import corrections as cr
    from ..packages.baseline import underway_edges
    from . import funded as fu
    cfg, net = load_config(), gn.build()
    P, _ = cr.load(keep_rail=True)
    e = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet").drop_duplicates("edge_id").set_index("edge_id")
    e = e.loc[P.edge_id].join(underway_edges(cfg)).reset_index()
    t = gpd.read_parquet(ch.OUT / "street_table.parquet").set_index("edge_id").loc[e["edge_id"]].reset_index()
    q = pd.read_parquet(ch.OUT / "quiet_edges.parquet").drop_duplicates("edge_id").set_index("edge_id")
    own, geom, length = gn._private(e, cfg), e.geometry.to_numpy(), e["length_m"].to_numpy()
    mi, way = length / MILE, np.isin(e["highway"].astype(str), ["cycleway", "path", "pedestrian", "footway", "track"])

    # streets that run along a project for at least 3 of 5 sample points
    C = lines(e.crs)
    hit = match_lines_locally(geom, C.geometry).groupby(["edge", "line"])["s"].nunique().reset_index()
    hit = hit[hit["s"] >= 3]
    hit["key"] = C["key"].to_numpy()[hit["line"]]
    hit = hit.drop_duplicates(["edge", "key"])
    on = {k: set(x["edge"]) for k, x in hit.groupby("key")}
    for r in fu.rows():
        on["F-" + r["key"]] = set(np.flatnonzero(np.isin(P.edge_unit, [int(u) for u in r["units"].split()]) & ~(P.edge_calm | P.edge_pipeline)))

    # one street done twice in the tracker is one project: join those that share most of their blocks
    group = {k: k for k in sorted(on)}

    def root(k):
        while group[k] != k:
            k = group[k]
        return k
    size = lambda s: mi[list(s)].sum() if s else 0
    pair = hit.merge(hit, on="edge")
    for a, b in pair[pair["key_x"] < pair["key_y"]][["key_x", "key_y"]].drop_duplicates().itertuples(index=False):
        small, big = sorted((size(on[a]), size(on[b])))
        if a[:2] not in ("F-", "L-") and b[:2] not in ("F-", "L-") and size(on[a] & on[b]) > 0.6 * small and small > 0.3 * big:
            group[root(a)] = root(b)
    members: dict[str, list[str]] = {}
    for k in sorted(on):
        members.setdefault(root(k), []).append(k)

    # how every piece felt with none of these projects, and how it feels with them
    touched = np.zeros(len(e), bool)
    touched[list(set().union(*on.values()))] = True
    bare = e.copy()
    bare.loc[touched, "facility_underway"] = "none"
    bare["lts_underway"] = score_dataframe_lts(bare, facility_col="facility_underway")
    kind, factor, *_ = gn._classify(bare, t, q, own)
    factor[touched & way] = np.inf                                                               # a path that would not be there
    row = pd.Series(np.arange(len(net.node_xy)), index=gpd.read_parquet(cfg.processed_dir / "austin_network_nodes.parquet")["node_id"])
    u, v = row.loc[e["u"]].to_numpy(), row.loc[e["v"]].to_numpy()
    calm, end = np.isin(kind, [gn.QUIET, gn.PATH, gn.LANE]) & ~(touched & way), np.zeros(len(net.node_xy), bool)
    end[u[calm]] = end[v[calm]] = True
    factor[(kind == gn.BUSY) & (length <= 60) & end[u] & end[v] & touched] = gn.GAP_NOW         # a few steps along a busy street between two calm ones
    piece, hill = net.edge_piece[e["edge_id"].to_numpy()], net.piece["hill"].to_numpy()
    now, then, ok = net.piece["now"].to_numpy(float).copy(), net.piece["then"].to_numpy(float).copy(), touched & (piece >= 0)
    before, after = now.copy(), now.copy()
    before[piece[ok]] = np.maximum((factor * length)[ok] * hill[piece[ok]], 0)
    after[piece[ok]] = np.minimum(now[piece[ok]], (np.where(way, gn.PATH_F, gn.NEW_LANE_F) * length)[ok] * hill[piece[ok]])

    first, rows = C.drop_duplicates("key").set_index("key"), []
    first["long"] = C.groupby("key")["mi"].first()
    cars = q["adt_est"].reindex(e["edge_id"]).fillna(600).to_numpy()
    for ks in members.values():
        x, es = C[C["key"].isin(ks)], np.array(sorted(set().union(*[on[k] for k in ks])), int)
        if not len(es):
            continue
        street, lead = es[~way[es]], first.loc[ks].sort_values("long", ascending=False).iloc[0]
        by = {k: shapely.length(shapely.union_all(y.geometry.to_numpy())) / MILE for k, y in x.groupby("kind")}
        rows.append({"key": " ".join(ks), "city_name": " + ".join(dict.fromkeys(first.loc[ks].sort_values("long", ascending=False)["name"])), "src": x["src"].iloc[0], "lead": str(lead["lead"] or ""),
                     "phase": "/".join(sorted({str(z) for z in x["phase"]})), "year": x["year"].max(), **{f"mi_{k}": by.get(k, 0.0) for k in PER_MILE}, "only_nb": set(by) == {"nb"},
                     "calm_share": float((mi[street] * np.isin(kind[street], [gn.QUIET, gn.LANE])).sum() / max(mi[street].sum(), 1e-9)),
                     "cars": float(np.average(cars[street], weights=mi[street] + 1e-9)) if len(street) else np.nan, "pieces": np.unique(piece[es][piece[es] >= 0]), "geometry": shapely.union_all(x.geometry.to_numpy())})
    d = pd.DataFrame(rows)
    nb = np.concatenate([*d.loc[d["only_nb"], "pieces"], np.zeros(0, int)]).astype(int)
    after[nb] = np.minimum(now[nb], then[nb])                                                    # a neighborhood bikeway feels like a calmed street, not like a lane
    d["miles"] = [center_miles(g) for g in d["geometry"]]

    # the same project listed twice under different names (the tracker, the funded list and the 2026 plan): joined by hand in the facts file
    at = {k: i for i, k in enumerate(d["key"])}
    d["same_as"] = ""
    for key, r in facts().items():
        if r["also"]:
            g = [at[key], *(at[k] for k in r["also"].split("|"))]
            pieces, longest = np.unique(np.concatenate([d["pieces"].iat[i] for i in g])), max(g, key=lambda i: d["miles"].iat[i])
            for c in ("mi_lane", "mi_nb", "mi_path", "geometry", "miles", "calm_share", "cars"):
                d.at[g[0], c] = d.at[longest, c]
            for i in g:
                d.at[i, "pieces"] = pieces if i == g[0] else pieces[:0]
                d.at[i, "same_as"] = "" if i == g[0] else key
    lead = d["lead"]
    d["left_out"] = np.select([d["same_as"] != "", lead.str.contains(OTHERS["private"]), lead.str.contains(OTHERS["agency"]), d["miles"] < SHORTEST], ["same", "private", "agency", "short"], "")
    city = load_austin_boundary(cfg, include_limited_purpose=False).to_crs(e.crs).geometry.iloc[0]
    shapely.prepare(city)
    d["in_city"] = [(lambda b: b.intersection(city).area / b.area)(g.buffer(1600)) for g in d["geometry"]]

    every = np.unique(np.concatenate(list(d["pieces"])))
    busy = before.copy()
    busy[every] = np.maximum(before[every], gn.BUSY_NOW * (net.piece["len"] * net.piece["hill"]).to_numpy(float)[every])
    full = np.zeros(len(now), bool)
    full[net.edge_piece[P.edge_id[P.edge_plan & (net.edge_piece[P.edge_id] >= 0)]]] = True
    TABLE.write_bytes(pickle.dumps({"projects": d, "before": before, "busy": busy, "after": after, "full_plan": full}))
    print(f"{len(d)} City entries, {(d['left_out'] == '').sum()} to measure; left out: {d.loc[d['left_out'] != '', 'left_out'].value_counts().to_dict()}")
    return d


# --- measuring -----------------------------------------------------------------------------------------------------
def wide_trips(m) -> se.Trips:
    """The usual trips plus commutes that start or end outside the city, at the same weight per commuter."""
    f = ch.OUT / "trips_wide.pkl"
    if not f.exists():
        f.write_bytes(pickle.dumps(m.trips(beyond=True)))
    return pickle.loads(f.read_bytes())


def measure(setting: str, part=0, parts=1, wide=False) -> pd.DataFrame:
    S, m = pickle.loads(TABLE.read_bytes()), ch.model()
    d, before, busy, after, n = S["projects"], S["before"], S["busy"], S["after"], m.n
    t, K, xy = wide_trips(m) if wide else m.t, len(d), n.node_xy
    bits, none = np.zeros((len(before), K // 64 + 1), np.uint64), np.zeros((len(m.cprice), K // 64 + 1), np.uint64)
    for i, p in enumerate(d["pieces"]):
        bits[p, i // 64] |= np.uint64(1 << (i % 64))
    cost, cross, half = after.copy(), m.cnow.copy(), setting.startswith("half")
    there = np.ones(K, bool)
    if setting == "plan":
        cost = np.where(S["full_plan"], np.minimum(cost, np.where(m.kind == gn.LINK, cost, m.then)), cost)
        cross = np.zeros_like(cross)
    elif half:
        i = int(setting[4:])
        there = np.random.default_rng(100 + (i + 1) // 2).random(K) < 0.5
        there = ~there if i % 2 == 0 else there
        cost = np.maximum(before, after)
        on = np.unique(np.concatenate(list(d["pieces"][there])))
        cost[on] = after[on]

    def ride(i, cost):
        src, at = np.unique(t.a[i], return_index=True)
        return tg.ride(n.indptr, n.arc_to, n.arc_turn + np.append(cross, 0.0)[n.arc_cross], n.arc_cross, np.repeat(cost[m.cp], 2), m.head, n.out_ptr, n.out_state, src,
                       np.append(at, len(i)).astype(np.int64), t.b[i], t.direct[i] * se.WORTH, m.cp, bits, none, se.THREADS)
    worth = lambda i, c: np.where(np.isfinite(c), np.maximum(se.WORTH * t.direct[i] - c, 0), 0.0) * t.w[i] / 1000
    easy = lambda i, c: c <= 1.3 * t.direct[i]
    share = t.w * (t.kind == 0) / (1e5 if wide else t.w[t.kind == 0].sum())
    base, rides = ride(np.arange(len(t.a)), cost)

    todo, out = np.flatnonzero((d["left_out"] == "") & there & ((d["in_city"] < EDGE) | (not wide))), []
    for k in todo[part::parts]:
        row = {"key": d["key"].iat[k], "benefit": 0.0, "gain": 0.0, "use": 0.0, "connections": 0.0}
        for name, old in (("benefit", before), ("connections", busy)):
            p = d["pieces"].iat[k]
            p = p[old[p] > after[p] * 1.0001]
            if name == "connections" and np.array_equal(old[p], before[p]) and len(p) == (before[d["pieces"].iat[k]] > after[d["pieces"].iat[k]] * 1.0001).sum():
                row[name] = row["benefit"]                                                        # it was a busy street all along
                continue
            if not len(p):
                continue
            if half and not (cost[p] <= after[p] * 1.0001).all():                                 # shares blocks with a project that is not there
                with_it = cost.copy()
                with_it[p] = after[p]
                b = n.piece.geometry.iloc[p].total_bounds
                mid, r = np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]), np.hypot(b[2] - b[0], b[3] - b[1]) / 2
                i = np.flatnonzero(np.hypot(*(xy[t.a] - mid).T) + np.hypot(*(xy[t.b] - mid).T) <= se.WORTH * t.direct + 2 * r)
                without = cost.copy()
                without[p] = np.maximum(old[p], after[p])
                c1 = ride(i, with_it)[0]
            else:
                i = np.flatnonzero((rides[:, k // 64] >> np.uint64(k % 64)) & np.uint64(1) == 1)
                if not len(i):
                    continue
                without = cost.copy()
                without[p] = np.maximum(old[p], cost[p])
                c1 = base[i]
            c0 = ride(i, without)[0]
            row[name] = float((worth(i, c1) - worth(i, c0)).sum())
            if name == "benefit":
                row |= {"gain": float((share[i] * (easy(i, c1) & ~easy(i, c0))).sum() * tg.COMMUTERS), "use": float(share[i].sum() * tg.COMMUTERS)}
        out.append(row)
    r = pd.DataFrame(out, columns=["key", "benefit", "gain", "use", "connections"])
    RUNS.mkdir(parents=True, exist_ok=True)
    r.to_parquet(RUNS / f"{setting}{'_wide' if wide else ''}_{part}of{parts}.parquet")
    print(setting, "wide" if wide else "", f"part {part + 1} of {parts}: {len(r)} projects", flush=True)
    return r


def everything(at_once=4):
    for f in RUNS.glob("*.parquet"):
        f.unlink()
    wide_trips(ch.model())
    jobs = [[s, str(p), "2"] for s in SETTINGS for p in (0, 1)] + [[s, "0", "1", "wide"] for s in SETTINGS]
    with ThreadPoolExecutor(at_once) as pool:
        list(pool.map(lambda job: subprocess.run([sys.executable, "-m", __spec__.name, "measure", *job], check=True), jobs))


def best() -> pd.DataFrame:
    """Each project's best setting. A half counts as the average over the halves the project is in."""
    def read(s, w):
        fs = sorted(RUNS.glob(f"{s}{w}_[0-9]of*.parquet"))
        return pd.concat([pd.read_parquet(f) for f in fs]).set_index("key")
    out = []
    for w in ("", "_wide"):
        out += [read("all", w), read("plan", w), pd.concat([read(f"half{i}", w) for i in range(1, 7)]).groupby(level=0).mean()]
    return pd.concat(out).groupby(level=0).max()


# --- results -------------------------------------------------------------------------------------------------------
def status(r, by_hand="") -> str:
    """Finished with its year, or how far along it is."""
    if by_hand:
        return by_hand
    p = str(r["phase"])
    if said := re.search(r"finished in \w+ (\d{4})", p):
        return f"Finished {said[1]}"
    if r["src"] == "plan":
        return "2026 plan, possible" if p == "Potential" else "2026 plan"
    if r["src"] == "funded":
        return "Under construction" if "nder construction" in p else "Funded"
    if p == "Complete":
        return f"Finished {r['year']:.0f}" if r["year"] == r["year"] else "Finished"
    return "Partly finished" if "Complete" in p else "Under construction"


def estimate(r, in_street: float) -> float:
    """$M at our rates, over the miles of street rather than of line. A path painted inside the street costs what a lane does."""
    lane, path = r["mi_lane"] + in_street, r["mi_path"] - in_street
    return r["miles"] / (lane + path + r["mi_nb"]) * (lane * PER_MILE["lane"] + r["mi_nb"] * PER_MILE["nb"] + path * PER_MILE["path"])


def hurt(shapes, what=HURT) -> list[int]:
    """People walking, biking or scootering who were killed or seriously hurt along each project, since 2021."""
    v = gpd.read_parquet(load_config().raw_dir / "coa" / "vision_zero_crashes.parquet").to_crs(load_config().metric_crs)
    v = v[~v["is_deleted"].astype(str).str.lower().eq("true")]
    n, near = v[list(what)].apply(pd.to_numeric, errors="coerce").fillna(0).sum(axis=1).to_numpy(), v.sindex
    return [int(n[near.query(g.buffer(NEAR_CRASH), predicate="contains")].sum()) for g in shapes]


def write() -> pd.DataFrame:
    d, bar = pickle.loads(TABLE.read_bytes())["projects"], BAR
    d = d[d["same_as"] == ""].set_index("key", drop=False)
    known = {k: facts().get(k, {}) for k in d["key"]}
    d["name"] = [known[k].get("name") or c for k, c in zip(d["key"], d["city_name"])]
    d["extent"] = [known[k].get("extent", "") for k in d["key"]]
    d["status"] = [status(r, known[k].get("status", "")) for k, r in zip(d["key"], d.to_dict("records"))]
    d["kind"] = [r or known[k].get("kind") or "street" for k, r in zip(d["key"], d["left_out"])]
    left = d[d["kind"] != "street"].sort_values(["kind", "miles"], ascending=[True, False])
    left[["kind", "name", "status", "miles"]].round({"miles": 2}).to_csv(LEFT, index=False)

    s = d[d["kind"] == "street"].join(best())
    assert s["benefit"].notna().all() and all(known[k] for k in s["key"]), "measure everything, and name every project in the facts file"
    money = [known[k] for k in s["key"]]
    s["cost_musd"] = [float(f["cost_musd"] or estimate(r, float(f["in_street_mi"] or 0))) for f, r in zip(money, s.to_dict("records"))]
    s["cost_from"] = ["City bond record" if f["cost_musd"] else "our estimate" for f in money]
    s["whole_road_musd"] = [f["whole_road_musd"] for f in money]
    s["easier_pct"], s["connections_pct"] = (100 * s[c] / s["cost_musd"] / bar for c in ("benefit", "connections"))
    s["best_pct"] = s[["easier_pct", "connections_pct"]].max(axis=1)
    s["hurt"], s["note"] = hurt(s["geometry"]), [f["note"] for f in money]
    s = s.sort_values("best_pct")
    cols = ["name", "extent", "status", "miles", "cost_musd", "cost_from", "whole_road_musd", "easier_pct", "connections_pct", "gain", "use", "hurt", "calm_share", "cars", "note", "key"]
    r = s[cols].rename(columns={"gain": "commuters_gaining", "use": "commuters_using", "hurt": "killed_or_seriously_hurt", "calm_share": "share_already_calm", "cars": "cars_a_day", "key": "city_numbers"})
    r = r.round({"miles": 2, "cost_musd": 2, "easier_pct": 1, "connections_pct": 1, "share_already_calm": 2})
    for c in ("commuters_gaining", "commuters_using", "cars_a_day"):
        r[c] = r[c].round().astype("Int64")
    r.to_csv(OUT, index=False)
    page(s, r, left)
    beat, low = (r[["easier_pct", "connections_pct"]] >= 100).sum(), (r[["easier_pct", "connections_pct"]].max(axis=1) < 50).sum()
    print(f"bar {bar:.0f} per $M; {len(r)} projects, {r['miles'].sum():.0f} miles, ${r['cost_musd'].sum():.0f}M; over the bar: {beat.to_dict()}; under half on both: {low}")
    print("not ranked:", left["kind"].value_counts().to_dict())
    return r


def page(s, r, left):
    """docs/city-projects/data.js: the base map and every ranked project, in the same 10 m units as the spending map."""
    from .page_data import frame, svg
    x0, y1 = frame()
    js = (DOCS / "spending-map" / "data.js").read_text()
    land = json.loads(js[js.index("{"):js.rindex("}") + 1])
    e = gpd.read_parquet(load_config().outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet", columns=["highway", "geometry"]).to_crs(load_config().metric_crs)
    big = shapely.line_merge(shapely.union_all(shapely.set_precision(e.geometry[e["highway"].isin(["primary", "secondary"])].to_numpy(), 1)))
    base = {k: land[k] for k in ("w", "h", "city", "lake", "fw")} | {"art": svg([g for g in big.geoms if g.length > 500], x0, y1, tol=25.0, unit=10.0)}

    def drawn(g):
        g = shapely.line_merge(g) if g.geom_type != "LineString" else g
        return [np.column_stack([(a[:, 0] - x0) / 10, (y1 - a[:, 1]) / 10]).round(1).ravel().tolist() for a in (shapely.get_coordinates(q.simplify(8)) for q in getattr(g, "geoms", [g]))]
    near = lambda v: int(round(v, -1 if v >= 100 else 0))
    rows = [{"id": i, "n": x["name"], "e": x["extent"], "s": x["status"], "done": int(x["status"].startswith("Finished")), "m": round(x["miles"], 1 if x["miles"] >= 1 else 2), "c": x["cost_musd"],
             "rec": int(x["cost_from"] != "our estimate"), "p": x["easier_pct"], "q": x["connections_pct"], "gain": near(g), "use": near(u), "hurt": x["killed_or_seriously_hurt"], "why": x["note"], "g": drawn(shape)}
            for i, (x, g, u, shape) in enumerate(zip(r.to_dict("records"), s["gain"], s["use"], s["geometry"]))]
    text = json.dumps({"base": base, "rows": rows, "left": left["kind"].value_counts().to_dict()}, separators=(",", ":"), ensure_ascii=False)
    (DOCS / "city-projects").mkdir(exist_ok=True)
    (DOCS / "city-projects" / "data.js").write_text(f"const CITY_PROJECTS={text};\n")


if __name__ == "__main__":
    step, *arg = sys.argv[1:] or ["write"]
    if step == "build":
        build()
    elif step == "measure":
        wide = "wide" in arg
        arg = [a for a in arg if a != "wide"]
        measure(arg[0], *(int(a) for a in arg[1:3]), wide=wide)
    elif step == "everything":
        everything(*(int(a) for a in arg[:1]))
    else:
        write()
