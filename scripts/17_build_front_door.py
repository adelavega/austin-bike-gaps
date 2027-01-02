#!/usr/bin/env python3
"""Build docs/front-door.html: how far can you ride calmly from your own door, and which link is missing?

One self-contained page. The street network, destinations and map context are embedded, and all routing runs in
the visitor's browser, so no location ever leaves the phone.

What this script does:
  1. Crops the shared package network to Austin plus 3 miles, drops dead-end driveways, merges chains of
     plain nodes, simplifies shapes, and packs the result into small varint streams.
  2. Attaches destinations (jobs, groceries, schools, parks, libraries, clinics, frequent bus stops).
  3. Names every buildable link and marks the proposed first package.
  4. Writes the page and checks its inline JavaScript with ``node --check``.

The first package is what the Spending Plan pays for first: the projects in research/one_list.csv up to $40M, plus the City
projects that likely have money already (``atx_bike.greenways.funded``), which that list takes as built. A Neighborhood Bikeway
counts for the fast blocks it covers. Most of its streets are calm here already.

The network counts a project once it is finished or under construction (``atx_bike.packages.baseline``), not when the City
only lists it as active, and opens the tiny map links in ``atx_bike.packages.corrections``. ``--published`` leaves those out.

``--expect N`` also routes N random homes in Python on the full, unmerged network and writes what the page should
answer to data/outputs/packages/front_door/expected_reach.json, for the browser parity check.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import LineString
from shapely.ops import linemerge

import atx_bike.packages.problem as pp
from atx_bike.analysis.segment_grid_scorer import _canonical_corridor_key, _short_street
from atx_bike.config import load_config
from atx_bike.greenways import funded
from atx_bike.packages.corrections import for_page
from atx_bike.packages.problem import load_problem
from atx_bike.spatial import load_austin_boundary

pp.N_THREADS = 2

ROOT = Path(__file__).resolve().parents[1]
OUT_HTML = ROOT / "docs" / "front-door.html"
WORK = ROOT / "data" / "outputs" / "packages" / "front_door"
LIST_CSV, ROUTES = ROOT / "research" / "one_list.csv", ROOT / "research" / "greenways" / "routes.geojson"
PACKAGE_MUSD = 40.0    # how far down the list the first package goes

UNIT = 2.0             # coordinate grid, meters
LEN_UNIT = 0.2         # edge length grid, meters
MARGIN_M = 4828.03     # crop margin around the city: a full 3 miles, so homes at the edge are not cut short
REACH_M = 4828.03      # "nearby" = within 3 miles by the most direct street route, unless the visitor picks another range
DETOUR = pp.DETOUR_MAX
SNAP_M = 300.0         # how far a pin may be from its nearest calm street
FRAGMENT_M = 150.0     # calm scraps shorter than this in total are never used as a starting street
TINY_MI = 0.08         # unnamed turn lanes and slip links a neighboring project would absorb (same cut as referee)
GTFS_DAY = "20270210"  # an ordinary Wednesday in the current CapMetro schedule
FREQ_TRIPS = 44        # one route, one stop, 7am to 7pm: a bus about every 15 minutes or better

EXAMPLE = [-97.7446, 30.2479]   # "Show an example": a corner in Travis Heights
CATS = ["jobs", "grocery", "school", "park", "library", "clinic", "bus"]

LABELS = [
    # name, lon, lat, kind (1 neighborhood, 2 highway, 3 water), smallest scale it shows at (px per meter)
    ("Downtown", -97.7431, 30.2672, 1, 0), ("UT Austin", -97.7394, 30.2861, 1, 0), ("Mueller", -97.7056, 30.2981, 1, 0),
    ("The Domain", -97.7253, 30.4021, 1, 0), ("East Austin", -97.7160, 30.2640, 1, 0), ("Zilker", -97.7729, 30.2670, 1, 0),
    ("South Congress", -97.7525, 30.2360, 1, 0), ("Airport", -97.6664, 30.1975, 1, 0), ("Hyde Park", -97.7295, 30.3055, 1, .025),
    ("Clarksville", -97.7615, 30.2810, 1, .03), ("Crestview", -97.7280, 30.3435, 1, .025), ("Allandale", -97.7485, 30.3420, 1, .025),
    ("North Loop", -97.7195, 30.3160, 1, .03), ("Cherrywood", -97.7155, 30.2905, 1, .03), ("Holly", -97.7190, 30.2525, 1, .03),
    ("Govalle", -97.6945, 30.2625, 1, .025), ("Montopolis", -97.6990, 30.2320, 1, .02), ("Riverside", -97.7255, 30.2385, 1, .02),
    ("Barton Hills", -97.7815, 30.2495, 1, .025), ("South Lamar", -97.7720, 30.2410, 1, .025), ("St. Johns", -97.7010, 30.3335, 1, .025),
    ("Tarrytown", -97.7735, 30.2960, 1, .025), ("Circle C", -97.8680, 30.1960, 1, .012), ("Oak Hill", -97.8600, 30.2360, 1, .012),
    ("Tech Ridge", -97.6670, 30.4080, 1, .015), ("Dove Springs", -97.7390, 30.1870, 1, .015), ("Rundberg", -97.6960, 30.3620, 1, .015),
    ("Lakeline", -97.7950, 30.4760, 1, .012), ("Colony Park", -97.6000, 30.3080, 1, .015), ("Windsor Park", -97.6870, 30.3110, 1, .03),
    ("Garrison Park", -97.7930, 30.2110, 1, .025), ("Onion Creek", -97.7830, 30.1380, 1, .012),
    ("I-35", -97.7065, 30.3260, 2, 0), ("I-35", -97.7520, 30.2140, 2, 0), ("MoPac", -97.7560, 30.3380, 2, 0),
    ("MoPac", -97.8120, 30.2320, 2, 0), ("US 183", -97.7720, 30.4320, 2, 0), ("US 183", -97.6850, 30.2880, 2, 0),
    ("SH 71", -97.7680, 30.2230, 2, 0), ("Loop 360", -97.8010, 30.3400, 2, 0), ("US 290", -97.6620, 30.3220, 2, 0),
    ("Lady Bird Lake", -97.7360, 30.2520, 3, .012), ("Lake Austin", -97.8060, 30.3300, 3, .012), ("Walter E. Long Lake", -97.6060, 30.2950, 3, .012),
]

RANK = {"path": 0, "cycleway": 0, "footway": 0, "pedestrian": 0, "bridleway": 0, "track": 0, "service": 1,
        "residential": 2, "living_street": 2, "unclassified": 2, "tertiary": 3, "tertiary_link": 3,
        "secondary": 4, "secondary_link": 4, "primary": 5, "primary_link": 5, "trunk": 5, "trunk_link": 5}


# --- small binary writer -------------------------------------------------------------------------------------------
class Writer:
    """Little stream of unsigned and signed varints (7 bits per byte, low bits first)."""

    def __init__(self) -> None:
        self.b = bytearray()

    def u(self, v: int) -> None:
        v = int(v)
        if v < 0:
            raise ValueError(v)
        while v >= 128:
            self.b.append((v & 127) | 128)
            v >>= 7
        self.b.append(v)

    def z(self, v: int) -> None:
        v = int(v)
        self.u((v << 1) if v >= 0 else ((-v << 1) - 1))

    def b64(self) -> str:
        return base64.b64encode(bytes(self.b)).decode("ascii")


# --- names ----------------------------------------------------------------------------------------------------------
def pretty_street(raw: str) -> str:
    s = _short_street(raw)
    if not s or s.lower() in {"nan", "none"}:
        return ""
    s = re.sub(r"\b(Nb|Sb|Eb|Wb)\b", lambda m: m.group(1).upper(), s)
    s = re.sub(r"\s*\b(NB|SB|EB|WB|Nb|Sb|Eb|Wb)\b\s*$", "", s)
    s = re.sub(r"\bMopac\b", "MoPac", s)
    s = re.sub(r"\bInterstate(?: Highway)? 35\b|\bIH 35\b|\bI-35\b", "I-35", s)
    s = re.sub(r"\b(Service Rd|Svrd|Frontage Rd|Frntg)\b", "frontage road", s)
    if re.search(r"I-35$", s):
        s += " frontage road"
    s = s.replace("frontage road Rd", "frontage road")
    m = re.match(r"^(?:[NSEW] )?(?:Ranch Rd|Ranch to Market Rd|Ranch To Market Rd|Farm To Market Rd|FM|RM) (\d+)(?: Rd)?(?: [NSEW])?$", s)
    if m:
        s = ("RM " if m.group(1) in {"12", "620", "967", "1826", "2222", "2244", "3238"} else "FM ") + m.group(1)
    return re.sub(r"\s+", " ", s).strip()


def title_name(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if s.isupper():
        s = s.title()
        s = re.sub(r"\b(Isd|Kipp|Ut|Ii|Iii|Idea|Mlk|Aisd|Ymca|Stem|Acc|Nyos|Lbj)\b", lambda m: m.group(1).upper(), s)
        s = re.sub(r"\bMc([a-z])", lambda m: "Mc" + m.group(1).upper(), s)
        s = re.sub(r"(?<=\w) (For|The|Of|At|And|In|On)\b", lambda m: " " + m.group(1).lower(), s)
        s = re.sub(r"'S\b", "'s", s)
    return s


def stop_name(s: str) -> str:
    """'10051 Great Hills/Research (Target)' -> 'Great Hills at Research'."""
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"^\s*\d+\s+(?=[A-Za-z0-9])", "", s)
    s = re.sub(r"\s+(NB|SB|EB|WB|NW CORNER|NE CORNER|SW CORNER|SE CORNER)\b", "", s)
    s = re.sub(r"\s*(/|\bAT\b|\bat\b)\s*", " at ", s, count=1)
    s = " ".join(w.title() if w.isupper() and len(w) > 3 else w for w in s.split())
    return re.sub(r"(\d)(St|Nd|Rd|Th|ST|ND|RD|TH)\b", lambda m: m.group(1) + m.group(2).lower(), s)


# --- network --------------------------------------------------------------------------------------------------------
def arc_ends(prob) -> tuple[np.ndarray, np.ndarray]:
    n, m = len(prob.node_ids), len(prob.edge_len)
    src = np.repeat(np.arange(n), np.diff(prob.indptr))
    a, b = np.zeros(m, np.int64), np.zeros(m, np.int64)
    first = src < prob.nbr
    a[prob.arc_edge[first]], b[prob.arc_edge[first]] = src[first], prob.nbr[first]
    return a, b


def crop_network(cfg, prob, austin):
    """Edges to keep (inside the margin, on the main connected network) with names, ranks and shapes."""
    cols = ["edge_id", "highway", "name", "ctn_full_street_name", "coa_full_street_name", "geometry"]
    e = gpd.read_parquet(cfg.processed_dir / "austin_network_edges.parquet", columns=cols)
    e = e.set_index("edge_id").loc[prob.edge_id].reset_index()
    raw = e["name"].fillna(e["ctn_full_street_name"]).fillna(e["coa_full_street_name"]).fillna("").astype(str)
    uniq = {r: pretty_street(r) for r in raw.unique()}
    e["street"] = raw.map(uniq)
    e["rank"] = e["highway"].map(RANK).fillna(1).astype(int)

    a, b = arc_ends(prob)
    n = len(prob.node_ids)
    clip = austin.buffer(MARGIN_M).simplify(50)
    shapely.prepare(clip)
    inside = shapely.contains_xy(clip, prob.node_xy[:, 0], prob.node_xy[:, 1])
    keep = inside[a] & inside[b]
    _, lab = connected_components(csr_matrix((np.ones(keep.sum()), (a[keep], b[keep])), shape=(n, n)), directed=False)
    size = np.bincount(lab[a[keep]], weights=prob.edge_len[keep], minlength=lab.max() + 1)
    keep &= lab[a] == size.argmax()

    # calm scraps: pieces of calm street so short that nobody lives "on" them
    calm = keep & prob.edge_calm
    _, cl = connected_components(csr_matrix((np.ones(calm.sum()), (a[calm], b[calm])), shape=(n, n)), directed=False)
    csize = np.bincount(cl[a[calm]], weights=prob.edge_len[calm], minlength=cl.max() + 1)
    e["scrap"] = calm & (csize[cl[a]] < FRAGMENT_M)
    return e, a, b, keep, clip


def prune_dead_ends(e, a, b, keep, needed):
    """Drop dead-end driveways and aisles that lead to no destination. No route between other places uses them."""
    soft = e["highway"].isin(["service", "track", "footway"]).to_numpy()
    k, n = keep.copy(), len(needed)
    while True:
        deg = np.bincount(np.r_[a[k], b[k]], minlength=n)
        dead = (deg == 1) & ~needed
        r = k & soft & (dead[a] | dead[b])
        if not r.any():
            return k
        k &= ~r


def contract(prob, e, a, b, keep, needed):
    """Merge chains of plain two-way nodes. Cuts stay at junctions, destinations, and where calm or unit changes."""
    n = len(needed)
    idx = np.flatnonzero(keep)
    cls = np.where(prob.edge_calm, -1 - e["scrap"].to_numpy().astype(int), prob.edge_unit * 2 + prob.edge_plan)
    street = pd.factorize(e["street"])[0]
    deg = np.bincount(np.r_[a[idx], b[idx]], minlength=n)
    inc: dict[int, list[int]] = defaultdict(list)
    for i in idx:
        inc[a[i]].append(i)
        inc[b[i]].append(i)
    stop = needed | (deg != 2)
    for v in np.flatnonzero(~stop & (deg == 2)):
        i, j = inc[v]
        if i == j or cls[i] != cls[j] or street[i] != street[j]:
            stop[v] = True
    length = prob.edge_len
    done = np.zeros(len(a), bool)
    chains = []
    for i in idx:
        if done[i] or not (stop[a[i]] or stop[b[i]]):
            continue
        for s in (a[i], b[i]):
            if done[i] or not stop[s]:
                continue
            path, nodes, cur, at = [], [s], i, s
            while True:
                done[cur] = True
                path.append(cur)
                at = b[cur] if a[cur] == at else a[cur]
                nodes.append(at)
                if stop[at]:
                    break
                p, q = inc[at]
                cur = q if p == cur else p
            chains.append((path, nodes))
    left = int((keep & ~done).sum())
    print(f"  merged {len(idx):,} edges into {len(chains):,} ({left} on closed loops dropped)")
    return chains


# --- destinations ---------------------------------------------------------------------------------------------------
def frequent_stops(cfg) -> gpd.GeoDataFrame:
    """Stops where a single route averages a bus about every 15 minutes or better, 7am to 7pm, on one Wednesday.

    Counted from the CapMetro schedule itself: the shared ``weekday_departures`` column adds up every service
    period in the feed, so it overstates frequency several times over.
    """
    with zipfile.ZipFile(cfg.raw_dir / "transit" / "capmetro_gtfs.zip") as zf:
        def read(name, cols):
            return pd.read_csv(zf.open(name), usecols=cols, dtype=str)
        cal = read("calendar_dates.txt", ["service_id", "date", "exception_type"])
        trips = read("trips.txt", ["trip_id", "route_id", "service_id"])
        times = read("stop_times.txt", ["trip_id", "stop_id", "departure_time"])
        stops = read("stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon"])
    on = cal[(cal["date"] == GTFS_DAY) & (cal["exception_type"] == "1")]["service_id"]
    if on.empty:
        raise SystemExit(f"No CapMetro service on {GTFS_DAY}: pick another GTFS_DAY")
    t = times.merge(trips[trips["service_id"].isin(on)], on="trip_id")
    hr = t["departure_time"].str.split(":").str[0].astype(int)
    c = t[(hr >= 7) & (hr < 19)].groupby(["stop_id", "route_id"])["trip_id"].nunique()
    best = c.groupby(level=0).max()
    s = stops.set_index("stop_id").loc[best[best >= FREQ_TRIPS].index]
    g = gpd.GeoDataFrame({"name": s["stop_name"].str.strip()},
                         geometry=gpd.points_from_xy(s["stop_lon"].astype(float), s["stop_lat"].astype(float)), crs=4326)
    return g.to_crs(cfg.metric_crs).reset_index(drop=True)


def merge_near(g: gpd.GeoDataFrame, dist: float) -> list[list[int]]:
    """Group points closer than ``dist`` (the two sides of a street count as one stop)."""
    xy = np.c_[g.geometry.x, g.geometry.y]
    left, out = set(range(len(g))), []
    tree = cKDTree(xy)
    for i in range(len(g)):
        if i not in left:
            continue
        grp = [j for j in tree.query_ball_point(xy[i], dist) if j in left]
        left -= set(grp)
        out.append(sorted(grp, key=lambda j: j != i))
    return out


NOT_CLINIC = re.compile(r"aesthetic|medspa|skincare|weight loss|cryo|composition testing|dental|optometry|surgery center|"
                        r"dialysis|kidney|prosthetic|therapy|autism|imaging|travel|chiropract|t4men|endoscopy|hearing|"
                        r"methadone|compensation|turtle dragon|sleep medicine|behavior center|robotic", re.I)
PUBLIC_LIBRARY = re.compile(r"austin public library|public library|community library|branch|austin central library|westbank library", re.I)
NOT_GROCERY = re.compile(r"lawyers|overhead doors|food mart|food store", re.I)


def load_destinations(cfg, clip):
    """Places as (category, name, [points]). Reaching any one of a place's points counts as reaching it."""
    d = gpd.read_parquet(cfg.processed_dir / "austin_destinations.parquet").to_crs(cfg.metric_crs)
    poi = gpd.read_parquet(cfg.raw_dir / "osm" / "osm_pois_austin.parquet").to_crs(cfg.metric_crs)
    poi["geometry"] = poi.geometry.centroid
    out = []

    def add(cat, g):
        for nm, p in zip(g["name"], g.geometry):
            nm = re.sub(r" (?:#\s?)?\d+$", "", title_name(nm)) if isinstance(nm, str) else ""
            out.append((cat, nm, [(p.x, p.y)]))

    # Groceries: supermarkets and grocers only. The site's "grocery" class also holds 443 convenience stores.
    keys = {(round(p.x), round(p.y)) for p in d[d["dest_category"] == "grocery"].geometry}
    g = poi[poi["shop"].isin(["supermarket", "grocery", "greengrocer"])]
    g = g[[(round(p.x), round(p.y)) in keys for p in g.geometry]]
    g = g[~g["name"].fillna("").str.contains(NOT_GROCERY)]
    add("grocery", g)

    s = gpd.read_parquet(cfg.raw_dir / "coa" / "schools.parquet").to_crs(cfg.metric_crs)
    s["name"] = s["FULL_SCHOOL_NAME"].fillna(s["SCHOOL_NAME"]).str.strip()
    s = s[~s["name"].str.contains("FORMER", na=False)]
    s = s[~s.assign(x=s.geometry.x.round(-1), y=s.geometry.y.round(-1)).duplicated(["name", "x", "y"])]
    add("school", s)

    lib = poi[(poi["amenity"] == "library") & poi["name"].fillna("").str.contains(PUBLIC_LIBRARY)].copy()
    lib["name"] = lib["name"].str.replace("Austin Public Library - ", "", regex=False) + " "
    lib["name"] = [re.sub(r" Branch(.*)$", r" Branch library\1", n.strip()) if "ibrary" not in n else n.strip() for n in lib["name"]]
    add("library", lib)

    cl = poi[poi["amenity"].isin(["clinic", "hospital"]) & ~poi["name"].fillna("").str.contains(NOT_CLINIC)]
    for grp in merge_near(cl.reset_index(drop=True), 60.0):
        r = cl.iloc[grp]
        nm = r["name"].dropna()
        p = r.geometry.iloc[0]
        out.append(("clinic", nm.iloc[0] if len(nm) else "", [(p.x, p.y)]))

    fs = frequent_stops(cfg)
    for grp in merge_near(fs, 90.0):
        out.append(("bus", stop_name(fs["name"].iloc[grp[0]]), [(fs.geometry.iloc[j].x, fs.geometry.iloc[j].y) for j in grp]))

    pk = gpd.read_parquet(cfg.raw_dir / "coa" / "parks.parquet").to_crs(cfg.metric_crs)
    pk = pk[~pk["PARK_TYPE"].isin(["Planting Strips/Triangles", "Cemetery", "Golf Course"])
            & (pk["DEVELOPMENT_STATUS"] != "Undeveloped") & ~pk["LOCATION_NAME"].fillna("").str.contains("Maintenance|Headquarters|Office")]
    parks = [(r["LOCATION_NAME"], r.geometry) for _, r in pk.iterrows()]

    w = pd.read_parquet(cfg.raw_dir / "census" / "lodes_wac_2024_austin.parquet").set_index("geoid20")["workplace_jobs"]
    blk = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    c = blk.geometry.centroid
    jobs = pd.DataFrame({"x": c.x, "y": c.y, "jobs": blk["GEOID20"].astype(str).map(w).fillna(0).to_numpy()})
    jobs = jobs[(jobs["jobs"] > 0) & shapely.contains_xy(clip, jobs["x"], jobs["y"])]
    out = [o for o in out if any(shapely.contains_xy(clip, *p) for p in o[2])]
    return out, parks, jobs


def snap_destinations(prob, a, b, keep, places, parks, jobs):
    """Nearest network node, as in the site's trip model. A park gets up to 12 nodes along and inside its edge."""
    n = len(prob.node_ids)
    used = np.zeros(n, bool)
    used[a[keep]] = used[b[keep]] = True
    nodes = np.flatnonzero(used)
    xy = prob.node_xy[nodes]
    tree = cKDTree(xy)
    groups = []
    for cat, nm, pts in places:
        dd, i = tree.query(np.asarray(pts))
        i = sorted({int(nodes[k]) for k, q in zip(np.atleast_1d(i), np.atleast_1d(dd)) if q <= 350.0})
        if i:
            groups.append((cat, nm, i, np.mean(np.asarray(pts), axis=0)))
    for nm, g in parks:
        c = g.representative_point()
        x0, y0, x1, y1 = g.bounds
        near = np.flatnonzero((xy[:, 0] > x0 - 40) & (xy[:, 0] < x1 + 40) & (xy[:, 1] > y0 - 40) & (xy[:, 1] < y1 + 40))
        near = near[shapely.dwithin(g, shapely.points(xy[near]), 40.0)] if len(near) else near
        if len(near) == 0:
            q, k = tree.query([[c.x, c.y]])
            if q[0] > 350.0:
                continue
            near = k
        pick = [int(near[0])]
        far = np.hypot(*(xy[near] - xy[pick[0]]).T)
        while len(pick) < 12 and far.max() > 150.0:   # spread the entrances around the park
            j = int(far.argmax())
            pick.append(int(near[j]))
            far = np.minimum(far, np.hypot(*(xy[near] - xy[near[j]]).T))
        groups.append(("park", title_name(nm), sorted({int(nodes[k]) for k in pick}), np.array([c.x, c.y])))
    _, i = tree.query(jobs[["x", "y"]].to_numpy())
    jn = pd.Series(jobs["jobs"].to_numpy()).groupby(nodes[i]).sum()
    return groups, jn


# --- unit names and status -----------------------------------------------------------------------------------------
# Status codes, spelled out in STAT on the page: 0 City priority network; 1 Bike Plan; 2 not in the plan; 3 the City lists a
# project here, but construction has not started; 4 under construction; 5 inside a construction project, yet still high-stress


def describe_units(prob, e, a, b, keep, used):
    """Plain names ("Burnet Rd, W 45th St to W 49th St") and plan status for every link near Austin."""
    u = prob.units
    nm, rank = e["street"].to_numpy(), e["rank"].to_numpy()
    key = {s: _canonical_corridor_key(s) for s in set(nm)}
    at_node: dict[int, dict[str, int]] = defaultdict(dict)
    for i in np.flatnonzero(keep & (nm != "") & (rank >= 2)):
        for v in (a[i], b[i]):
            at_node[v][nm[i]] = max(at_node[v].get(nm[i], 0), rank[i])
    named = np.flatnonzero(keep & (nm != "") & (rank >= 2))
    mid = 0.5 * (prob.node_xy[a[named]] + prob.node_xy[b[named]])
    near = cKDTree(mid)
    by_unit: dict[int, list[int]] = defaultdict(list)
    for i in np.flatnonzero(keep & (prob.edge_unit >= 0)):
        by_unit[prob.edge_unit[i]].append(i)
    out = {}
    for k in used:
        r, ed = u.loc[k], np.asarray(by_unit[k])
        if r["kind"] == "segment" and not re.search(r"Segment \d+\)$", str(r["segment_label"])):
            m = re.match(r"^(.*?) \((.*)\)$", str(r["segment_label"]))
            street, span = (pretty_street(m.group(1)), m.group(2)) if m else (pretty_street(r["segment_label"]), "")
            span = " to ".join(pretty_street(s) for s in span.split(" to ")) if span else ""
        else:
            nodes = np.unique(np.r_[a[ed], b[ed]])
            pts = prob.node_xy[nodes] - prob.node_xy[nodes].mean(0)
            t = pts @ np.linalg.svd(pts, full_matrices=False)[2][0] if len(nodes) > 1 else np.zeros(1)
            street = pretty_street(r["street"] or "")
            sk = _canonical_corridor_key(street) if street else ""

            def cross(order):
                for v in order:
                    c = {s: q for s, q in at_node[v].items() if key[s] != sk}
                    if c:
                        return max(c, key=lambda s: (c[s], -len(s)))
                return ""
            o = np.argsort(t)
            lo, hi = cross(nodes[o]), cross(nodes[o[::-1]])
            if not lo or (lo == hi and not street):
                _, j = near.query(prob.node_xy[nodes].mean(0), k=16)
                other = next((nm[named[q]] for q in j if key[nm[named[q]]] not in {sk, key.get(lo)}), "")
                lo, hi = (lo, other) if lo else (other, "")
            if street:
                span = f"{lo} to {hi}" if lo and hi and lo != hi and r["miles"] > TINY_MI else (f"at {lo}" if lo else "")
            else:
                street = "Short gap" if r["miles"] <= TINY_MI else "Unnamed connector"
                span = f"at {lo} near {hi}" if lo and hi and lo != hi else (f"at {lo}" if lo else "")
        ps = r["plan_status"]
        if r["pipeline"]:
            st = 4
        elif ps == "Under Construction":
            st = 5
        elif isinstance(r["active_project"], str):
            st = 3
        elif ps == "Unfunded AAA Priority":
            st = 0
        elif r["plan_share"] >= 0.5:
            st = 1
        else:
            st = 2
        cd = r["council_district"]
        inside = r["austin_share"] >= 0.5
        out[k] = [street, span, round(float(r["miles"]), 3), int(cd) if pd.notna(cd) and inside else 0, st,
                  int(r["txdot_share"] >= 0.5), int(r["kind"] == "unnamed" and r["miles"] <= TINY_MI),
                  int(st in (0, 1, 3) and r["plan_share"] < 0.5)]
    return out


# --- packing --------------------------------------------------------------------------------------------------------
def simplify(xy: np.ndarray, tol: float) -> np.ndarray:
    if len(xy) <= 2 or tol <= 0:
        return xy
    return np.asarray(LineString(xy).simplify(tol, preserve_topology=False).coords)


def morton(ix: np.ndarray, iy: np.ndarray) -> np.ndarray:
    def spread(v):
        v = v.astype(np.uint64) & 0xFFFF
        for s, m in ((8, 0x00FF00FF), (4, 0x0F0F0F0F), (2, 0x33333333), (1, 0x55555555)):
            v = (v | (v << np.uint64(s))) & np.uint64(m)
        return v
    return spread(ix) | (spread(iy) << np.uint64(1))


def pack_network(prob, e, a, b, chains, origin, unit_no, name_no):
    """Nodes in map order, then edges under their lower node: end node, length, class, street, shape."""
    used = np.unique(np.concatenate([[c[1][0], c[1][-1]] for c in chains]))
    q = np.rint((prob.node_xy[used] - origin) / UNIT).astype(np.int64)
    o = np.argsort(morton(q[:, 0] >> 4, q[:, 1] >> 4), kind="stable")
    used, q = used[o], q[o]
    new = np.full(len(prob.node_ids), -1, np.int64)
    new[used] = np.arange(len(used))
    geoms = e["geometry"].to_numpy()
    rank, street = e["rank"].to_numpy(), e["street"].to_numpy()
    scrap, plan, calm, unit = e["scrap"].to_numpy(), prob.edge_plan, prob.edge_calm, prob.edge_unit
    rows = []
    for path, nodes in chains:
        if new[nodes[0]] > new[nodes[-1]]:
            path, nodes = path[::-1], nodes[::-1]
        pts = []
        for i, s in zip(path, nodes[:-1]):
            c = np.asarray(geoms[i].coords)[:, :2]
            p0 = prob.node_xy[s]
            if np.hypot(*(c[0] - p0)) > np.hypot(*(c[-1] - p0)) or (nodes[0] == nodes[-1] and len(path) == 2 and i == path[1] and np.hypot(*(c[0] - p0)) > 1):
                c = c[::-1]
            pts.append(c if not pts else c[1:])
        xy = np.concatenate(pts)
        L = float(prob.edge_len[path].sum())
        r = int(rank[path[np.argmax(prob.edge_len[path])]])
        xy = simplify(xy, {0: 6.0, 1: 8.0}.get(r, 3.5))
        i = path[0]
        code = (1 if scrap[i] else 0) if calm[i] else 2 + 2 * unit_no[unit[i]] + int(plan[i])
        rows.append((new[nodes[0]], new[nodes[-1]], L, r + 6 * code, name_no.get(street[i], 0), xy))
    rows.sort(key=lambda t: (t[0], t[1]))
    net, geo = Writer(), Writer()
    net.u(len(used)); net.u(len(rows))
    px = py = 0
    for x, y in q:
        net.z(x - px); net.z(y - py)
        px, py = x, y
    cnt = np.bincount([r[0] for r in rows], minlength=len(used))
    for c in cnt:
        net.u(c)
    for s, t, L, code, nm, xy in rows:
        net.u(t - s); net.u(max(1, round(L / LEN_UNIT))); net.u(code); net.u(nm)
        g = np.rint((xy[1:-1] - origin) / UNIT).astype(np.int64)
        geo.u(len(g))
        cx, cy = q[s]
        for x, y in g:
            geo.z(x - cx); geo.z(y - cy)
            cx, cy = x, y
    return net, geo, new, len(used), len(rows)


def pack_shapes(w: Writer, shapes: list[np.ndarray], origin) -> None:
    w.u(len(shapes))
    for xy in shapes:
        g = np.rint((xy - origin) / UNIT).astype(np.int64)
        w.u(len(g))
        x0 = y0 = 0
        for x, y in g:
            w.z(x - x0); w.z(y - y0)
            x0, y0 = x, y


def rings(geom, tol, min_area) -> list[np.ndarray]:
    g = geom.simplify(tol) if tol else geom
    out = []
    for p in getattr(g, "geoms", [g]):
        if p.geom_type == "Polygon" and p.area >= min_area:
            out.append(np.asarray(p.exterior.coords)[:, :2])
            out += [np.asarray(h.coords)[:, :2] for h in p.interiors if h.length > 1500]
    return out


def lines(geom, tol, min_len) -> list[np.ndarray]:
    m = linemerge(geom) if geom.geom_type == "MultiLineString" else geom
    return [np.asarray(p.simplify(tol).coords)[:, :2] for p in getattr(m, "geoms", [m]) if p.geom_type == "LineString" and p.length >= min_len]


def pack_context(cfg, clip, origin):
    """Water, parks, freeways, rail and council districts, coarse enough to stay small."""
    w = Writer()
    box = clip.buffer(200)
    read = lambda f: gpd.read_parquet(cfg.raw_dir / "coa" / f).to_crs(cfg.metric_crs)  # noqa: E731
    cd = read("council_districts.parquet").sort_values("COUNCIL_DISTRICT")
    dl = []
    w.u(len(cd))
    for _, r in cd.iterrows():
        w.u(int(r["COUNCIL_DISTRICT"]))
        pack_shapes(w, rings(r.geometry, 25.0, 40000.0), origin)
        big = max(getattr(r.geometry, "geoms", [r.geometry]), key=lambda p: p.area)
        c = shapely.maximum_inscribed_circle(big.simplify(50)).coords[0]
        dl.append([int(r["COUNCIL_DISTRICT"]), round((c[0] - origin[0]) / UNIT), round((c[1] - origin[1]) / UNIT)])
    parks = read("parks.parquet")
    pack_shapes(w, [s for g in parks.geometry.intersection(box) for s in rings(g, 15.0, 12000.0)], origin)
    lakes = read("lakes.parquet")
    pack_shapes(w, [s for g in lakes.geometry.intersection(box) for s in rings(g, 15.0, 25000.0)], origin)
    creeks = read("creeks.parquet")
    creeks = creeks[creeks["STREAM_NAME"].isin(["SHOAL CREEK", "WALLER CREEK", "BOGGY CREEK", "BARTON CREEK", "WILLIAMSON CREEK",
                                                "WALNUT CREEK", "ONION CREEK", "SLAUGHTER CREEK", "BULL CREEK"])]
    pack_shapes(w, [s for _, g in creeks.groupby("STREAM_NAME") for s in lines(g.geometry.union_all().intersection(box), 30.0, 400.0)], origin)
    asmp = read("asmp_street_network.parquet")
    nm = asmp["NAME"].fillna("").str.upper()
    fw = asmp[(asmp["STREET_LEVEL"] == 5) & ~nm.str.contains("RAMP|TURNAROUND|FRONTAGE|SVRD")]
    pack_shapes(w, lines(fw.geometry.union_all().intersection(box), 20.0, 150.0), origin)
    rail = read("railroads.parquet")
    pack_shapes(w, lines(rail.geometry.union_all().intersection(box), 25.0, 500.0), origin)
    return w, dl


def street_labels(prob, e, a, b, keep, origin, name_no):
    """A few anchors along every big street: position, angle, and how prominent the street is."""
    out = []
    rank, street = e["rank"].to_numpy(), e["street"].to_numpy()
    big = np.flatnonzero(keep & (rank >= 3) & (street != ""))
    geoms = e["geometry"].to_numpy()
    for nm, i in pd.Series(big).groupby(street[big]).agg(list).items():
        i = np.asarray(i)
        total = prob.edge_len[i].sum()
        if total < 900 or "frontage" in nm:
            continue
        m = linemerge(shapely.union_all(geoms[i]))
        parts = sorted((p for p in getattr(m, "geoms", [m]) if p.length > 500), key=lambda p: -p.length)
        spots = []
        for p in parts:
            k = max(1, int(p.length // 2600))
            for f in (np.arange(k) + 0.5) / k:
                c, d0, d1 = (np.asarray(p.interpolate(min(max(f * p.length + s, 0), p.length)).coords[0]) for s in (0, -120, 120))
                if any(np.hypot(*(c - s)) < 1500 for s in spots):
                    continue
                spots.append(c)
                ang = float(np.degrees(np.arctan2(d1[1] - d0[1], d1[0] - d0[0])))
                ang = ang - 180 if ang > 90 else ang + 180 if ang < -90 else ang
                q = np.rint((c - origin) / UNIT).astype(int)
                out.append([name_no[nm], int(q[0]), int(q[1]), round(ang), int(rank[i].max()), round(total / 1000)])
    out.sort(key=lambda t: (-t[4], -t[5]))
    return out


def fit_projection(cfg, bounds, origin):
    """Cubic fits between longitude/latitude and map units, so the page needs no projection library."""
    x, y = np.meshgrid(np.linspace(bounds[0], bounds[2], 25), np.linspace(bounds[1], bounds[3], 25))
    p = gpd.GeoSeries(gpd.points_from_xy(x.ravel(), y.ravel()), crs=cfg.metric_crs).to_crs(4326)
    lon, lat = p.x.to_numpy(), p.y.to_numpy()
    gx, gy = (x.ravel() - origin[0]) / UNIT, (y.ravel() - origin[1]) / UNIT
    terms = lambda u, v: np.stack([u ** i * v ** j for i in range(4) for j in range(4 - i)], axis=1)  # noqa: E731
    c0 = [float(lon.mean()), float(lat.mean())]
    s0 = [float(gx.mean()), float(gy.mean()), 1e-4]
    F = terms((lon - c0[0]) * 4, (lat - c0[1]) * 4)
    G = terms((gx - s0[0]) * s0[2], (gy - s0[1]) * s0[2])
    cx, cy = (np.linalg.lstsq(F, v, rcond=None)[0] for v in (gx, gy))
    cl, ct = (np.linalg.lstsq(G, v, rcond=None)[0] for v in (lon - c0[0], lat - c0[1]))
    err = max(np.abs(F @ cx - gx).max(), np.abs(F @ cy - gy).max()) * UNIT
    err2 = max(np.abs(G @ cl - lon + c0[0]).max(), np.abs(G @ ct - lat + c0[1]).max()) * 111000
    print(f"  projection fit: worst error {err:.2f} m forward, {err2:.2f} m back")
    r = lambda v: [float(f"{t:.10g}") for t in v]  # noqa: E731
    return {"c": c0, "s": s0, "x": r(cx), "y": r(cy), "lon": r(cl), "lat": r(ct)}


def load_package(prob):
    """Blocks the first $40M of the list would make calm, with the City projects that list takes as built. Miles are the list's own."""
    q = pd.read_csv(LIST_CSV, keep_default_na=False)
    q = q[q["running_cost_musd"].astype(float) <= PACKAGE_MUSD]
    units = {int(u) for r in q["units"] for u in str(r).split()} | set(funded.units())
    nb = set(q.loc[q["kind"] == "quiet street", "name"])
    routes = [f["properties"] for f in json.loads(ROUTES.read_text(encoding="utf-8"))["features"]]
    assert nb <= {r["name"] for r in routes}, "a Neighborhood Bikeway on the list has no route"
    edges = {e for r in routes if r["name"] in nb for e in r["streets_built"].split()}
    on = pd.Series(prob.edge_id).astype(str).isin(edges).to_numpy() & (prob.edge_unit >= 0)
    n = len(prob.units)
    share = np.bincount(prob.edge_unit[on], prob.edge_miles[on], n) / np.maximum(np.bincount(prob.edge_unit[prob.edge_unit >= 0], prob.edge_miles[prob.edge_unit >= 0], n), 1e-9)
    covered = np.flatnonzero(share >= 0.5)
    print(f"  Neighborhood Bikeways cover {len(covered)} fast blocks: {prob.units['label'].iloc[covered].fillna('unnamed').tolist()}")
    return np.array(sorted(units | set(covered.tolist())), np.int64), f"The first ${PACKAGE_MUSD:.0f}M of our list", float(q["miles"].astype(float).sum()), LIST_CSV.name


def font_css() -> str:
    """IBM Plex Sans (SIL Open Font License), embedded so the page makes no font request."""
    folder = WORK / "fonts"
    folder.mkdir(parents=True, exist_ok=True)
    css = []
    names = {w: f"ibm-plex-sans-latin-{w}-normal.woff2" for w in (400, 600)}
    if not all((folder / f).exists() for f in names.values()):
        try:
            url = "https://registry.npmjs.org/@fontsource/ibm-plex-sans/-/ibm-plex-sans-5.2.6.tgz"
            with urllib.request.urlopen(url, timeout=60) as r, tarfile.open(fileobj=io.BytesIO(r.read())) as tf:
                for f in names.values():
                    (folder / f).write_bytes(tf.extractfile(f"package/files/{f}").read())
        except Exception as ex:  # noqa: BLE001
            print(f"  fonts not available ({ex}); the page falls back to the system font")
            return ""
    for w, f in names.items():
        data = base64.b64encode((folder / f).read_bytes()).decode("ascii")
        css.append(f'@font-face{{font-family:"IBM Plex Sans";font-style:normal;font-weight:{w};font-display:swap;'
                   f'src:url(data:font/woff2;base64,{data}) format("woff2")}}')
    return "/* IBM Plex Sans, Copyright IBM Corp., SIL Open Font License 1.1 */\n" + "\n".join(css)


def build(cfg, prob):
    austin = load_austin_boundary(cfg).geometry.iloc[0]
    print("[FrontDoor] Cropping and merging the network...")
    e, a, b, keep, clip = crop_network(cfg, prob, austin)
    places, parks, jobs = load_destinations(cfg, clip)
    groups, job_nodes = snap_destinations(prob, a, b, keep, places, parks, jobs)
    needed = np.zeros(len(prob.node_ids), bool)
    needed[job_nodes.index.to_numpy()] = True
    for g in groups:
        needed[g[2]] = True
    kept = prune_dead_ends(e, a, b, keep, needed)
    print(f"  kept {kept.sum():,} of {len(keep):,} edges, {needed.sum():,} destination nodes")
    chains = contract(prob, e, a, b, kept, needed)

    units = np.unique(prob.edge_unit[kept & (prob.edge_unit >= 0)])
    unit_no = np.full(len(prob.units), -1, np.int64)
    unit_no[units] = np.arange(len(units))
    info = describe_units(prob, e, a, b, kept, units)
    pkg, label, miles, source = load_package(prob)
    in_pkg = np.zeros(len(prob.units), bool)
    in_pkg[pkg] = True
    pipe = prob.units["pipeline"].to_numpy()
    strings: dict[str, int] = {"": 0}
    sid = lambda s: strings.setdefault(s, len(strings))  # noqa: E731
    u_rows = [[sid(info[k][0]), sid(info[k][1]), round(info[k][2] * 1000), info[k][3], info[k][4],
               info[k][5] + 2 * info[k][6] + 4 * int(pipe[k]) + 8 * int(in_pkg[k]) + 16 * info[k][7]] for k in units]

    order = pd.Series(e["street"].to_numpy()[kept]).loc[lambda s: s != ""].value_counts().index
    name_no = {s: i + 1 for i, s in enumerate(order)}
    x0, y0, x1, y1 = clip.bounds
    origin = np.array([np.floor(x0 / 100) * 100 - 200, np.floor(y0 / 100) * 100 - 200])
    net, geo, new, n_nodes, n_edges = pack_network(prob, e, a, b, chains, origin, unit_no, name_no)

    dest = Writer()
    jn = sorted((int(new[v]), int(c)) for v, c in job_nodes.items() if new[v] >= 0)
    dest.u(len(jn))
    p = 0
    for v, c in jn:
        dest.u(v - p); dest.u(c)
        p = v
    groups = [(c, nm, [int(new[v]) for v in ns if new[v] >= 0], xy) for c, nm, ns, xy in groups]
    groups = [g for g in groups if g[2]]
    dest.u(len(groups))
    for c, _, ns, xy in groups:
        q = np.rint((np.asarray(xy) - origin) / UNIT).astype(int)
        dest.u(CATS.index(c)); dest.u(max(q[0], 0)); dest.u(max(q[1], 0)); dest.u(len(ns))
        for v in ns:
            dest.u(v)
    ctx, dl = pack_context(cfg, clip, origin)
    lab = gpd.GeoSeries(gpd.points_from_xy([t[1] for t in LABELS], [t[2] for t in LABELS]), crs=4326).to_crs(cfg.metric_crs)
    labels = [[t[0], round((q.x - origin[0]) / UNIT), round((q.y - origin[1]) / UNIT), t[3], t[4]] for t, q in zip(LABELS, lab)]
    meta = {
        "unit": UNIT, "len": LEN_UNIT, "reach": REACH_M, "detour": DETOUR, "snap": SNAP_M,
        "w": int(np.ceil((x1 - origin[0]) / UNIT)) + 100, "h": int(np.ceil((y1 - origin[1]) / UNIT)) + 100,
        "proj": fit_projection(cfg, clip.bounds, origin), "cats": CATS,
        "pkg": {"label": label, "miles": round(miles, 1)}, "districts": dl, "labels": labels,
        "streets": street_labels(prob, e, a, b, kept, origin, name_no),
        "example": EXAMPLE, "names": [""] + list(order), "str": list(strings), "units": u_rows, "places": [g[1] for g in groups],
    }
    cnt = pd.Series([g[0] for g in groups]).value_counts().to_dict()
    print(f"  {n_nodes:,} nodes, {n_edges:,} edges, {len(units):,} links, {len(jn):,} job nodes, places {cnt}")
    print(f"  first package: {label} ({miles:.1f} mi, {source})")
    blobs = {"net": net.b64(), "geo": geo.b64(), "dest": dest.b64(), "ctx": ctx.b64()}
    text = json.dumps(meta, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    print("  sizes KB: " + ", ".join(f"{k} {len(v) // 1024}" for k, v in {**blobs, "meta": text}.items()))
    html = TEMPLATE.replace("/*FONTS*/", font_css()).replace("@@META@@", text)
    for k, v in blobs.items():
        html = html.replace(f"@@{k.upper()}@@", v)
    OUT_HTML.write_text(html, encoding="utf-8")
    js = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
    if shutil.which("node"):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
            fh.write("\n;\n".join(js))
        subprocess.run(["node", "--check", fh.name], check=True)
        Path(fh.name).unlink()
    print(f"[FrontDoor] Wrote {OUT_HTML.relative_to(ROOT)} ({OUT_HTML.stat().st_size / 1e6:.2f} MB)")
    return dict(e=e, a=a, b=b, keep=keep, kept=kept, austin=austin, groups_full=(places, parks, jobs), pkg=pkg)


# --- the page ---------------------------------------------------------------------------------------------------------
TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'" />
<meta name="referrer" content="no-referrer" />
<title>Austin Bike Gaps: From Your Door</title>
<meta name="description" content="Tap where you live in Austin and see how far you can ride without fast traffic, and which single missing link would open up the most." />
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%230072b2'/%3E%3Ccircle cx='10' cy='21' r='4.5' fill='none' stroke='%23fff' stroke-width='2.4'/%3E%3Ccircle cx='22' cy='21' r='4.5' fill='none' stroke='%23fff' stroke-width='2.4'/%3E%3Cpath d='M10 21l5-9h6l1 9M15 12l4 9' fill='none' stroke='%23fff' stroke-width='2'/%3E%3C/svg%3E" />
<style>
/*FONTS*/
:root { --background:#ffffff; --card:#f5f7f9; --border:#dde2e7; --foreground:#11161b; --muted-foreground:#4b5563; --placeholder:#6b7280;
  --primary:#0072b2; --primary-foreground:#ffffff; --accent:#e0f0fa; --link:#0072b2; --reach:#0072b2; --fast:#c2410c; --gap:#e69f00; --gap-ink:#11161b; --opens:#007a5a; --track:#dbe2e9; }
html.dark { --background:#0d1117; --card:#151b23; --border:#26303d; --foreground:#eef2f6; --muted-foreground:#9aa7b6; --placeholder:#8593a5;
  --primary:#0277b5; --primary-foreground:#ffffff; --accent:#16324a; --link:#56b4e9; --reach:#56b4e9; --fast:#ff6b35; --gap:#fde047; --gap-ink:#11161b; --opens:#2dd4bf; --track:#2a3543; }
* { box-sizing: border-box; }
html, body { height: 100%; margin: 0; padding: 0; overflow: hidden; }
body { font-family: "IBM Plex Sans", ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; font-size: 16px; line-height: 1.45;
  background: var(--background); color: var(--foreground); display: flex; flex-direction: column; height: 100vh; height: 100dvh; -webkit-text-size-adjust: 100%; -webkit-font-smoothing: antialiased; }
button, input { font: inherit; color: inherit; }
button { cursor: pointer; -webkit-tap-highlight-color: transparent; }
a { color: var(--link); }
button:focus-visible, a:focus-visible, input:focus-visible, summary:focus-visible, canvas:focus-visible { outline: 2px solid var(--link); outline-offset: 2px; }
canvas:focus-visible { outline-offset: -3px; }
[hidden] { display: none !important; }
.num { font-variant-numeric: tabular-nums; }
.muted { color: var(--muted-foreground); }

header { flex: none; display: flex; align-items: center; gap: 12px; min-height: 48px; padding: 6px 12px; border-bottom: 1px solid var(--border); position: relative; z-index: 5; }
.brand { font-weight: 600; font-size: 1.0625rem; letter-spacing: -0.02em; color: var(--foreground); text-decoration: none; white-space: nowrap; margin-right: auto; }
.icon-btn { width: 36px; height: 36px; display: inline-flex; align-items: center; justify-content: center; border: 1px solid var(--border); border-radius: 6px; background: transparent; color: var(--muted-foreground); }
nav.wide { display: none; }
nav a { color: var(--muted-foreground); text-decoration: none; font-weight: 500; font-size: 0.875rem; white-space: nowrap; }
nav a:hover { color: var(--foreground); }
nav a[aria-current] { color: var(--foreground); font-weight: 600; }
details.menu { position: relative; }
details.menu summary { list-style: none; height: 36px; display: inline-flex; align-items: center; padding: 0 12px; border: 1px solid var(--border); border-radius: 6px; font-size: 0.875rem; font-weight: 500; cursor: pointer; }
details.menu summary::-webkit-details-marker { display: none; }
details.menu nav { position: absolute; right: 0; top: 42px; background: var(--background); border: 1px solid var(--border); border-radius: 6px; padding: 6px 0; min-width: 190px; box-shadow: 0 6px 20px rgba(0,0,0,.16); }
details.menu nav a { display: block; padding: 10px 14px; font-size: 0.9375rem; }

main { flex: 1 1 0; min-height: 0; display: flex; flex-direction: column; }
#mapWrap { flex: 0 0 var(--map-h, 46%); min-height: 120px; position: relative; overflow: hidden; background: var(--card); }
#map { width: 100%; height: 100%; display: block; touch-action: none; cursor: crosshair; }
#grip { flex: none; height: 22px; display: flex; align-items: center; justify-content: center; touch-action: none; cursor: ns-resize; border: 0; border-top: 1px solid var(--border); background: var(--background); width: 100%; padding: 0; }
#grip span { width: 40px; height: 4px; border-radius: 2px; background: var(--placeholder); opacity: .55; }
#panel { flex: 1 1 0; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 4px 16px 32px; }

.map-btns { position: absolute; top: 10px; right: 10px; display: flex; flex-direction: column; border: 1px solid var(--border); border-radius: 6px; overflow: hidden; background: var(--background); box-shadow: 0 1px 3px rgba(0,0,0,.12); }
.map-btns button { width: 40px; height: 40px; border: 0; border-bottom: 1px solid var(--border); background: transparent; font-weight: 600; font-size: 1.05rem; }
.map-btns button:last-child { border-bottom: 0; font-size: 0.8125rem; }
#legend { position: absolute; left: 8px; bottom: 8px; font-size: 0.75rem; line-height: 1.3; background: var(--background); border: 1px solid var(--border); border-radius: 6px; padding: 5px 8px; display: grid; gap: 2px; pointer-events: none; }
#legend div { display: flex; align-items: center; gap: 6px; }
#legend svg { flex: none; }
#scale { position: absolute; right: 10px; bottom: 8px; font-size: 0.75rem; background: var(--background); border: 1px solid var(--border); border-radius: 6px; padding: 3px 7px; pointer-events: none; display: flex; align-items: center; gap: 6px; }
#scale i { display: block; height: 5px; border: solid var(--foreground); border-width: 0 1.5px 1.5px; }
#toast { position: absolute; left: 50%; top: 12px; transform: translateX(-50%); max-width: calc(100% - 120px); width: max-content; background: var(--foreground); color: var(--background); border-radius: 6px; padding: 8px 12px; font-size: 0.875rem; }
#toast button { border: 0; background: none; padding: 0 0 0 10px; font-weight: 600; text-decoration: underline; color: inherit; }

h1 { font-size: 1.375rem; line-height: 1.2; letter-spacing: -0.02em; font-weight: 600; margin: 6px 0 8px; text-wrap: balance; }
h2 { font-size: 1.125rem; line-height: 1.25; letter-spacing: -0.015em; font-weight: 600; margin: 0 0 4px; }
p { margin: 0 0 10px; }
section { padding-top: 18px; margin-top: 18px; border-top: 1px solid var(--border); }
.small { font-size: 0.875rem; }
.row { display: flex; gap: 8px; flex-wrap: wrap; }
.btn { min-height: 44px; padding: 0 14px; border-radius: 6px; border: 1px solid var(--border); background: var(--background); font-weight: 500; font-size: 0.9375rem; }
.btn.main { background: var(--primary); border-color: var(--primary); color: var(--primary-foreground); font-weight: 600; }
.search { position: relative; margin: 10px 0; }
.search input { width: 100%; height: 44px; padding: 0 12px; border-radius: 6px; border: 1px solid var(--border); background: var(--background); font-size: 1rem; }
.search input::placeholder { color: var(--placeholder); }
#hits { position: absolute; left: 0; right: 0; top: 48px; z-index: 4; margin: 0; padding: 4px 0; list-style: none; background: var(--background); border: 1px solid var(--border); border-radius: 6px; box-shadow: 0 6px 20px rgba(0,0,0,.16); max-height: 260px; overflow: auto; }
#hits li { padding: 10px 12px; font-size: 0.9375rem; cursor: pointer; }
#hits li[aria-selected="true"], #hits li:hover { background: var(--accent); }
.from { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; font-size: 0.875rem; margin-bottom: 10px; }
.from b { font-weight: 600; }
.linkish { border: 0; background: none; padding: 6px 0; color: var(--link); text-decoration: underline; text-underline-offset: 2px; font-size: 0.875rem; }

.range { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; font-size: 0.9375rem; }
.range div { flex: 1; display: grid; grid-template-columns: repeat(4, 1fr); border: 1px solid var(--border); border-radius: 6px; overflow: hidden; }
.range button { min-height: 44px; border: 0; border-right: 1px solid var(--border); background: var(--background); font-weight: 500; font-size: 0.9375rem; }
.range button:last-child { border-right: 0; }
.range button[aria-pressed="true"] { background: var(--primary); color: var(--primary-foreground); }
.nets { display: grid; grid-template-columns: repeat(4, 1fr); border: 1px solid var(--border); border-radius: 6px; overflow: hidden; }
.nets button { border: 0; border-right: 1px solid var(--border); background: var(--background); padding: 8px 3px 9px; text-align: center; min-width: 0; }
.nets button:last-child { border-right: 0; }
.nets .pct { display: block; font-size: 1.25rem; font-weight: 600; letter-spacing: -0.02em; line-height: 1.2; }
.nets .lbl { display: block; font-size: 0.75rem; line-height: 1.2; color: var(--muted-foreground); }
.nets button[aria-pressed="true"] { background: var(--primary); color: var(--primary-foreground); }
.nets button[aria-pressed="true"] .lbl { color: inherit; }
#netNote { font-size: 0.875rem; margin: 8px 0 12px; }
.answer { font-size: 1.125rem; line-height: 1.35; font-weight: 600; letter-spacing: -0.01em; margin: 0 0 6px; text-wrap: pretty; }

.cats { margin: 10px 0 0; border-top: 1px solid var(--border); }
.cat { display: grid; grid-template-columns: 7rem 1fr 6.4rem; align-items: center; gap: 10px; width: 100%; min-height: 44px; border: 0; border-bottom: 1px solid var(--border); background: none; text-align: left; padding: 6px 4px; font-size: 0.9375rem; }
.cat[aria-pressed="true"] { background: var(--accent); }
.cat .bar { position: relative; height: 10px; border-radius: 2px; background: var(--track); overflow: hidden; }
.cat .bar i { position: absolute; inset: 0 auto 0 0; background: var(--reach); }
.cat .bar b { position: absolute; top: 0; bottom: 0; width: 2px; background: var(--foreground); }
.cat .val { text-align: right; white-space: nowrap; }
.cat .val small { color: var(--muted-foreground); font-size: 0.8125rem; }

.places { padding: 10px 4px 4px; }
.places ul { list-style: none; margin: 0 0 6px; padding: 0; }
.places li button { width: 100%; text-align: left; border: 0; background: none; padding: 9px 0; min-height: 44px; display: grid; grid-template-columns: 18px 1fr auto; gap: 8px; align-items: center; border-bottom: 1px solid var(--border); font-size: 0.9375rem; }
.places li button[aria-pressed="true"] { background: var(--accent); }
.why { background: var(--card); border: 1px solid var(--border); border-radius: 6px; padding: 10px 12px; margin: 8px 0; font-size: 0.9375rem; }
.why ul { margin: 6px 0 0; padding-left: 18px; }

.card { display: grid; grid-template-columns: 30px 1fr; gap: 10px; width: 100%; text-align: left; border: 1px solid var(--border); border-radius: 6px; background: var(--background); padding: 12px; margin-top: 10px; }
.card[aria-pressed="true"] { border-color: var(--link); box-shadow: inset 0 0 0 1px var(--link); }
.badge { width: 28px; height: 28px; border-radius: 50%; background: var(--gap); color: var(--gap-ink); border: 2px solid var(--gap-ink); display: inline-flex; align-items: center; justify-content: center; font-weight: 600; font-size: 0.875rem; }
.card .t { font-weight: 600; font-size: 1rem; line-height: 1.3; display: block; }
.card .g { display: block; margin-top: 4px; font-size: 0.9375rem; }
.card .g strong { color: var(--opens); font-weight: 600; }
.card .m { display: block; margin-top: 4px; font-size: 0.8125rem; color: var(--muted-foreground); }
.note { border-left: 3px solid var(--gap); padding: 2px 0 2px 12px; margin: 12px 0; font-size: 0.9375rem; }
.say { font-size: 1.0625rem; line-height: 1.4; margin: 12px 0 2px; }
.prog { height: 4px; border-radius: 2px; background: var(--track); overflow: hidden; margin: 10px 0; }
.prog i { display: block; height: 100%; width: 0; background: var(--reach); }
.about { border-top: 1px solid var(--border); margin-top: 18px; padding-top: 14px; }
.about summary { font-weight: 600; cursor: pointer; min-height: 32px; }
.about ul { padding-left: 18px; margin: 8px 0; }
.about li { margin-bottom: 7px; }
#boot { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: 0.9375rem; color: var(--muted-foreground); }

.nb { white-space: nowrap; }
@media (hover: hover) {
  .icon-btn:hover { color: var(--foreground); background: var(--card); }
  .map-btns button:hover { background: var(--card); }
  .btn:hover { background: var(--card); }
  .nets button:not([aria-pressed="true"]):hover, .range button:not([aria-pressed="true"]):hover { background: var(--card); }
  .cat:not([aria-pressed="true"]):hover { background: var(--card); }
  .card:not([aria-pressed="true"]):hover { background: var(--card); }
}
@media (min-width: 900px) {
  header { padding: 8px 20px; min-height: 56px; }
  nav.wide { display: flex; gap: 22px; align-items: center; }
  nav.wide a[aria-current] { border-bottom: 2px solid var(--link); padding-bottom: 2px; }
  details.menu { display: none; }
  main { flex-direction: row-reverse; }
  #mapWrap { flex: 1 1 0; }
  #grip { display: none; }
  #panel { flex: 0 0 26.5rem; border-right: 1px solid var(--border); padding: 14px 20px 32px; }
  #legend { left: 12px; bottom: 12px; font-size: 0.8125rem; padding: 7px 10px; }
  #scale { right: 12px; bottom: 12px; }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; scroll-behavior: auto !important; } }
</style>
<script>
(function () {
  var saved = null;
  try { saved = localStorage.getItem("atx-bike-theme"); } catch (e) {}
  var dark = saved ? saved === "dark" : (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", !!dark);
  document.documentElement.classList.toggle("light", !dark);
})();
</script>
</head>
<body>
<header>
  <a class="brand" href="index.html">Austin Bike Gaps</a>
  <nav class="wide" aria-label="Site sections">
    <a href="index.html">Spending Map</a>
    <a href="evaluation.html">Bike Plan</a>
    <a href="map.html">Gap Map</a>
    <a href="neighborhood-bikeways.html">Neighborhood Bikeways</a>
    <a href="spending-plan.html">Spending Details</a>
  </nav>
  <details class="menu">
    <summary>Pages</summary>
    <nav aria-label="Site sections, phone">
      <a href="index.html">Spending Map</a>
      <a href="evaluation.html">Bike Plan</a>
      <a href="map.html">Gap Map</a>
      <a href="front-door.html" aria-current="page">From Your Door</a>
      <a href="neighborhood-bikeways.html">Neighborhood Bikeways</a>
      <a href="spending-plan.html">Spending Details</a>
    </nav>
  </details>
  <button id="themeBtn" class="icon-btn" type="button" aria-label="Switch to dark mode">
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path id="themeIcon" d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z"/></svg>
  </button>
</header>

<main>
  <div id="mapWrap">
    <canvas id="map" tabindex="0" role="application" aria-label="Map of Austin streets. Tap to set your starting point. With a keyboard: arrow keys move the map, plus and minus zoom, Enter sets the start at the center."></canvas>
    <div id="boot">Loading the street network&hellip;</div>
    <div class="map-btns">
      <button type="button" id="zin" aria-label="Zoom in">+</button>
      <button type="button" id="zout" aria-label="Zoom out">&minus;</button>
      <button type="button" id="zfit" aria-label="Show the whole reachable area">Fit</button>
    </div>
    <div id="legend" hidden></div>
    <div id="scale" hidden><i></i><span class="num"></span></div>
    <div id="toast" role="status" hidden></div>
  </div>
  <button id="grip" type="button" aria-label="Resize the map: switch between a bigger map and bigger results"><span></span></button>

  <div id="panel">
    <div id="intro">
      <h1>How far can you ride from your door without fast traffic?</h1>
      <p class="muted">Tap the map where you live. You will see what is a calm ride away today, and which single missing link would open up the most for you.</p>
    </div>
    <div class="row" id="starters">
      <button type="button" class="btn main" id="locBtn">Use my location</button>
      <button type="button" class="btn" id="exBtn">Show an example</button>
    </div>
    <div class="search" id="searchBox">
      <input id="q" type="text" inputmode="search" autocomplete="off" autocapitalize="off" spellcheck="false" role="combobox" aria-expanded="false" aria-controls="hits" aria-label="Find a street corner" placeholder="Or type a corner: Burnet &amp; 45th" />
      <ul id="hits" role="listbox" aria-label="Matching corners" hidden></ul>
    </div>
    <p class="small muted" id="privacy">All the math runs on this device. Your location is never sent anywhere, and this page is blocked from making any network request.</p>

    <div id="result" hidden>
      <div class="from"><span id="fromText"></span><button type="button" class="linkish" id="changeBtn">Change</button></div>
      <div class="range"><span id="rangeLbl">Look within</span><div role="group" aria-labelledby="rangeLbl" id="range"></div></div>
      <p class="small muted" id="rangeNote" hidden>Our map stops 3 miles past the city limits, so near the edge of Austin some places within 5 miles are missing.</p>
      <div class="nets" role="group" aria-label="Which network?" id="nets"></div>
      <p id="netNote" class="muted"></p>
      <p class="answer" id="answer" aria-live="polite"></p>
      <p class="small muted" id="answerSub"></p>
      <div class="cats" id="cats"></div>
      <div id="places"></div>

      <section aria-labelledby="linkH" style="border-top:0;padding-top:0;margin-top:22px">
        <h2 id="linkH">Your missing link</h2>
        <p class="small muted" id="linkSub"></p>
        <div class="prog" id="prog" hidden><i></i></div>
        <div id="links" aria-live="polite"></div>
      </section>

      <section aria-labelledby="shareH">
        <h2 id="shareH">Share this view</h2>
        <p class="small muted">The link contains your approximate location, rounded to about 100 meters (a city block). Anyone you send it to can see roughly where you started, so pick a nearby corner first if you prefer.</p>
        <div class="row"><button type="button" class="btn" id="shareBtn">Copy link</button></div>
      </section>
    </div>

    <details class="about">
      <summary>How this works, and what it leaves out</summary>
      <ul class="small">
        <li><strong>Calm</strong> means traffic stress level 1 or 2: slow neighborhood streets, trails, and streets with protected bike lanes. Speed, lanes, traffic counts and bike facilities come from City of Austin, TxDOT and OpenStreetMap data. It is a model, not a survey of how each street feels.</li>
        <li><strong>Nearby</strong> means within 3 miles by the most direct street route, or whatever distance you pick. A place counts as a calm ride away when the calm route is less than 30% longer than the direct one, the same rule as the rest of this site.</li>
        <li><strong>The percentage</strong> is the average of seven shares: jobs, groceries, schools, parks, libraries, clinics and frequent bus stops. Each kind counts equally.</li>
        <li><strong>Missing links</strong> are pieces of fast street about 0.3 miles long. Each is tested on its own by re-running the routes from your spot. Short turn lanes at its ends come with it.</li>
        <li><strong>Likely too generous:</strong> the model lets you cross a busy street at any corner, and treats driveways and parking lots as calm. Hills, heat, pavement, one-way streets and how safe a crossing feels are not included, so real reach is often smaller. A separate path beside a highway, such as the finished parts along I-35, also counts as calm.</li>
        <li><strong>Can be too harsh:</strong> if your building has a back way out that the map does not know, the page may say you are cut off when you are not. Drag the pin to the street you would really use.</li>
        <li><strong>Jobs</strong> are 2024 Census counts by block. <strong>Groceries</strong> are supermarkets and grocers, not convenience stores. <strong>Parks</strong> are City of Austin parks. <strong>Frequent bus stops</strong> have one route coming about every 15 minutes on weekdays. Clinics, groceries and libraries come from OpenStreetMap and will miss some places.</li>
        <li>A project counts here once it is finished or under construction, by the City's tracker in December 2026. Projects the City only lists as active do not count. This is an independent analysis, not a City of Austin page.</li>
      </ul>
      <p class="small"><a href="evaluation.html#methodology">Read the full methodology</a>, <a href="spending-plan.html">explore the Spending Plan</a>, or <a href="map.html">see every ranked street</a>.</p>
    </details>
  </div>
</main>

<script type="application/json" id="d-meta">@@META@@</script>
<script type="text/plain" id="d-net">@@NET@@</script>
<script type="text/plain" id="d-geo">@@GEO@@</script>
<script type="text/plain" id="d-dest">@@DEST@@</script>
<script type="text/plain" id="d-ctx">@@CTX@@</script>
<script>
(function () {
"use strict";
const $ = id => document.getElementById(id);
const T0 = performance.now();

// ---------------------------------------------------------------- unpack
const M = JSON.parse($("d-meta").textContent);
function reader(id) {
  const el = $(id), s = el.textContent.trim();
  let b;
  if (Uint8Array.fromBase64) b = Uint8Array.fromBase64(s);
  else { const t = atob(s), n = t.length; b = new Uint8Array(n); for (let i = 0; i < n; i++) b[i] = t.charCodeAt(i); }
  el.remove();
  let p = 0;
  const u = () => { let r = 0, k = 0, c; do { c = b[p++]; r |= (c & 127) << k; k += 7; } while (c > 127); return r; };
  const z = () => { const v = u(); return v & 1 ? -((v + 1) >> 1) : v >> 1; };
  return { u, z };
}
const { u: nu, z: nz } = reader("d-net");
const N = nu(), E = nu();
const NX = new Int16Array(N), NY = new Int16Array(N);
for (let i = 0, x = 0, y = 0; i < N; i++) { x += nz(); y += nz(); NX[i] = x; NY[i] = y; }
const EA = new Int32Array(E), EB = new Int32Array(E), EL = new Int32Array(E), EU = new Int16Array(E).fill(-1), EN = new Uint16Array(E);
const ER = new Uint8Array(E), EF = new Uint8Array(E);   // street size; flags: 1 scrap, 2 calm in the full plan
{
  let e = 0;
  const cnt = new Uint16Array(N);
  for (let i = 0; i < N; i++) cnt[i] = nu();
  for (let i = 0; i < N; i++) for (let k = cnt[i]; k > 0; k--, e++) {
    EA[e] = i; EB[e] = i + nu(); EL[e] = nu();
    const c = nu(), q = (c / 6) | 0;
    ER[e] = c - 6 * q;
    if (q < 2) EF[e] = q; else { EU[e] = (q - 2) >> 1; EF[e] = (q & 1) << 1; }
    EN[e] = nu();
  }
}
const GP = new Uint32Array(E + 1);
let GX, GY;
{
  const { u, z } = reader("d-geo");
  let gx = new Int16Array(E * 3), gy = new Int16Array(E * 3), n = 0;
  for (let e = 0; e < E; e++) {
    GP[e] = n;
    let x = NX[EA[e]], y = NY[EA[e]];
    const k = u();
    if (n + k > gx.length) { const a = new Int16Array(gx.length * 2), b = new Int16Array(gx.length * 2); a.set(gx); b.set(gy); gx = a; gy = b; }
    for (let j = 0; j < k; j++, n++) { x += z(); y += z(); gx[n] = x; gy[n] = y; }
  }
  GP[E] = n; GX = gx; GY = gy;
}
// arcs
const AP = new Int32Array(N + 1), AN = new Int32Array(2 * E), AE = new Int32Array(2 * E);
{
  for (let e = 0; e < E; e++) if (EA[e] !== EB[e]) { AP[EA[e] + 1]++; AP[EB[e] + 1]++; }
  for (let i = 0; i < N; i++) AP[i + 1] += AP[i];
  const at = AP.slice(0, N);
  for (let e = 0; e < E; e++) if (EA[e] !== EB[e]) { let k = at[EA[e]]++; AN[k] = EB[e]; AE[k] = e; k = at[EB[e]]++; AN[k] = EA[e]; AE[k] = e; }
}
// links ("units"): name, span, thousandths of a mile, district, status, flags 1 state road, 2 tiny, 4 under construction,
// 8 first package, 16 the planned bikeway would not make it calm
const NU = M.units.length;
const U = M.units.map(a => ({ street: M.str[a[0]], span: M.str[a[1]], mi: a[2] / 1000, d: a[3], st: a[4], tx: !!(a[5] & 1), tiny: !!(a[5] & 2), pipe: !!(a[5] & 4), pkg: !!(a[5] & 8), weak: !!(a[5] & 16) }));
const UP = new Int32Array(NU + 1), UE = new Int32Array(E);
{
  for (let e = 0; e < E; e++) if (EU[e] >= 0) UP[EU[e] + 1]++;
  for (let i = 0; i < NU; i++) UP[i + 1] += UP[i];
  const at = UP.slice(0, NU);
  for (let e = 0; e < E; e++) if (EU[e] >= 0) UE[at[EU[e]]++] = e;
}
// places
const NC = M.cats.length, NJ = new Int32Array(N);
const { u: du } = reader("d-dest");
const jobNodes = new Int32Array(du());
for (let i = 0, p = 0; i < jobNodes.length; i++) { p += du(); jobNodes[i] = p; NJ[p] = du(); }
const NG = du(), GC = new Uint8Array(NG), GXY = new Int32Array(2 * NG), GN = [];
const nodeGroups = new Map();
for (let g = 0; g < NG; g++) {
  GC[g] = du(); GXY[2 * g] = du(); GXY[2 * g + 1] = du();
  const l = new Int32Array(du());
  for (let j = 0; j < l.length; j++) { l[j] = du(); const m = nodeGroups.get(l[j]); if (m) m.push(g); else nodeGroups.set(l[j], [g]); }
  GN.push(l);
}
const HASG = new Uint8Array(N);
for (const k of nodeGroups.keys()) HASG[k] = 1;
// map context
const cu = reader("d-ctx");
function shapes() {
  const out = [];
  for (let k = cu.u(); k > 0; k--) {
    const n = cu.u(), a = new Int16Array(2 * n);
    for (let j = 0, x = 0, y = 0; j < n; j++) { x += cu.z(); y += cu.z(); a[2 * j] = x; a[2 * j + 1] = y; }
    out.push(a);
  }
  return out;
}
const DIST = [];
for (let k = cu.u(); k > 0; k--) DIST.push({ d: cu.u(), rings: shapes() });
const PARKS = shapes(), LAKES = shapes(), CREEKS = shapes(), FREEWAYS = shapes(), RAILS = shapes();

// networks a calm rider may use: today, with construction finished, plus the first package, full plan
const NETS = ["today", "underway", "package", "plan"];
const OPEN = NETS.map(() => new Uint8Array(E));
for (let e = 0; e < E; e++) {
  const k = EU[e];
  if (k < 0) { OPEN[0][e] = OPEN[1][e] = OPEN[2][e] = OPEN[3][e] = 1; continue; }
  const f = U[k].pipe ? 1 : 0;
  OPEN[1][e] = f; OPEN[2][e] = f || U[k].pkg ? 1 : 0; OPEN[3][e] = f || (EF[e] & 2) ? 1 : 0;
}

// grid for drawing and snapping: 500 m cells
const CELL = 250, GW = Math.ceil(M.w / CELL) + 1, GH = Math.ceil(M.h / CELL) + 1;
const CP = new Int32Array(GW * GH + 1);
let CE;
{
  const x0 = new Uint8Array(E), x1 = new Uint8Array(E), y0 = new Uint8Array(E), y1 = new Uint8Array(E);
  for (let e = 0; e < E; e++) {
    let ax = NX[EA[e]], bx = ax, ay = NY[EA[e]], by = ay;
    const px = NX[EB[e]], py = NY[EB[e]];
    if (px < ax) ax = px; if (px > bx) bx = px; if (py < ay) ay = py; if (py > by) by = py;
    for (let j = GP[e]; j < GP[e + 1]; j++) { const x = GX[j], y = GY[j]; if (x < ax) ax = x; if (x > bx) bx = x; if (y < ay) ay = y; if (y > by) by = y; }
    x0[e] = Math.max(0, ax / CELL); x1[e] = Math.max(0, bx / CELL); y0[e] = Math.max(0, ay / CELL); y1[e] = Math.max(0, by / CELL);
    for (let r = y0[e]; r <= y1[e]; r++) for (let c = x0[e]; c <= x1[e]; c++) CP[r * GW + c + 1]++;
  }
  for (let i = 0; i < GW * GH; i++) CP[i + 1] += CP[i];
  CE = new Int32Array(CP[GW * GH]);
  const at = CP.slice(0, GW * GH);
  for (let e = 0; e < E; e++) for (let r = y0[e]; r <= y1[e]; r++) for (let c = x0[e]; c <= x1[e]; c++) CE[at[r * GW + c]++] = e;
}

// ---------------------------------------------------------------- longitude, latitude <-> map units
const P = M.proj;
function poly(c, u, v) { let s = 0, k = 0, pu = 1; for (let i = 0; i < 4; i++) { let q = pu; for (let j = 0; j < 4 - i; j++) { s += c[k++] * q; q *= v; } pu *= u; } return s; }
const toXY = (lon, lat) => { const u = (lon - P.c[0]) * 4, v = (lat - P.c[1]) * 4; return [poly(P.x, u, v), poly(P.y, u, v)]; };
const toLL = (x, y) => { const u = (x - P.s[0]) * P.s[2], v = (y - P.s[1]) * P.s[2]; return [P.c[0] + poly(P.lon, u, v), P.c[1] + poly(P.lat, u, v)]; };

// ---------------------------------------------------------------- shortest paths (typed-array binary heap)
const INF = 0x3fffffff, RANGES = [1, 2, 3, 5];
let DMAX = 0, CMAX = 0;                                  // how far counts as nearby, and how far a calm way around may run
const setReach = mi => { const m = mi === 3 ? M.reach : mi * 1609.344; DMAX = Math.floor(m / M.len); CMAX = Math.floor(M.detour * m / M.len); };
setReach(3);
const HD = new Int32Array(1 << 19), HN = new Int32Array(1 << 19);
let hs = 0;
function push(d, n) { let i = hs++; while (i > 0) { const p = (i - 1) >> 1; if (HD[p] <= d) break; HD[i] = HD[p]; HN[i] = HN[p]; i = p; } HD[i] = d; HN[i] = n; }
const LOGN = new Int32Array(1 << 21), LOGV = new Int32Array(1 << 21);
let logN = 0;
/** Settle the heap over open edges; every change is logged so a test can be undone. */
function run(dist, open, lim, log, pred) {
  while (hs > 0) {
    const d = HD[0], n = HN[0];
    hs--;
    if (hs > 0) {
      const ld = HD[hs], ln = HN[hs];
      let i = 0;
      for (;;) { let c = 2 * i + 1; if (c >= hs) break; if (c + 1 < hs && HD[c + 1] < HD[c]) c++; if (HD[c] >= ld) break; HD[i] = HD[c]; HN[i] = HN[c]; i = c; }
      HD[i] = ld; HN[i] = ln;
    }
    if (d > dist[n]) continue;
    for (let k = AP[n], q = AP[n + 1]; k < q; k++) {
      const e = AE[k];
      if (open !== null && open[e] === 0) continue;
      const v = AN[k], t = d + EL[e];
      if (t < dist[v] && t <= lim) {
        if (log) { LOGN[logN] = v; LOGV[logN++] = dist[v]; }
        if (pred) pred[v] = e;
        dist[v] = t; push(t, v);
      }
    }
  }
}
function seed(dist, st, log) {
  const a = EA[st.e], b = EB[st.e], da = st.off, db = EL[st.e] - st.off;
  if (da < dist[a]) { if (log) { LOGN[logN] = a; LOGV[logN++] = dist[a]; } dist[a] = da; push(da, a); }
  if (db < dist[b]) { if (log) { LOGN[logN] = b; LOGV[logN++] = dist[b]; } dist[b] = db; push(db, b); }
}

/** Nearest point on a calm street (within 300 m), else on any street. */
function snap(x, y) {
  const R = M.snap / M.unit;
  let best = null, any = null;
  const look = (rad) => {
    const c0 = Math.max(0, ((x - rad) / CELL) | 0), c1 = Math.min(GW - 1, ((x + rad) / CELL) | 0), r0 = Math.max(0, ((y - rad) / CELL) | 0), r1 = Math.min(GH - 1, ((y + rad) / CELL) | 0);
    for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) for (let k = CP[r * GW + c]; k < CP[r * GW + c + 1]; k++) {
      const e = CE[k], calm = EU[e] < 0 && !(EF[e] & 1);
      let px = NX[EA[e]], py = NY[EA[e]], along = 0, at = 0, bd = 1e18, bx = 0, by = 0;
      const n = GP[e + 1] - GP[e];
      for (let j = 0; j <= n; j++) {
        const qx = j < n ? GX[GP[e] + j] : NX[EB[e]], qy = j < n ? GY[GP[e] + j] : NY[EB[e]];
        const dx = qx - px, dy = qy - py, L2 = dx * dx + dy * dy, L = Math.sqrt(L2);
        const t = L2 > 0 ? Math.max(0, Math.min(1, ((x - px) * dx + (y - py) * dy) / L2)) : 0;
        const cx = px + t * dx, cy = py + t * dy, d = (x - cx) * (x - cx) + (y - cy) * (y - cy);
        if (d < bd) { bd = d; at = along + t * L; bx = cx; by = cy; }
        along += L; px = qx; py = qy;
      }
      const d = Math.sqrt(bd), s = { e, d, x: bx, y: by, off: Math.round(EL[e] * (along > 0 ? at / along : 0)), calm };
      if (calm && d <= R && (!best || d < best.d)) best = s;
      if (!any || d < any.d) any = s;
    }
  };
  look(R);
  if (!any) look(R * 4);
  return { start: best || any, any };
}

// ---------------------------------------------------------------- state for one home
const H = { on: false };                       // home: x, y, start, any, district
const dirD = new Int32Array(N), calmD = NETS.map(() => new Int32Array(N));
const okN = NETS.map(() => new Uint8Array(N)), okG = NETS.map(() => new Uint8Array(NG)), nearG = new Uint8Array(NG);
const totals = new Float64Array(NC), counts = NETS.map(() => new Float64Array(NC));
const S = { net: 0, want: -1, sel: null, why: null, range: 3 };
const isOk = (c, d) => d <= DMAX && c < INF && (c < M.detour * d || c === d);

function solveDirect() {
  dirD.fill(INF); hs = 0; seed(dirD, H.start, false); run(dirD, null, CMAX, false, null);
  totals.fill(0); nearG.fill(0);
  for (let i = 0; i < jobNodes.length; i++) if (dirD[jobNodes[i]] <= DMAX) totals[0] += NJ[jobNodes[i]];
  for (let g = 0; g < NG; g++) { const l = GN[g]; for (let j = 0; j < l.length; j++) if (dirD[l[j]] <= DMAX) { nearG[g] = 1; totals[GC[g]]++; break; } }
}
function solveCalm(s) {
  const d = calmD[s], ok = okN[s], og = okG[s], c = counts[s];
  d.fill(INF); hs = 0;
  if (OPEN[s][H.start.e]) { seed(d, H.start, false); run(d, OPEN[s], CMAX, false, null); }
  for (let i = 0; i < N; i++) ok[i] = isOk(d[i], dirD[i]) ? 1 : 0;
  c.fill(0); og.fill(0);
  for (let i = 0; i < jobNodes.length; i++) if (ok[jobNodes[i]]) c[0] += NJ[jobNodes[i]];
  for (let g = 0; g < NG; g++) { const l = GN[g]; for (let j = 0; j < l.length; j++) if (ok[l[j]]) { og[g] = 1; c[GC[g]]++; break; } }
}
/** Percent of what is nearby: one kind of place, or the plain average over the kinds that exist nearby. */
function pct(v, want) {
  if (want >= 0) return totals[want] ? 100 * v[want] / totals[want] : 0;
  let s = 0, k = 0;
  for (let c = 0; c < NC; c++) if (totals[c] > 0) { s += v[c] / totals[c]; k++; }
  return k ? 100 * s / k : 0;
}

// ---------------------------------------------------------------- test links, one and two at a time
const work = new Uint8Array(E), dT = new Int32Array(N), seen = new Int32Array(N), seenG = new Int32Array(NG), stampU = new Int32Array(NU);
let stamp = 0;
const absorbed = new Map();
/** Unnamed turn lanes and slip links (under 0.08 mi) that touch a link: any project there would include them. */
function slips(k) {
  let a = absorbed.get(k);
  if (a) return a;
  a = [];
  if (!U[k].tiny) for (let i = UP[k]; i < UP[k + 1]; i++) for (const n of [EA[UE[i]], EB[UE[i]]]) for (let q = AP[n]; q < AP[n + 1]; q++) {
    const j = EU[AE[q]];
    if (j >= 0 && j !== k && U[j].tiny && !a.includes(j)) a.push(j);
  }
  absorbed.set(k, a);
  return a;
}
const opened = [];
function build(units) {
  const from = opened.length;
  for (const k of units) for (let i = UP[k]; i < UP[k + 1]; i++) { const e = UE[i]; if (!work[e]) { work[e] = 1; opened.push(e); } }
  hs = 0;
  for (let i = from; i < opened.length; i++) {
    const e = opened[i], a = EA[e], b = EB[e], l = EL[e];
    if (e === H.start.e) seed(dT, H.start, true);
    if (dT[a] + l < dT[b] && dT[a] + l <= CMAX) { LOGN[logN] = b; LOGV[logN++] = dT[b]; dT[b] = dT[a] + l; push(dT[b], b); }
    if (dT[b] + l < dT[a] && dT[b] + l <= CMAX) { LOGN[logN] = a; LOGV[logN++] = dT[a]; dT[a] = dT[b] + l; push(dT[a], a); }
  }
  run(dT, work, CMAX, true, null);
}
function undo(log, op) { while (logN > log) { logN--; dT[LOGN[logN]] = LOGV[logN]; } while (opened.length > op) work[opened.pop()] = 0; }
/** What the changes logged so far add to each kind of place. */
function gains(s, keep) {
  const v = new Array(NC).fill(0), ok = okN[s], og = okG[s];
  stamp++;
  for (let i = 0; i < logN; i++) {
    const n = LOGN[i];
    if (seen[n] === stamp) continue;
    seen[n] = stamp;
    if (ok[n] || !isOk(dT[n], dirD[n])) continue;
    if (keep) keep.nodes.add(n);
    v[0] += NJ[n];
    if (HASG[n]) for (const g of nodeGroups.get(n)) if (!og[g] && seenG[g] !== stamp) { seenG[g] = stamp; v[GC[g]]++; if (keep) keep.groups.push(g); }
  }
  return v;
}
function begin(s) { work.set(OPEN[s]); dT.set(calmD[s]); logN = 0; opened.length = 0; }

/** Full detail for a set of links: places gained and the streets they open. */
function detail(s, units) {
  begin(s);
  const keep = { nodes: new Set(), groups: [] };
  build(units.flatMap(k => [k, ...slips(k)]));
  const v = gains(s, keep), edges = [];
  const oks = n => isOk(dT[n], dirD[n]);
  for (const n of keep.nodes) for (let q = AP[n]; q < AP[n + 1]; q++) { const e = AE[q]; if (work[e] && oks(EA[e]) && oks(EB[e])) edges.push(e); }
  const set = new Set(edges);
  for (const e of opened) set.add(e);
  undo(0, 0);
  return { units, v, groups: keep.groups, nodes: keep.nodes, edges: Int32Array.from(set) };
}

const SAVES = Math.round(50 / M.len);
let token = 0;
const cache = NETS.map(() => null);           // link tests per network, for the current home
const chan = new MessageChannel();
let resume = null;
chan.port1.onmessage = () => { const f = resume; resume = null; if (f) f(); };
const pause = () => new Promise(r => { resume = r; chan.port2.postMessage(0); });

async function testLinks(s) {
  const my = ++token, R = { singles: [], pairs: [], done: false, share: 0, ms: 0 };
  cache[s] = R;
  let t = performance.now(), busy = 0;
  const breathe = async () => { const n = performance.now(); if (n - t > 14) { busy += n - t; await pause(); t = performance.now(); } return my !== token; };
  const base = calmD[s], open = OPEN[s], cand = [];
  stamp++;
  const mark = stamp;
  for (let e = 0; e < E; e++) {
    if (open[e] || stampU[EU[e]] === mark) continue;
    const a = EA[e], b = EB[e];
    if ((base[a] < INF && dirD[a] <= DMAX) || (base[b] < INF && dirD[b] <= DMAX) || e === H.start.e) { stampU[EU[e]] = mark; cand.push(EU[e]); }
  }
  // a street that meets the calm area only through a turn lane it would include counts too
  for (let i = cand.length - 1; i >= 0; i--) if (U[cand[i]].tiny) for (let x = UP[cand[i]]; x < UP[cand[i] + 1]; x++) for (const n of [EA[UE[x]], EB[UE[x]]]) for (let q = AP[n]; q < AP[n + 1]; q++) {
    const e = AE[q], j = EU[e];
    if (!open[e] && j >= 0 && stampU[j] !== mark && !U[j].tiny) { stampU[j] = mark; cand.push(j); }
  }
  const byU = new Map();
  begin(s);
  for (let i = 0; i < cand.length; i++) {
    const k = cand[i];
    build([k, ...slips(k)]);
    const r = { u: k, v: gains(s, null) };
    undo(0, 0);
    byU.set(k, r); R.singles.push(r);
    R.share = 0.4 * (i + 1) / cand.length;
    if ((i & 3) === 3 && await breathe()) return;
  }
  if (my !== token) return;
  // A turn lane that does all the work by itself should get the credit, not every street it touches
  for (const r of R.singles) for (const j of slips(r.u)) { const q = byU.get(j); if (q && pct(r.v, -1) > 0 && pct(q.v, -1) >= 0.9 * pct(r.v, -1)) r.via = j; }
  R.singlesDone = true; R.n = cand.length;
  paintLinks();
  // pairs: the second link must touch the first one, or a street the first one reaches at least 50 m sooner
  // (directly, or through a turn lane that would be built with it)
  const tried = new Set(), next = [];
  begin(s);
  for (let i = 0; i < cand.length; i++) {
    const a = cand[i], sa = slips(a);
    build([a, ...sa]);
    const log = logN, op = opened.length;
    next.length = 0;
    stamp++;
    const m2 = stamp;
    stampU[a] = m2; for (const j of sa) stampU[j] = m2;
    const touch = (n, deep) => {
      for (let q = AP[n]; q < AP[n + 1]; q++) {
        const e = AE[q], j = EU[e];
        if (work[e] || j < 0) continue;
        if (stampU[j] !== m2) { stampU[j] = m2; next.push(j); }
        // through a turn lane to the street that would include it
        if (deep && U[j].tiny) { touch(EA[e], false); touch(EB[e], false); }
      }
    };
    for (let q = 0; q < op; q++) { touch(EA[opened[q]], true); touch(EB[opened[q]], true); }
    for (let q = 0; q < log; q++) { const n = LOGN[q]; if (base[n] - dT[n] >= SAVES && dirD[n] <= DMAX) touch(n, true); }
    for (let q = 0; q < next.length; q++) {
      const b = next[q], key = a < b ? a * NU + b : b * NU + a;
      if (tried.has(key)) continue;
      tried.add(key);
      build([b, ...slips(b)]);
      const v = gains(s, null);
      if (v.some(x => x > 0)) R.pairs.push({ a, b, v });
      undo(log, op);
      if ((q & 3) === 3 && await breathe()) return;
    }
    undo(0, 0);
    R.share = 0.4 + 0.6 * (i + 1) / cand.length;
    if (await breathe()) return;
  }
  R.singles.forEach(r => { r.one = 1; });
  R.byU = byU; R.done = true; R.tried = tried.size; R.ms = busy + performance.now() - t;
  paintLinks();
}

/** One reasonable way to make a trip calm: lean on calm streets as hard as possible while staying under 1.30x. */
const pD = new Int32Array(N), pE = new Int32Array(N);
function explain(g, s) {
  const open = OPEN[s], direct = Math.min(...GN[g].map(n => dirD[n]));
  let to = -1;
  if (okG[s][g]) for (const n of GN[g]) if (okN[s][n] && (to < 0 || calmD[s][n] < calmD[s][to])) to = n;
  for (const lam of okG[s][g] ? [1e4] : [60, 25, 12, 8, 5, 3, 2, 1.4, 1, .7, .5, .3, .15, 0]) {
    pD.fill(INF); pE.fill(-1); hs = 0;
    const real = EL.slice();
    for (let e = 0; e < E; e++) if (!open[e]) EL[e] = Math.min(4e6, Math.round(real[e] * (1 + lam)));
    const f = (open[H.start.e] ? 1 : 1 + lam), a = EA[H.start.e], b = EB[H.start.e];
    pD[a] = H.start.off * f | 0; push(pD[a], a);
    const db = (real[H.start.e] - H.start.off) * f | 0;
    if (db < pD[b]) { pD[b] = db; push(db, b); }
    run(pD, null, lam > 1000 ? CMAX : Math.min(INF - 1, Math.round((1 + lam) * M.detour * Math.max(direct, 50) * 1.2)), false, pE);
    EL.set(real);
    const ends = to >= 0 ? [to] : [...GN[g]].filter(n => dirD[n] <= DMAX).sort((p, q) => pD[p] - pD[q]);
    for (const end of ends) {
      const edges = [], units = [];
      let n = end, len = 0;
      while (pE[n] >= 0) { const e = pE[n]; edges.push(e); len += EL[e]; if (!open[e] && !units.includes(EU[e])) units.push(EU[e]); n = EA[e] === n ? EB[e] : EA[e]; }
      len += n === a && pD[a] <= (H.start.off * f | 0) ? H.start.off : EL[H.start.e] - H.start.off;
      if (!open[H.start.e]) units.push(EU[H.start.e]);
      if (len < M.detour * dirD[end] || lam === 0 || okG[s][g]) return { g, s, edges: Int32Array.from(edges), units: units.reverse(), len, direct: dirD[end], ok: !!okG[s][g] };
    }
  }
  return null;
}
// ---------------------------------------------------------------- map
const canvas = $("map"), ctx = canvas.getContext("2d");
const buf = document.createElement("canvas"), bx = buf.getContext("2d");
const V = { x: M.w * 0.5, y: M.h * 0.48, s: 0.02 };   // center in map units, scale in px per map unit
const B = { x: 0, y: 0, s: 1, ok: false };
let cw = 0, ch = 0, dpr = 1, PAD = 1.4;
const dark = () => document.documentElement.classList.contains("dark");
function pal() {
  return dark() ? {
    bg: "#0b0e13", city: "#12161e", park: "rgba(34,197,94,0.13)", lake: "rgba(56,189,248,0.26)", creek: "rgba(56,189,248,0.30)", dist: "rgba(148,163,184,0.42)", distT: "rgba(203,213,225,0.45)", rail: "rgba(148,163,184,0.30)",
    far: "rgba(148,163,184,0.10)", local: "rgba(148,163,184,0.30)", big: "rgba(160,174,194,0.55)", fast: "rgba(255,107,53,0.72)", fastFar: "rgba(255,107,53,0.26)", fw: "#3b4757", fwCore: "#1c2430",
    reach: "#56b4e9", long: "#56b4e9", gap: "#fde047", gapInk: "#0b0e13", opens: "#2dd4bf", route: "#ffffff", ink: "#eef2f6", halo: "rgba(11,14,19,0.92)", home: "#ffffff", homeInk: "#0b0e13", block: "#ff6b35",
  } : {
    bg: "#eef2f6", city: "#fafbfc", park: "rgba(34,160,84,0.15)", lake: "rgba(56,165,228,0.34)", creek: "rgba(14,145,213,0.36)", dist: "rgba(71,85,105,0.45)", distT: "rgba(51,65,85,0.50)", rail: "rgba(71,85,105,0.34)",
    far: "rgba(120,134,152,0.17)", local: "rgba(120,134,152,0.42)", big: "rgba(71,85,105,0.50)", fast: "rgba(194,65,12,0.72)", fastFar: "rgba(194,65,12,0.26)", fw: "#9aa7b6", fwCore: "#dfe5ec",
    reach: "#0072b2", long: "#0072b2", gap: "#e69f00", gapInk: "#11161b", opens: "#007a5a", route: "#11161b", ink: "#11161b", halo: "rgba(255,255,255,0.92)", home: "#11161b", homeInk: "#ffffff", block: "#c2410c",
  };
}
const FONT = '"IBM Plex Sans", system-ui, sans-serif';
const eStamp = new Int32Array(E); let eNo = 0;
const LISTS = Array.from({ length: 10 }, () => ({ a: new Int32Array(1 << 12), n: 0 }));
const addTo = (l, e) => { if (l.n === l.a.length) { const b = new Int32Array(l.n * 2); b.set(l.a); l.a = b; } l.a[l.n++] = e; };
/** Fallback look-up tables are not needed: every edge knows its street size, link, and today's state. */
function traceEdge(c, e, ox, oy, s, straight) {
  const a = EA[e], b = EB[e];
  c.moveTo(NX[a] * s + ox, oy - NY[a] * s);
  if (!straight) for (let j = GP[e], q = GP[e + 1]; j < q; j++) c.lineTo(GX[j] * s + ox, oy - GY[j] * s);
  c.lineTo(NX[b] * s + ox, oy - NY[b] * s);
}
function traceShape(c, a, ox, oy, s) { for (let i = 0; i < a.length; i += 2) { const x = a[i] * s + ox, y = oy - a[i + 1] * s; if (i) c.lineTo(x, y); else c.moveTo(x, y); } }
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

function renderBase() {
  const p = pal(), W = Math.round(cw * PAD), Hh = Math.round(ch * PAD), s = V.s, m = s / M.unit;   // m: px per meter
  const w = Math.round(W * dpr), h = Math.round(Hh * dpr);
  if (buf.width !== w || buf.height !== h) { buf.width = w; buf.height = h; }
  B.x = V.x; B.y = V.y; B.s = s; B.ok = true;
  const c = bx, ox = W / 2 - V.x * s, oy = Hh / 2 + V.y * s;
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.lineCap = "butt"; c.lineJoin = "bevel"; c.setLineDash([]);
  c.fillStyle = p.bg; c.fillRect(0, 0, W, Hh);
  c.beginPath(); for (const d of DIST) for (const r of d.rings) traceShape(c, r, ox, oy, s);
  c.fillStyle = p.city; c.fill("evenodd");
  c.beginPath(); for (const r of PARKS) traceShape(c, r, ox, oy, s); c.fillStyle = p.park; c.fill("evenodd");
  c.beginPath(); for (const r of LAKES) traceShape(c, r, ox, oy, s); c.fillStyle = p.lake; c.fill("evenodd");
  c.beginPath(); for (const r of CREEKS) traceShape(c, r, ox, oy, s); c.strokeStyle = p.creek; c.lineWidth = clamp(m * 14, 0.8, 3); c.stroke();
  // streets in view, sorted into a few pens
  for (const l of LISTS) l.n = 0;
  eNo++;
  const x0 = Math.max(0, ((-ox / s) / CELL) | 0), x1 = Math.min(GW - 1, ((W - ox) / s / CELL) | 0), y0 = Math.max(0, (((oy - Hh) / s) / CELL) | 0), y1 = Math.min(GH - 1, ((oy / s) / CELL) | 0);
  const on = H.on, op = OPEN[S.net], ok = okN[S.net], cd = calmD[S.net];
  const minRank = m > 0.022 ? 0 : m > 0.011 ? 3 : 4, showService = m > 0.16;
  for (let r = y0; r <= y1; r++) for (let q = x0; q <= x1; q++) for (let k = CP[r * GW + q], z = CP[r * GW + q + 1]; k < z; k++) {
    const e = CE[k];
    if (eStamp[e] === eNo) continue;
    eStamp[e] = eNo;
    const a = EA[e], b = EB[e], R = ER[e], o = op[e] === 1, near = !on || dirD[a] <= DMAX || dirD[b] <= DMAX;
    if (on && o && near) {
      if (ok[a] && ok[b]) { if (R !== 1 || m > 0.045) addTo(LISTS[7], e); continue; }
      if (cd[a] < INF && cd[b] < INF && dirD[a] <= DMAX && dirD[b] <= DMAX) { if (R !== 1 || m > 0.07) addTo(LISTS[8], e); continue; }
    }
    if (R < minRank && (o || R < 2 || m < 0.011)) continue;
    if (!o) { if (R >= 2 || m > 0.05) addTo(LISTS[near ? 5 : 4], e); }
    else if (R === 1) { if (showService) addTo(LISTS[0], e); }
    else if (R >= 3) addTo(LISTS[near ? 3 : 1], e);
    else addTo(LISTS[near ? 1 : 0], e);
  }
  const straight = m < 0.035;
  const pen = (i, col, wd, dash) => {
    const l = LISTS[i]; if (!l.n) return;
    c.beginPath(); for (let k = 0; k < l.n; k++) traceEdge(c, l.a[k], ox, oy, s, straight);
    c.strokeStyle = col; c.lineWidth = wd; c.setLineDash(dash || []); c.stroke(); c.setLineDash([]);
  };
  pen(0, p.far, clamp(m * 5, 0.5, 3)); pen(1, p.local, clamp(m * 7, 0.6, 5)); pen(3, p.big, clamp(m * 9, 0.9, 6));
  c.beginPath(); for (const r of RAILS) traceShape(c, r, ox, oy, s); c.strokeStyle = p.rail; c.lineWidth = 1; c.setLineDash([3, 4]); c.stroke(); c.setLineDash([]);
  c.beginPath(); for (const r of FREEWAYS) traceShape(c, r, ox, oy, s);
  const fw = clamp(m * 26, 1.6, 9); c.strokeStyle = p.fw; c.lineWidth = fw; c.stroke(); if (fw > 2.6) { c.strokeStyle = p.fwCore; c.lineWidth = fw - 1.8; c.stroke(); }
  pen(4, p.fastFar, clamp(m * 9, 0.7, 6)); pen(5, p.fast, clamp(m * 13, 1.0, 8));
  c.beginPath(); for (const d of DIST) for (const r of d.rings) traceShape(c, r, ox, oy, s); c.strokeStyle = p.dist; c.lineWidth = 1; c.setLineDash([8, 3, 2, 3]); c.stroke(); c.setLineDash([]);
  const rw = clamp(m * 16, 1.5, 9);
  pen(8, p.long, Math.max(1, rw * 0.5), [2.2, 2.6]);
  if (rw > 3) { c.lineCap = "round"; c.lineJoin = "round"; } else c.lineCap = "square";
  pen(7, p.reach, rw);
  c.lineCap = "round"; c.lineJoin = "round";
  // what a chosen link opens, the links themselves, or the route to a chosen place
  const D = S.sel;
  if (D) {
    c.beginPath(); for (const e of D.edges) traceEdge(c, e, ox, oy, s, false);
    c.strokeStyle = p.halo; c.lineWidth = rw * 1.5 + 2.4; c.stroke(); c.strokeStyle = p.opens; c.lineWidth = rw * 1.5; c.stroke();
    if (rw >= 2) { c.strokeStyle = p.halo; c.lineWidth = Math.max(0.9, rw * 0.45); c.setLineDash([0.1, rw * 2.4]); c.stroke(); c.setLineDash([]); }
  }
  const Y = S.why;
  if (Y) { c.beginPath(); for (const e of Y.edges) traceEdge(c, e, ox, oy, s, false); c.strokeStyle = p.halo; c.lineWidth = rw + 5; c.stroke(); c.strokeStyle = p.route; c.lineWidth = rw + 1.2; c.stroke(); }
  const gapw = clamp(m * 24, 4, 11);
  const show = Y ? Y.units.map(k => [k]) : tops().map(t => t.units);
  if (show.length) {
    c.beginPath(); for (const l of show) for (const k of l) for (let i = UP[k]; i < UP[k + 1]; i++) traceEdge(c, UE[i], ox, oy, s, false);
    c.strokeStyle = p.gapInk; c.lineWidth = gapw + 3; c.stroke(); c.strokeStyle = p.gap; c.lineWidth = gapw; c.stroke();
  }
  labels(c, p, ox, oy, s, m, W, Hh);
}

function labels(c, p, ox, oy, s, m, W, Hh) {
  const boxes = [];
  const place = (x, y, w, h) => {
    const b = [x - w / 2 - 3, y - h / 2 - 2, x + w / 2 + 3, y + h / 2 + 2];
    for (const o of boxes) if (b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]) return false;
    boxes.push(b); return true;
  };
  const off = (x, y) => x < -20 || y < -10 || x > W + 20 || y > Hh + 10;
  if (H.on) {   // leave room for what is drawn on top: the pin, the badges, the names of places
    const fx = x => x * s + ox, fy = y => oy - y * s;
    boxes.push([fx(H.x) - 15, fy(H.y) - 37, fx(H.x) + 15, fy(H.y) + 2]);
    if (!S.why) for (const q of badgeSpots(fx, fy)) boxes.push([q.x - 15, q.y - 15, q.x + 15, q.y + 15]);
    for (const q of nameSpots(c, fx, fy, (W - cw) / 2, (Hh - ch) / 2)) boxes.push([q.x - 8, q.y - 8, q.x + 8, q.y + 8], q.b);
  }
  c.textAlign = "center"; c.textBaseline = "middle"; c.lineJoin = "round";
  const text = (t, x, y, col) => { c.lineWidth = 3; c.strokeStyle = p.halo; c.strokeText(t, x, y); c.fillStyle = col; c.fillText(t, x, y); };
  for (const [name, gx, gy, kind, min] of M.labels) {
    if (kind !== 2) continue;
    const x = gx * s + ox, y = oy - gy * s;
    if (off(x, y) || m < min) continue;
    c.font = "600 10.5px " + FONT;
    const w = c.measureText(name).width + 10;
    if (!place(x, y, w, 16)) continue;
    c.fillStyle = p.halo; c.strokeStyle = p.dist; c.lineWidth = 1; c.beginPath(); if (c.roundRect) c.roundRect(x - w / 2, y - 8, w, 16, 4); else c.rect(x - w / 2, y - 8, w, 16); c.fill(); c.stroke();
    c.fillStyle = p.ink; c.fillText(name, x, y + 0.5);
  }
  for (const [name, gx, gy, kind, min] of M.labels) {
    if (kind === 2 || m < min * 0.8 || (kind === 1 && m > 0.3)) continue;
    const x = gx * s + ox, y = oy - gy * s;
    if (off(x, y)) continue;
    c.font = (kind === 3 ? "italic 500 11.5px " : "600 12px ") + FONT;
    if (place(x, y, c.measureText(name).width, 14)) text(name, x, y, p.ink);
  }
  const turned = (t, x, y, ang, px, col) => {
    c.font = "500 " + px + "px " + FONT;
    const w = c.measureText(t).width, r = -ang * Math.PI / 180, cs = Math.abs(Math.cos(r)), sn = Math.abs(Math.sin(r));
    if (!place(x, y, w * cs + px * sn, w * sn + px * cs)) return;
    c.save(); c.translate(x, y); c.rotate(r); text(t, 0, 0, col); c.restore();
  };
  for (const [nm, gx, gy, ang, rank, km] of M.streets) {
    if (m < (rank === 5 ? (km > 12 ? 0.016 : 0.03) : rank === 4 ? (km > 9 ? 0.026 : 0.045) : 0.07)) continue;
    const x = gx * s + ox, y = oy - gy * s;
    if (!off(x, y)) turned(M.names[nm], x, y, ang, m > 0.12 ? 12 : 11, p.ink);
  }
  if (m > 0.30) {   // every named street in view, once
    const got = new Set();
    for (const i of [7, 8, 1, 5]) { const l = LISTS[i]; for (let k = 0; k < l.n; k++) {
      const e = l.a[k], n = EN[e];
      if (!n || ER[e] < 2 || got.has(n)) continue;
      const x1 = NX[EA[e]] * s + ox, y1 = oy - NY[EA[e]] * s, x2 = NX[EB[e]] * s + ox, y2 = oy - NY[EB[e]] * s, len = Math.hypot(x2 - x1, y2 - y1), x = (x1 + x2) / 2, y = (y1 + y2) / 2;
      if (len < M.names[n].length * 6 || off(x, y) || GP[e + 1] - GP[e] > 3) continue;
      got.add(n);
      let a = -Math.atan2(y2 - y1, x2 - x1) * 180 / Math.PI; if (a > 90) a -= 180; if (a < -90) a += 180;
      turned(M.names[n], x, y, a, 11, p.ink);
    } }
  }
  if (m < 0.03) { c.font = "600 13px " + FONT; for (const [d, gx, gy] of M.districts) { const x = gx * s + ox, y = oy - gy * s; if (!off(x, y) && place(x, y, 24, 14)) { c.fillStyle = p.distT; c.fillText("D" + d, x, y); } } }
}

/** Where the numbered badges go: they step aside from the pin and from each other, with a short leader back to the link. */
function badgeSpots(sx, sy) {
  const put = [[sx(H.x), sy(H.y) - 19, 17]], out = [];
  for (const t of tops()) for (const q of t.at) {
    const x0 = sx(q[0]), y0 = sy(q[1]); let x = x0, y = y0;
    for (let k = 0; k < 12; k++) { let hit = false; for (const [px, py, r] of put) { const dx = x - px, dy = y - py, d = Math.hypot(dx, dy) || 0.01, need = r + 14; if (d < need - 0.5) { hit = true; const a = d < 1 ? 2.4 : Math.atan2(dy, dx); x = px + Math.cos(a + 0.05) * need; y = py + Math.sin(a + 0.05) * need; } } if (!hit) break; }
    put.push([x, y, 13]); out.push({ x0, y0, x, y, t });
  }
  return out;
}
/** Copy the drawn map to the screen, then the pin, badges and place markers on top, sharp at any moment. */
function blit() {
  if (!B.ok) return;
  const p = pal(), k = V.s / B.s, c = ctx;
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.fillStyle = p.bg; c.fillRect(0, 0, cw, ch);
  const w = buf.width / dpr * k, h = buf.height / dpr * k;
  c.drawImage(buf, cw / 2 + (B.x - V.x) * V.s - w / 2, ch / 2 - (B.y - V.y) * V.s - h / 2, w, h);
  const sx = x => (x - V.x) * V.s + cw / 2, sy = y => (V.y - y) * V.s + ch / 2, m = V.s / M.unit;
  spots.length = 0;
  if (!H.on) { if (document.activeElement === canvas && canvas.matches(":focus-visible")) cross(c, p); return; }
  if (S.want >= 0) markers(c, p, sx, sy, m);
  const tag = (x, y, t) => { c.beginPath(); c.arc(x, y, 12.5, 0, 7); c.fillStyle = p.gap; c.fill(); c.lineWidth = 2.5; c.strokeStyle = p.gapInk; c.stroke(); c.fillStyle = p.gapInk; c.font = "600 14px " + FONT; c.textAlign = "center"; c.textBaseline = "middle"; c.fillText(t, x, y + 0.5); };
  if (S.sel || S.why) names(c, p, sx, sy);
  const put = S.why ? [] : badgeSpots(sx, sy);
  for (const { x0, y0, x, y } of put) if (Math.hypot(x - x0, y - y0) > 12) { c.beginPath(); c.moveTo(x0, y0); c.lineTo(x, y); c.lineWidth = 3; c.strokeStyle = p.gapInk; c.stroke(); c.beginPath(); c.arc(x0, y0, 3.5, 0, 7); c.fillStyle = p.gapInk; c.fill(); }
  for (const { x, y, t } of put) { tag(x, y, t.tag); spots.push({ x, y, r: 22, kind: "link", t }); }
  const x = sx(H.dx === undefined ? H.x : H.dx), y = sy(H.dy === undefined ? H.y : H.dy);
  c.beginPath(); c.moveTo(x, y); c.bezierCurveTo(x - 5, y - 10, x - 12, y - 15, x - 12, y - 23); c.arc(x, y - 23, 12, Math.PI, 0); c.bezierCurveTo(x + 12, y - 15, x + 5, y - 10, x, y); c.closePath();
  c.fillStyle = p.home; c.fill(); c.lineWidth = 2; c.strokeStyle = p.homeInk; c.stroke();
  c.beginPath(); c.moveTo(x - 6.5, y - 22); c.lineTo(x, y - 28.5); c.lineTo(x + 6.5, y - 22); c.moveTo(x - 4.5, y - 23); c.lineTo(x - 4.5, y - 17.5); c.lineTo(x + 4.5, y - 17.5); c.lineTo(x + 4.5, y - 23); c.lineWidth = 1.8; c.lineJoin = "round"; c.strokeStyle = p.homeInk; c.stroke();
  if (document.activeElement === canvas && canvas.matches(":focus-visible")) cross(c, p);
}
function cross(c, p) { const x = cw / 2, y = ch / 2; c.beginPath(); c.moveTo(x - 9, y); c.lineTo(x + 9, y); c.moveTo(x, y - 9); c.lineTo(x, y + 9); c.lineWidth = 4; c.strokeStyle = p.halo; c.stroke(); c.lineWidth = 1.6; c.strokeStyle = p.ink; c.stroke(); }
const spots = [];
function dot(c, p, x, y, good, r) {
  c.beginPath();
  if (good) { c.arc(x, y, r, 0, 7); c.fillStyle = p.reach; c.fill(); c.lineWidth = 1.6; c.strokeStyle = p.halo; c.stroke(); }
  else { c.rect(x - r * 0.85, y - r * 0.85, r * 1.7, r * 1.7); c.fillStyle = p.halo; c.fill(); c.lineWidth = 2; c.strokeStyle = p.block; c.stroke(); }
}
function markers(c, p, sx, sy, m) {
  const w = S.want, vis = (x, y) => x > -10 && y > -10 && x < cw + 10 && y < ch + 10;
  if (w === 0) {
    for (const good of [0, 1]) for (let i = 0; i < jobNodes.length; i++) {
      const n = jobNodes[i], j = NJ[n];
      if (dirD[n] > DMAX || j < 60 || okN[S.net][n] !== good) continue;
      const x = sx(NX[n]), y = sy(NY[n]); if (vis(x, y)) dot(c, p, x, y, !!good, clamp(Math.sqrt(j) * 0.16, 2, 13));
    }
    return;
  }
  for (const good of [1, 0]) for (let g = 0; g < NG; g++) {
    if (GC[g] !== w || !nearG[g] || okG[S.net][g] !== good) continue;
    const x = sx(GXY[2 * g]), y = sy(GXY[2 * g + 1]);
    if (!vis(x, y)) continue;
    dot(c, p, x, y, !!good, 5.5); spots.push({ x, y, r: 18, kind: "place", g });
  }
}
/** Names for up to six places a link opens (or the one place asked about), clear of the pin, the badges and each other. */
function nameSpots(c, sx, sy, X, Y) {   // X, Y: the screen's top left corner
  const gs = [], out = [];
  if (S.why) gs.push(S.why.g);
  else if (S.sel) for (const lap of [0, 1, 2]) for (const k of ORDER) { const l = S.sel.groups.filter(g => GC[g] === k && k !== 6 && M.places[g]).sort((a, b) => away(a) - away(b)); if (l[lap] !== undefined && gs.length < 6 && (k !== 3 || lap === 0)) gs.push(l[lap]); }
  if (!gs.length) return out;
  const taken = [[sx(H.x) - 15, sy(H.y) - 37, sx(H.x) + 15, sy(H.y) + 2], [X + cw - 60, Y, X + cw, Y + 136]];
  if (!S.why) for (const q of badgeSpots(sx, sy)) taken.push([q.x - 15, q.y - 15, q.x + 15, q.y + 15]);
  c.font = "600 12px " + FONT;
  for (const g of gs) {
    const x = sx(GXY[2 * g]), y = sy(GXY[2 * g + 1]), full = placeName(g).replace(/ at Town Lake Metro Park$/, "");
    if (x < X || y < Y || x > X + cw || y > Y + ch) continue;
    let b = null, t = "";
    for (const max of full.length > 20 ? [30, 18] : [30]) {
      if (b) break;
      t = full.length > max ? full.slice(0, max - 2).trim() + "\u2026" : full;
      const w = c.measureText(t).width;
      for (const x0 of [x + 10, x - 10 - w]) { const q = [x0, y - 8, x0 + w, y + 8]; if (x0 > X + 2 && x0 + w < X + cw - 2 && !taken.some(o => q[0] < o[2] && q[2] > o[0] && q[1] < o[3] && q[3] > o[1])) { b = q; break; } }
    }
    if (b) taken.push(b);
    out.push({ x, y, t: b ? t : "", b: b || [x, y, x, y] });
  }
  return out;
}
function names(c, p, sx, sy) {
  c.textBaseline = "middle"; c.textAlign = "left"; c.lineJoin = "round";
  for (const { x, y, t, b } of nameSpots(c, sx, sy, 0, 0)) {
    c.beginPath(); c.moveTo(x, y - 6.5); c.lineTo(x + 6.5, y); c.lineTo(x, y + 6.5); c.lineTo(x - 6.5, y); c.closePath(); c.fillStyle = S.why && !S.why.ok ? p.block : p.opens; c.fill(); c.lineWidth = 2; c.strokeStyle = p.halo; c.stroke();
    if (t) { c.lineWidth = 3.5; c.strokeStyle = p.halo; c.strokeText(t, b[0], y); c.fillStyle = p.ink; c.fillText(t, b[0], y); }
  }
}
let idle = 0, frame = 0, later = 0;
/** Let the text show first; draw the map right after it. */
function drawSoon() { cancelAnimationFrame(later); later = requestAnimationFrame(() => { later = setTimeout(() => redraw(true), 0); }); }
function redraw(now) {
  if (now) { clearTimeout(idle); renderBase(); blit(); }
  else { if (!frame) frame = requestAnimationFrame(() => { frame = 0; blit(); }); clearTimeout(idle); idle = setTimeout(() => { renderBase(); blit(); }, 140); }
  scaleBar();
}
function scaleBar() {
  const per = V.s / M.unit * 1609.344, el = $("scale");
  let best = 0.05; for (const q of [0.1, 0.25, 0.5, 1, 2, 5]) if (q * per <= 84) best = q;
  el.hidden = false; el.firstChild.style.width = Math.round(best * per) + "px"; el.lastChild.textContent = best + " mi";
}
function resize() {
  const r = $("mapWrap").getBoundingClientRect();
  const first = cw === 0;
  cw = Math.round(r.width); ch = Math.round(r.height);
  dpr = Math.min(2, window.devicePixelRatio || 1);
  PAD = cw > 700 ? 1.15 : 1.3;
  const pw = Math.round(cw * dpr), ph = Math.round(ch * dpr);
  if (canvas.width !== pw || canvas.height !== ph) { canvas.width = pw; canvas.height = ph; }
  if (first) fitCity();
}
function fitCity() { V.x = M.w * 0.5; V.y = M.h * 0.485; V.s = Math.min(cw / M.w, ch / M.h) * 1.12; }
function fitHome() {
  let x0 = H.x, x1 = H.x, y0 = H.y, y1 = H.y;
  for (let i = 0; i < N; i += 3) if (dirD[i] <= DMAX) { if (NX[i] < x0) x0 = NX[i]; if (NX[i] > x1) x1 = NX[i]; if (NY[i] < y0) y0 = NY[i]; if (NY[i] > y1) y1 = NY[i]; }
  V.x = (x0 + x1) / 2; V.y = (y0 + y1) / 2; V.s = clamp(Math.min((cw - 24) / Math.max(400, x1 - x0), (ch - 30) / Math.max(400, y1 - y0)), 0.03, 1.2);
}
function fitTo(pts) {
  let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
  for (const [x, y] of pts) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  // keep clear of the buttons on the right, the pin above, and the legend below
  const L = 24, R = 66, T = 52, D = 34;
  V.s = clamp(Math.min((cw - L - R) / Math.max(150, x1 - x0), (ch - T - D) / Math.max(150, y1 - y0)), 0.03, 0.9);
  V.x = (x0 + x1) / 2 + (R - L) / 2 / V.s; V.y = (y0 + y1) / 2 + (T - D) / 2 / V.s;
}

// ---------------------------------------------------------------- pointer, wheel, keys
const ptr = new Map(); let gesture = null, moved = false, dragPin = false;
const at = ev => { const r = canvas.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };
const world = (x, y) => [(x - cw / 2) / V.s + V.x, V.y - (y - ch / 2) / V.s];
const zoomAt = (x, y, k) => { const [wx, wy] = world(x, y); V.s = clamp(V.s * k, 0.012, 3); V.x = wx - (x - cw / 2) / V.s; V.y = wy + (y - ch / 2) / V.s; keepIn(); };
function keepIn() { V.x = clamp(V.x, 0, M.w); V.y = clamp(V.y, 0, M.h); }
canvas.addEventListener("pointerdown", ev => {
  canvas.setPointerCapture(ev.pointerId);
  const q = at(ev); ptr.set(ev.pointerId, q);
  if (ptr.size === 1) {
    moved = false; gesture = { x: q[0], y: q[1] };
    if (H.on) { const hx = (H.x - V.x) * V.s + cw / 2, hy = (V.y - H.y) * V.s + ch / 2; dragPin = Math.hypot(q[0] - hx, q[1] - (hy - 18)) < 24; }
  } else { moved = true; if (dragPin) { dragPin = false; H.dx = H.dy = undefined; } }
});
canvas.addEventListener("pointermove", ev => {
  if (!ptr.has(ev.pointerId)) { hover(ev); return; }
  const was = ptr.get(ev.pointerId), q = at(ev);
  if (ptr.size === 1) {
    if (!moved && Math.hypot(q[0] - gesture.x, q[1] - gesture.y) < 8) return;
    moved = true;
    if (dragPin) { const w = world(q[0], q[1] + 18); H.dx = w[0]; H.dy = w[1]; }
    else { V.x -= (q[0] - was[0]) / V.s; V.y += (q[1] - was[1]) / V.s; keepIn(); }
  } else {
    const o = [...ptr.entries()].find(z => z[0] !== ev.pointerId)[1];
    const d0 = Math.hypot(was[0] - o[0], was[1] - o[1]), d1 = Math.hypot(q[0] - o[0], q[1] - o[1]);
    V.x -= (q[0] - was[0]) / 2 / V.s; V.y += (q[1] - was[1]) / 2 / V.s;
    if (d0 > 8) zoomAt((q[0] + o[0]) / 2, (q[1] + o[1]) / 2, d1 / d0);
  }
  ptr.set(ev.pointerId, q);
  if (dragPin) { if (!frame) frame = requestAnimationFrame(() => { frame = 0; blit(); }); } else redraw();
});
function up(ev) {
  if (!ptr.has(ev.pointerId)) return;
  const q = at(ev); ptr.delete(ev.pointerId);
  if (dragPin && moved && H.dx !== undefined) { const x = H.dx, y = H.dy; dragPin = false; H.dx = H.dy = undefined; setHome(x, y, { keepView: true }); return; }
  dragPin = false;
  if (!moved && ptr.size === 0 && ev.type === "pointerup") tap(q[0], q[1]);
}
canvas.addEventListener("pointerup", up);
canvas.addEventListener("pointercancel", up);
canvas.addEventListener("wheel", ev => { ev.preventDefault(); const q = at(ev); zoomAt(q[0], q[1], Math.exp(-clamp(ev.deltaY, -120, 120) * 0.0028)); redraw(); }, { passive: false });
function hover(ev) { const q = at(ev); canvas.style.cursor = spots.some(z => Math.hypot(z.x - q[0], z.y - q[1]) < z.r) ? "pointer" : "crosshair"; }
canvas.addEventListener("keydown", ev => {
  const step = 60 / V.s, k = ev.key;
  if (k === "ArrowLeft") V.x -= step; else if (k === "ArrowRight") V.x += step; else if (k === "ArrowUp") V.y += step; else if (k === "ArrowDown") V.y -= step;
  else if (k === "+" || k === "=") zoomAt(cw / 2, ch / 2, 1.4); else if (k === "-") zoomAt(cw / 2, ch / 2, 1 / 1.4);
  else if (k === "Enter" || k === " ") { ev.preventDefault(); setHome(V.x, V.y, { keepView: true }); return; } else return;
  ev.preventDefault(); keepIn(); redraw();
});
canvas.addEventListener("focus", () => blit()); canvas.addEventListener("blur", () => blit());
function tap(x, y) {
  const z = spots.filter(q => Math.hypot(q.x - x, q.y - y) < q.r).sort((a, b) => Math.hypot(a.x - x, a.y - y) - Math.hypot(b.x - x, b.y - y))[0];
  if (z && z.kind === "link") { choose(z.t); return; }
  if (z && z.kind === "place") { ask(z.g); return; }
  const w = world(x, y), old = H.on ? [H.x, H.y] : null;
  if (setHome(w[0], w[1], { keepView: H.on }) && old) toast("Moved your start.", "Undo", () => setHome(old[0], old[1], { keepView: true }));
}
let toastT = 0;
function toast(msg, act, fn) {
  const t = $("toast"); t.textContent = msg; t.hidden = false;
  if (act) { const b = document.createElement("button"); b.type = "button"; b.textContent = act; b.onclick = () => { t.hidden = true; fn(); }; t.append(b); }
  clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, act ? 5000 : 4200);
}

// ---------------------------------------------------------------- words
const CAT = {   // row name, one, many
  jobs: ["Jobs", "job", "jobs"], grocery: ["Groceries", "grocery store", "grocery stores"], school: ["Schools", "school", "schools"], park: ["Parks", "park", "parks"],
  library: ["Libraries", "library", "libraries"], clinic: ["Clinics", "clinic or hospital", "clinics or hospitals"], bus: ["Frequent buses", "frequent bus stop", "frequent bus stops"],
};
const ORDER = [2, 1, 4, 3, 5, 6, 0].map(i => i);   // schools first, jobs last, in sentences
const esc = s => String(s).replace(/[&<>"]/g, q => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[q]));
const fmt = n => n >= 10000 ? (Math.round(n / 1000) * 1000).toLocaleString("en-US") : n >= 1000 ? (Math.round(n / 100) * 100).toLocaleString("en-US") : String(Math.round(n));
const short = n => n >= 1000 ? (n >= 9950 ? Math.round(n / 1000) : Math.round(n / 100) / 10) + "k" : fmt(n);
const P0 = v => v > 0 && v < 1 ? "<1" : v > 99 && v < 100 ? "99" : String(Math.round(v));
const miles = m => m < 0.095 ? Math.max(20, Math.round(m * 5280 / 10) * 10) + " ft" : (m < 1 ? m.toFixed(1) : m.toFixed(1)) + " mi";
const placeName = g => M.places[g] || ({ grocery: "a grocery store", school: "a school", park: "a park", library: "a library", clinic: "a clinic", bus: "a bus stop" })[M.cats[GC[g]]];
const STAT = ["In the City's priority bike network", "In the Bike Plan", "Not in the Bike Plan", "The City lists a project here, but construction has not started", "Under construction now", "Part of a construction project, but this piece still counts as fast in our data"];
const linkName = k => U[k].street + (U[k].span ? (/^at |^near /.test(U[k].span) ? " " : ", ") + U[k].span : "");
const said = t => esc(t).replace(/H-E-B/g, '<span class="nb">H-E-B</span>'), stop = t => /[!?]$/.test(t) ? t : t + ".";
const list = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a[a.length - 1];
function adds(v) { return ORDER.filter(c => v[c] > 0).map(c => `${fmt(v[c])} ${CAT[M.cats[c]][v[c] === 1 ? 1 : 2]}`); }
const NETWORDS = ["today", "once work under construction is done", "with the first $40M of our list built", "with the full plan built"];

// ---------------------------------------------------------------- results
let TOP = { key: "", list: [], pair: null };
const tops = () => H.on && cache[S.net] && cache[S.net].singlesDone && !S.why ? TOP.list.concat(TOP.pair && TOP.pair.show ? [TOP.pair] : []) : [];
function middle(k) { // a point on the link itself, near its middle
  let x = 0, y = 0, w = 0; for (let i = UP[k]; i < UP[k + 1]; i++) { const e = UE[i], l = EL[e]; x += (NX[EA[e]] + NX[EB[e]]) / 2 * l; y += (NY[EA[e]] + NY[EB[e]]) / 2 * l; w += l; }
  x /= w; y /= w; let b = [x, y], bd = 1e18;
  for (let i = UP[k]; i < UP[k + 1]; i++) { const e = UE[i], q = GP[e + 1] - GP[e]; for (const p of q ? [[GX[GP[e] + (q >> 1)], GY[GP[e] + (q >> 1)]]] : [[(NX[EA[e]] + NX[EB[e]]) / 2, (NY[EA[e]] + NY[EB[e]]) / 2]]) { const d = (p[0] - x) ** 2 + (p[1] - y) ** 2; if (d < bd) { bd = d; b = p; } } }
  return b;
}
function pickTop() {
  const s = S.net, R = cache[s], w = S.want, key = [H.id, s, w, R.done].join();
  if (TOP.key === key) return;
  const good = R.singles.filter(r => r.via === undefined).map(r => ({ r, val: pct(r.v, w), all: pct(r.v, -1) })).filter(q => q.val > 0).sort((a, b) => b.val - a.val || b.all - a.all || U[a.r.u].mi - U[b.r.u].mi);
  const L = good.slice(0, 3).map((q, i) => { const d = detail(s, [q.r.u]); return Object.assign(d, { tag: String(i + 1), val: q.val, at: [middle(q.r.u)] }); });
  for (let i = 1; i < L.length; i++) for (let j = 0; j < i && !L[i].like; j++) {   // do two links open the same places?
    const both = new Array(NC).fill(0);
    for (const n of L[i].nodes) if (L[j].nodes.has(n)) both[0] += NJ[n];
    for (const g of L[i].groups) if (L[j].groups.includes(g)) both[GC[g]]++;
    if (pct(both, w) >= 0.7 * L[i].val) L[i].like = L[j].tag;
  }
  let pair = null;
  if (R.done) {
    const solo = k => R.byU.has(k) ? pct(R.byU.get(k).v, w) : 0;
    let best = null, syn = null;
    for (const p of R.pairs) {
      const val = pct(p.v, w), extra = val - solo(p.a) - solo(p.b);
      if (!best || val > best.val) best = { p, val, extra };
      if (extra > 0.35 * val && (!syn || val > syn.val)) syn = { p, val, extra };
    }
    const one = L.length ? L[0].val : 0, c = syn && syn.val >= 1.25 * one && syn.val >= one + 0.3 ? syn : null;
    if (c) pair = Object.assign(detail(s, [c.p.a, c.p.b]), { tag: "A", show: true, val: c.val, solo: [solo(c.p.a), solo(c.p.b)], at: [middle(c.p.a), middle(c.p.b)] });
    TOP.bestPair = best;
  }
  TOP = { key, list: L, pair, bestPair: TOP.bestPair, found: good.length };
  if (S.sel && !L.includes(S.sel) && S.sel !== pair) { const same = L.concat(pair ? [pair] : []).find(t => t.units.join() === S.sel.units.join()); S.sel = same || null; }
}
const pts = v => v >= 9.95 ? String(Math.round(v)) : v >= 0.95 ? (Math.round(v * 10) / 10).toString() : v.toFixed(1);
const away = g => { let d = INF; for (const n of GN[g]) if (dirD[n] < d) d = dirD[n]; return d; };
function card(t) {
  const w = S.want, now = pct(counts[S.net], w), u = t.units.map(k => U[k]);
  const nm = t.groups.filter(g => GC[g] !== 6 && M.places[g] && (w < 1 || GC[g] === w)).sort((a, b) => ORDER.indexOf(GC[a]) - ORDER.indexOf(GC[b]) || away(a) - away(b));
  const pick = []; for (const lap of [0, 1, 2]) for (const c of ORDER) { const l = nm.filter(g => GC[g] === c); if (l[lap] !== undefined && pick.length < 3) pick.push(l[lap]); }
  const what = w < 0 ? "nearby places" : w === 0 ? "nearby jobs" : "nearby " + CAT[M.cats[w]][2];
  const st = x => `${STAT[x.st]}${x.weak ? ". The bikeway planned here would not make it calm in our model" : ""}${x.tx ? " · state road (TxDOT)" : ""}${x.d ? " · Council District " + x.d : " · outside Austin city limits"}`;
  const title = t.units.map(k => `${esc(linkName(k))} (${miles(U[k].mi)})`).join(" <span class=\"muted\">plus</span><br>");
  const same = u.length === 2 && st(u[0]) === st(u[1]);
  return `<button type="button" class="card" data-tag="${t.tag}" aria-pressed="${S.sel === t}"><span class="badge" aria-hidden="true">${t.tag}</span><span><span class="t">${title}</span>
    <span class="g"><strong>${P0(now)}% to ${P0(now + t.val)}%</strong> of ${what} <span class="muted num">(+${pts(t.val)} points)</span></span>
    <span class="g">${stop(`Adds ${list(adds(t.v))}${pick.length ? `, including ${list(pick.map(g => said(M.places[g])))}` : ""}`)}</span>
    <span class="m">${same || u.length === 1 ? st(u[0]) : u.map((x, i) => `${esc(x.street)}: ${st(x)}`).join("<br>")}</span>${t.like ? `<span class="m">Opens mostly the same places as link ${t.like}, so you would want one or the other.</span>` : ""}</span></button>`;
}
function paintLinks() {
  const s = S.net, R = cache[s], box = $("links"), w = S.want;
  $("linkSub").textContent = `We test every piece of fast street next to your calm area, one at a time${s ? ", " + NETWORDS[s] : ""}. What if only this one were made calm?` + (w >= 0 ? ` Ranked by ${CAT[M.cats[w]][2]}.` : "");
  const pr = $("prog"); pr.hidden = !R || R.done; pr.firstChild.style.width = R ? Math.round(R.share * 100) + "%" : "0";
  if (!R || !R.singlesDone) { box.innerHTML = `<p class="small muted">Testing links near you&hellip;</p>`; return; }
  pickTop();
  const L = TOP.list, best = L.length ? L[0].val : 0, full = pct(counts[3], w), now = pct(counts[s], w), pair = TOP.pair, name = w < 0 ? "nearby places" : w === 0 ? "nearby jobs" : "nearby " + CAT[M.cats[w]][2];
  let h = "";
  const say = () => {
    const t = L[0], near = t.groups.filter(q => M.places[q] && GC[q] !== 6).sort((a, b) => away(a) - away(b));
    const g = []; for (const k of w > 0 ? [w] : [2, 4, 1, 3, 5]) { const q = near.find(z => GC[z] === k); if (q !== undefined && g.length < 2 && (g.length === 0 || k === 4 || k === 1)) g.push(q); }
    return `<p class="say"><strong>${esc(U[t.units[0]].tiny ? "A " + linkName(t.units[0]).toLowerCase().slice(0, 9) + linkName(t.units[0]).slice(9) : U[t.units[0]].street)}</strong> ${stop(`would open up the most for you${g.length ? `. It is what stands between you and a calm ride to ${list(g.map(q => said(M.places[q])))}` : ""}`)}</p>`;
  };
  if (!L.length) h += `<p class="note">${now > 97 ? "Almost everything nearby is already a calm ride away from here." : "No single link adds anything from here."}</p>`;
  else if (best < 1) h += `<p class="note">No single link does much from here. The best one alone adds less than 1 point${pair ? ", because at least two are needed together. See the pair below" : ""}.</p>`;
  else h += say();
  h += L.map(card).join("");
  if (!R.done) h += `<p class="small muted">Now checking whether two links together do more&hellip;</p>`;
  else if (pair) {
    h += `<p class="note">These two only pay off together: alone they add ${pts(pair.solo[0])} and ${pts(pair.solo[1])} points, together ${pts(pair.val)}.</p>` + card(pair);
  } else if (L.length && best >= 1) h += `<p class="small muted">We also tried ${R.tried.toLocaleString("en-US")} neighboring pairs. No pair does much more than its links do one by one.</p>`;
  if (R.done && s < 3 && full - now > 3 && Math.max(best, pair ? pair.val : 0) < 0.4 * (full - now)) h += `<p class="note">From here it takes a connected set, not one street: the full Bike Plan would take you from ${P0(now)}% to ${P0(full)}% of ${name}.</p>`;
  if (L.some(t => U[t.units[0]].pipe) && s === 0) h += `<p class="small muted">Some of these are being built now. Choose "Construction done" above to see what is still missing after that.</p>`;
  box.innerHTML = h;
  for (const b of box.querySelectorAll(".card")) b.onclick = () => choose(tops().find(t => t.tag === b.dataset.tag));
  redraw(true);
}
function choose(t) {
  if (!t) return;
  S.why = null; S.sel = S.sel === t ? null : t;
  if (S.sel) { const q = [[H.x, H.y], ...t.at]; for (const g of t.groups) q.push([GXY[2 * g], GXY[2 * g + 1]]); fitTo(q); }
  for (const b of $("links").querySelectorAll(".card")) b.setAttribute("aria-pressed", String(!!S.sel && S.sel.tag === b.dataset.tag));
  paintPlaces(); legend(); redraw(true);
}
function ask(g) {
  S.sel = null; S.why = S.why && S.why.g === g ? null : explain(g, S.net);
  if (S.why) { const q = [[H.x, H.y], [GXY[2 * g], GXY[2 * g + 1]]]; for (const e of S.why.edges) q.push([NX[EA[e]], NY[EA[e]]]); fitTo(q); }
  paintLinks(); paintPlaces(); legend(); redraw(true);
}
function paintPlaces() {
  const w = S.want, box = $("places");
  if (w < 1) { box.innerHTML = w === 0 ? `<p class="small muted" style="padding-top:8px">Circles are blocks with jobs you can reach calmly, squares are blocks you cannot. Bigger means more jobs.</p>` : ""; return; }
  const L = []; for (let g = 0; g < NG; g++) if (GC[g] === w && nearG[g]) { let d = INF; for (const n of GN[g]) if (dirD[n] < d) d = dirD[n]; L.push([okG[S.net][g], d, g]); }
  L.sort((a, b) => a[1] - b[1]);
  const no = L.filter(a => !a[0]), yes = L.filter(a => a[0]);
  const li = ([k, d, g]) => `<li><button type="button" data-g="${g}" aria-pressed="${!!S.why && S.why.g === g}"><svg width="14" height="14" aria-hidden="true">${k ? `<circle cx="7" cy="7" r="5.5" fill="var(--reach)"/>` : `<rect x="2" y="2" width="10" height="10" fill="none" stroke="var(--fast)" stroke-width="2"/>`}</svg><span>${said(placeName(g))}</span><span class="num muted small">${(d * M.len / 1609.344).toFixed(1)} mi</span></button>${S.why && S.why.g === g ? why() : ""}</li>`;
  const cut = S.more ? 60 : 4, some = CAT[M.cats[w]][2];
  box.innerHTML = `<div class="places">${no.length ? `<p class="small"><strong>Not a calm ride yet.</strong> <span class="muted">Tap one to see what is in the way.</span></p><ul>${no.slice(0, cut).map(li).join("")}</ul>` : ""}${yes.length ? `<p class="small"><strong>Calm ride ${NETWORDS[S.net]}</strong></p><ul>${yes.slice(0, S.more ? 60 : 3).map(li).join("")}</ul>` : ""}${L.length ? "" : `<p class="small muted">No ${some} within 3 miles of here in our data.</p>`}${!S.more && (no.length > 4 || yes.length > 3) ? `<button type="button" class="linkish" id="moreBtn">Show all ${L.length}</button>` : ""}</div>`;
  for (const b of box.querySelectorAll("[data-g]")) b.onclick = () => ask(+b.dataset.g);
  if ($("moreBtn")) $("moreBtn").onclick = () => { S.more = true; paintPlaces(); };
}
function why() {
  const y = S.why, mi = d => (d * M.len / 1609.344).toFixed(1);
  if (y.ok) return `<div class="why">The calm route is ${mi(y.len)} miles, against ${mi(y.direct)} on the most direct streets.</div>`;
  const by = new Map(); for (const k of y.units) { if (U[k].tiny && y.units.length > 1) continue; const q = U[k].street, z = by.get(q) || { mi: 0, k: [] }; z.mi += U[k].mi; z.k.push(k); by.set(q, z); }
  const n = [...by.values()].reduce((a, z) => a + z.k.length, 0);
  return `<div class="why">${n === 1 ? "One street stands in the way:" : `${n} links stand in the way. A route that needs the fewest miles of new work:`}<ul>${[...by].map(([q, z]) => `<li><strong>${esc(z.k.length === 1 ? linkName(z.k[0]) : q)}</strong>, ${miles(z.mi)}${z.k.length > 1 ? ` in ${z.k.length} pieces` : ""}. <span class="muted">${[...new Set(z.k.map(k => STAT[U[k].st]))].join("; ")}.</span></li>`).join("")}</ul></div>`;
}
function legend() {
  const l = (d, t) => `<div><svg width="24" height="8" aria-hidden="true">${d}</svg>${t}</div>`;
  const calm = l(`<path d="M1 4h22" stroke="var(--reach)" stroke-width="3.5"/>`, "Calm ride away"), far = l(`<path d="M1 4h22" stroke="var(--reach)" stroke-width="2" stroke-dasharray="2.5 2.5"/>`, "Calm, but a long way around"), fast = l(`<path d="M1 4h22" stroke="var(--fast)" stroke-width="1.8"/>`, "Fast or busy street");
  const gap = l(`<path d="M2 4h20" stroke="var(--gap-ink)" stroke-width="7"/><path d="M2 4h20" stroke="var(--gap)" stroke-width="4.5"/>`, S.why ? "Would have to be built" : "Missing link");
  $("legend").hidden = false;
  $("legend").innerHTML = !H.on ? fast : S.why ? l(`<path d="M1 4h22" stroke="var(--foreground)" stroke-width="3.5"/>`, S.why.ok ? "Calm route" : "Route, already calm") + (S.why.ok ? "" : gap) + fast
    : S.sel ? calm + l(`<path d="M1 4h22" stroke="var(--opens)" stroke-width="5"/><path d="M3 4h20" stroke="var(--background)" stroke-width="2" stroke-dasharray="0.1 5" stroke-linecap="round"/>`, S.sel.units.length > 1 ? "Opened by these two" : "Opened by this link") + gap : calm + far + fast;
}
const NOTES = [
  "Streets, trails and bike lanes open as of December 2026.",
  "Assumes every project now under construction gets finished.",
  `${M.pkg.label}, ${Math.round(M.pkg.miles)} miles, on top of City projects that are under construction or likely have money.`,
  "Assumes everything in the adopted Bike Plan is built.",
];
const SHORT = ["Today", "Construction done", "Plus our first $40M", "Full Bike Plan"];
function paint() {
  const s = S.net, c = counts[s], w = S.want;
  $("nets").innerHTML = NETS.map((k, i) => `<button type="button" data-i="${i}" aria-pressed="${i === s}"><span class="pct num">${P0(pct(counts[i], w))}%</span><span class="lbl">${SHORT[i]}</span></button>`).join("");
  for (const b of $("nets").children) b.onclick = () => setNet(+b.dataset.i);
  $("netNote").textContent = NOTES[s];
  const v = pct(c, w), what = w < 0 ? "of nearby places are" : w === 0 ? "of nearby jobs are" : `of nearby ${CAT[M.cats[w]][2]} are`;
  $("answer").textContent = `${P0(v)}% ${what} a calm ride away ${NETWORDS[s]}.`;
  $("range").innerHTML = RANGES.map(m => `<button type="button" data-m="${m}" aria-pressed="${m === S.range}">${m} mi</button>`).join("");
  for (const b of $("range").children) b.onclick = () => setRange(+b.dataset.m);
  $("rangeNote").hidden = S.range < 5;
  $("answerSub").textContent = `Out of everything within ${S.range} mile${S.range === 1 ? "" : "s"} by street. Tap a row to see those places and rank links by them.`;
  $("cats").innerHTML = M.cats.map((k, i) => {
    const t = totals[i], a = c[i], z = counts[0][i], pc = t ? 100 * a / t : 0;
    return `<button type="button" class="cat" data-i="${i}" aria-pressed="${w === i}"><span>${CAT[k][0]}</span><span class="bar" aria-hidden="true"><i style="width:${pc.toFixed(1)}%"></i>${s && t ? `<b style="left:calc(${(100 * z / t).toFixed(1)}% - 1px)"></b>` : ""}</span><span class="val num">${t ? `${short(a)} <small>of ${short(t)}</small>` : `<small>none nearby</small>`}</span></button>`;
  }).join("") + (s ? `<p class="small muted" style="margin:8px 0 0">The tick on each bar marks today.</p>` : "");
  for (const b of $("cats").querySelectorAll(".cat")) b.onclick = () => { const i = +b.dataset.i; S.want = S.want === i ? -1 : i; S.why = null; S.sel = null; S.more = false; const y = $("panel").scrollTop; paint(); paintPlaces(); paintLinks(); legend(); redraw(true); saveHash(); $("panel").scrollTop = y; };
  $("result").hidden = false;
}
function setNet(i) { if (i === S.net && !S.sel && !S.why) return; S.net = i; S.sel = null; S.why = null; paint(); paintPlaces(); legend(); if (!cache[i] || !cache[i].done) { cache[i] = null; paintLinks(); redraw(true); testLinks(i); } else { paintLinks(); } saveHash(); }

/** Pick how far counts as nearby, then work everything out again from the same spot. */
function setRange(mi) {
  if (mi === S.range) return;
  S.range = mi; setReach(mi);
  if (!H.on) return;
  const y = $("panel").scrollTop, had = document.activeElement && document.activeElement.closest("#range");
  setHome(H.x, H.y); $("panel").scrollTop = y;
  if (had) $("range").querySelector("[aria-pressed=true]").focus({ preventScroll: true });
}

function districtOf(x, y) {
  for (const d of DIST) { let k = false; for (const r of d.rings) for (let i = 0, j = r.length - 2; i < r.length; j = i, i += 2) if ((r[i + 1] > y) !== (r[j + 1] > y) && x < (r[j] - r[i]) * (y - r[i + 1]) / (r[j + 1] - r[i + 1]) + r[i]) k = !k; if (k) return d.d; }
  return 0;
}
function nearestCorner(st) { // name the start: its street, and the closest crossing street
  let e = st.e, main = EN[e];
  const q = [EA[e], EB[e]], got = new Set(q); let other = 0;
  for (let i = 0; i < q.length && i < 160 && !(main && other); i++) for (let k = AP[q[i]]; k < AP[q[i] + 1]; k++) { const j = AE[k], n = EN[j]; if (n && ER[j] >= 2) { if (!main) main = n; else if (n !== main && !other) other = n; } if (!got.has(AN[k])) { got.add(AN[k]); q.push(AN[k]); } }
  return [main ? M.names[main] : "an unnamed street", other ? M.names[other] : ""];
}
/** Names of the fast streets that close off a small calm pocket, or nothing when the pocket is not small. */
function trapped() {
  const d = calmD[0], names = new Set(); let n = 0;
  for (let i = 0; i < N; i++) if (d[i] < INF && ++n > 120) return [];
  for (let e = 0; e < E; e++) if (!OPEN[0][e] && (d[EA[e]] < INF || d[EB[e]] < INF) && U[EU[e]].street && !U[EU[e]].tiny) names.add(U[EU[e]].street);
  return [...names].slice(0, 3);
}
let ids = 0;
const timing = {};
function setHome(x, y, o) {
  o = o || {};
  const t0 = performance.now(), sn = snap(x, y);
  if (!sn.start || sn.any.d * M.unit > 800) { toast("That spot is off our map. Pick a place in or near Austin."); redraw(true); return false; }
  H.on = true; H.x = x; H.y = y; H.start = sn.start; H.any = sn.any; H.id = ++ids; token++;
  cache.fill(null); TOP = { key: "", list: [], pair: null }; S.sel = null; S.why = null; S.more = false;
  solveDirect(); for (let s = 0; s < 4; s++) solveCalm(s);
  timing.solve = performance.now() - t0;
  H.d = districtOf(x, y);
  const [a, b] = nearestCorner(sn.start);
  let txt = `Starting on <b>${esc(a)}</b>${b ? ` near ${esc(b)}` : ""}${H.d ? `, Council District ${H.d}` : ". This is outside Austin city limits, where the Bike Plan and City data stop, so results are less certain"}.`;
  if (sn.any.e !== sn.start.e && !sn.any.calm && sn.start.calm && EU[sn.any.e] >= 0) txt += ` Your pin is closest to ${esc(EN[sn.any.e] ? M.names[EN[sn.any.e]] : "a fast street")}, a fast street, so we start from the nearest calm one, ${Math.round(sn.start.d * M.unit * 3.281 / 10) * 10} ft away.`;
  if (!EN[sn.start.e] || ER[sn.start.e] === 1) txt = txt.replace("Starting on", "Starting on a driveway or path off");
  const trap = trapped();
  if (sn.start.calm && trap.length) txt += ` Every way out of here on our map leads onto a fast street (${esc(list(trap))}). If you know another way out, drag the pin there.`;
  if (!sn.start.calm) txt += " There is no calm street within 1,000 ft of this pin today.";
  $("fromText").innerHTML = txt;
  $("intro").hidden = $("starters").hidden = $("searchBox").hidden = $("privacy").hidden = true; $("changeBtn").textContent = "Change";
  if (!o.keepView) fitHome();
  $("boot").hidden = true;
  paint(); paintPlaces(); legend(); paintLinks(); drawSoon();
  timing.answer = performance.now() - t0;
  if (!o.keepView) $("panel").scrollTop = 0;
  saveHash();
  setTimeout(() => { if (H.on) testLinks(S.net); }, 60);
  return true;
}

// ---------------------------------------------------------------- shareable address
const hashText = () => { const [lon, lat] = toLL(H.x, H.y); return `#at=${lat.toFixed(3)},${lon.toFixed(3)}` + (S.range !== 3 ? "&mi=" + S.range : "") + (S.net ? "&net=" + NETS[S.net] : "") + (S.want >= 0 ? "&want=" + M.cats[S.want] : ""); };
function saveHash() { if (H.on) try { history.replaceState(null, "", hashText()); } catch (e) {} }
function readHash() {
  const q = {}; for (const kv of location.hash.slice(1).split("&")) { const i = kv.indexOf("="); if (i > 0) q[kv.slice(0, i)] = kv.slice(i + 1); }
  const m = /^(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)$/.exec(q.at || "");
  if (!m) return false;
  S.range = RANGES.includes(+q.mi) ? +q.mi : 3; setReach(S.range);
  S.net = Math.max(0, NETS.indexOf(q.net)); S.want = M.cats.indexOf(q.want);
  const p = toXY(+m[2], +m[1]);
  if (!(p[0] > 0 && p[1] > 0 && p[0] < M.w && p[1] < M.h)) return false;
  return setHome(p[0], p[1]);
}
$("shareBtn").onclick = async () => {
  const url = location.href.split("#")[0] + hashText();
  if (navigator.share && matchMedia("(pointer: coarse)").matches) { try { await navigator.share({ title: document.title, url }); return; } catch (e) { if (e && e.name === "AbortError") return; } }
  try { await navigator.clipboard.writeText(url); $("shareBtn").textContent = "Copied"; setTimeout(() => { $("shareBtn").textContent = "Copy link"; }, 1800); } catch (e) { toast("Could not copy. The address bar has the same link."); }
};
window.addEventListener("hashchange", () => { if (!H.on || location.hash !== hashText()) readHash(); });

// ---------------------------------------------------------------- ways to start
$("locBtn").onclick = () => {
  if (!navigator.geolocation) { toast("This browser cannot share a location. Tap the map instead."); return; }
  $("locBtn").textContent = "Finding you\u2026";
  const back = () => { $("locBtn").textContent = "Use my location"; };
  navigator.geolocation.getCurrentPosition(g => { back(); const p = toXY(g.coords.longitude, g.coords.latitude); if (!(p[0] > 0 && p[1] > 0 && p[0] < M.w && p[1] < M.h)) toast("You seem to be outside Austin. Tap the map to pick a place."); else setHome(p[0], p[1]); }, () => { back(); toast("No location. Tap the map or type a corner instead."); }, { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 });
};
$("exBtn").onclick = () => { const p = toXY(M.example[0], M.example[1]); setHome(p[0], p[1]); };
$("changeBtn").onclick = () => { const h = !$("starters").hidden; $("starters").hidden = $("searchBox").hidden = $("privacy").hidden = h; $("changeBtn").textContent = h ? "Change" : "Close"; if (!h && matchMedia("(pointer: fine)").matches) $("q").focus(); };

// corner search, built from the network's own street names
let LOW = null; const q = $("q"), hits = $("hits"); let sel = -1, found = [];
const norm = s => s.toLowerCase().replace(/[^a-z0-9 ]+/g, " ").replace(/\b(street|avenue|road|boulevard|drive|lane|north|south|east|west)\b/g, w => ({ street: "st", avenue: "ave", road: "rd", boulevard: "blvd", drive: "dr", lane: "ln", north: "n", south: "s", east: "e", west: "w" })[w]).replace(/\s+/g, " ").trim();
function streetsLike(t, max) {
  const n = norm(t); if (!n) return [];
  const A = [], Bb = [];
  for (let i = 1; i < LOW.length && A.length < max; i++) { const s = " " + LOW[i] + " "; const k = s.indexOf(" " + n); if (k < 0) continue; (k === 0 || /^ [nsew] $/.test(s.slice(0, k + 1)) ? A : Bb).push(i); }
  return A.concat(Bb).slice(0, max);
}
function corners(L, right) {
  const inL = new Set(L), want = right ? new Set(streetsLike(right, 400)) : null, out = new Map();
  for (let e = 0; e < E && out.size < 400; e++) if (inL.has(EN[e])) for (const n of [EA[e], EB[e]]) for (let k = AP[n]; k < AP[n + 1]; k++) { const o = EN[AE[k]]; if (!o || o === EN[e] || (want ? !want.has(o) : inL.has(o))) continue; const key = EN[e] + "," + o; if (!out.has(key)) out.set(key, { t: `${M.names[EN[e]]} & ${M.names[o]}`, n, r: L.indexOf(EN[e]) * 1e5 + o }); }
  return [...out.values()].sort((a, b) => a.r - b.r);
}
function look() {
  if (!LOW) LOW = M.names.map(norm);
  const parts = q.value.split(/\s*(?:&|\/|,|\band\b|\bat\b)\s*/i), L = streetsLike(parts[0], 40);
  found = [];
  if (parts.length > 1 && L.length) found = corners(L, parts[1]).slice(0, 8);
  else if (norm(parts[0]).length > 1) found = L.slice(0, 7).map(i => ({ t: M.names[i], s: i }));
  sel = -1; hits.hidden = !found.length; q.setAttribute("aria-expanded", String(!!found.length));
  hits.innerHTML = found.map((f, i) => `<li role="option" id="h${i}" data-i="${i}" aria-selected="false">${esc(f.t)}${f.s ? ` <span class="muted small">then a cross street</span>` : ""}</li>`).join("");
}
function take(i) {
  const f = found[i]; if (!f) return;
  if (f.s) { q.value = f.t + " & "; q.focus(); const c = corners([f.s], ""); found = c.slice(0, 40); hits.innerHTML = found.map((g, j) => `<li role="option" id="h${j}" data-i="${j}" aria-selected="false">${esc(g.t)}</li>`).join(""); hits.hidden = !found.length; sel = -1; return; }
  hits.hidden = true; q.setAttribute("aria-expanded", "false"); q.value = ""; q.blur(); setHome(NX[f.n], NY[f.n]);
}
q.addEventListener("input", look);
q.addEventListener("keydown", ev => {
  if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { ev.preventDefault(); if (!found.length) return; sel = (sel + (ev.key === "ArrowDown" ? 1 : -1) + found.length) % found.length; [...hits.children].forEach((l, i) => { l.setAttribute("aria-selected", String(i === sel)); if (i === sel) l.scrollIntoView({ block: "nearest" }); }); q.setAttribute("aria-activedescendant", "h" + sel); }
  else if (ev.key === "Enter") { ev.preventDefault(); take(Math.max(0, sel)); } else if (ev.key === "Escape") { hits.hidden = true; }
});
hits.addEventListener("pointerdown", ev => ev.preventDefault());
hits.addEventListener("click", ev => { const l = ev.target.closest("li"); if (l) take(+l.dataset.i); });
q.addEventListener("blur", () => setTimeout(() => { hits.hidden = true; }, 150));

// ---------------------------------------------------------------- theme, zoom, split
function icon() { const d = dark(); $("themeIcon").setAttribute("d", d ? "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" : "M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z"); $("themeBtn").setAttribute("aria-label", d ? "Switch to light mode" : "Switch to dark mode"); }
$("themeBtn").onclick = () => { const d = !dark(); document.documentElement.classList.toggle("dark", d); document.documentElement.classList.toggle("light", !d); try { localStorage.setItem("atx-bike-theme", d ? "dark" : "light"); } catch (e) {} icon(); redraw(true); };
$("zin").onclick = () => { zoomAt(cw / 2, ch / 2, 1.6); redraw(true); };
$("zout").onclick = () => { zoomAt(cw / 2, ch / 2, 1 / 1.6); redraw(true); };
$("zfit").onclick = () => { if (H.on) fitHome(); else fitCity(); redraw(true); };
{
  const g = $("grip"), W = $("mapWrap"), main = document.querySelector("main"); let y0 = null, h0 = 0, drag = false;
  const set = p => { main.style.setProperty("--map-h", clamp(p, 22, 80) + "%"); resize(); B.ok ? redraw() : 0; };
  g.addEventListener("pointerdown", ev => { g.setPointerCapture(ev.pointerId); y0 = ev.clientY; h0 = W.offsetHeight; drag = false; });
  g.addEventListener("pointermove", ev => { if (y0 === null) return; if (Math.abs(ev.clientY - y0) > 4) drag = true; if (drag) set(100 * (h0 + ev.clientY - y0) / main.offsetHeight); });
  g.addEventListener("pointerup", () => { y0 = null; });
  g.addEventListener("click", () => { if (drag) { drag = false; return; } const p = 100 * W.offsetHeight / main.offsetHeight; set(p > 55 ? 28 : p < 35 ? 46 : 70); });
}
let rz = 0;
new ResizeObserver(() => { cancelAnimationFrame(rz); rz = requestAnimationFrame(() => { const w = cw, h = ch; resize(); if (w !== cw || h !== ch) redraw(true); }); }).observe($("mapWrap"));

/** The home page can hand over a start: #here asks for the location, #corner=Burnet%20%26%2045th looks up a corner. Both stay on this device. */
function startFrom(h) {
  if (h === "#here") { $("locBtn").click(); return; }
  if (!h.startsWith("#corner=")) return;
  try { q.value = decodeURIComponent(h.slice(8)); } catch (e) { return; }
  look();
  if (found.length && !found[0].s) take(0);
  else if (found.length) { q.focus(); toast("Now pick your street and a cross street."); }
  else toast("We could not find that corner. Try a street and a cross street, like Burnet & 45th, or tap the map.");
}

// ---------------------------------------------------------------- go
icon(); resize(); legend();
timing.decode = performance.now() - T0;
if (!readHash()) { redraw(true); startFrom(location.hash); }
$("boot").hidden = true;
timing.ready = performance.now();
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => redraw(true));
window.FrontDoor = { M, H, S, U, NETS, counts, totals, cache, timing, setHome, setRange, toXY, toLL, NX, NY, okN, dirD, calmD, explain, tops, testLinks, pct, linkName, N, E, view: () => ({ x: V.x, y: V.y, k: V.s }), toScreen: (x, y) => [(x - V.x) * V.s + cw / 2, (V.y - y) * V.s + ch / 2] };

})();
</script>
</body>
</html>
"""


# --- what the page should answer, worked out in Python on the full network ------------------------------------------
def expect(cfg, prob, built, count: int, seed: int = 20261225):
    """Route random homes on the full, unmerged, uncropped network with scipy and save the counts."""
    e, a, b, kept, austin = (built[k] for k in ("e", "a", "b", "kept", "austin"))
    groups, jobs = snap_destinations(prob, a, b, built["keep"], *built["groups_full"])
    blk = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    c = blk.geometry.centroid
    ok = shapely.contains_xy(austin, c.x, c.y) & (blk["POP20"] > 0)
    rng = np.random.default_rng(seed)
    homes = rng.choice(np.flatnonzero(ok), size=count, replace=False, p=blk["POP20"][ok] / blk["POP20"][ok].sum())
    n = len(prob.node_ids)
    geoms = e["geometry"].to_numpy()
    calm_i = np.flatnonzero(kept & prob.edge_calm & ~e["scrap"].to_numpy())
    all_i = np.flatnonzero(kept)
    trees = {k: shapely.STRtree(geoms[i]) for k, i in (("calm", calm_i), ("all", all_i))}
    unit = prob.edge_unit
    pkg = np.zeros(len(prob.units), bool)
    pkg[built["pkg"]] = True
    nets = {"today": prob.open_edges(None, start="today"), "pipeline": prob.open_edges(None), "package": prob.open_edges(pkg)}
    nets["plan"] = nets["pipeline"] | prob.edge_plan

    def matrix(op, extra):
        i = np.flatnonzero(op)
        aa, bb, w = np.r_[a[i], [n, n]], np.r_[b[i], extra[:2]], np.r_[prob.edge_len[i], extra[2:]]
        d = pd.DataFrame({"a": np.minimum(aa, bb), "b": np.maximum(aa, bb), "w": np.maximum(w, 1e-6)}).groupby(["a", "b"], as_index=False)["w"].min()
        return csr_matrix((d["w"], (d["a"], d["b"])), shape=(n + 1, n + 1))

    def count_ok(direct, calm):
        good = (direct <= REACH_M) & ((calm < DETOUR * direct) | (calm == direct))
        near = direct <= REACH_M
        row = {"jobs": [int(jobs[good[jobs.index]].sum()), int(jobs[near[jobs.index]].sum())]}
        for cat in CATS[1:]:
            g = [x[2] for x in groups if x[0] == cat]
            row[cat] = [int(sum(good[v].any() for v in g)), int(sum(near[v].any() for v in g))]
        return row

    out = []
    for h in homes:
        pt = shapely.Point(c.x.iloc[h], c.y.iloc[h])
        i, d = trees["calm"].query_nearest(pt, return_distance=True, all_matches=False)
        i = calm_i[i[0]] if d[0] <= SNAP_M else all_i[trees["all"].query_nearest(pt, all_matches=False)[0]]
        L = prob.edge_len[i]
        f = geoms[i].project(pt) / geoms[i].length
        if np.hypot(*(np.asarray(geoms[i].coords[0])[:2] - prob.node_xy[a[i]])) > np.hypot(*(np.asarray(geoms[i].coords[-1])[:2] - prob.node_xy[a[i]])):
            f = 1 - f
        extra = [a[i], b[i], f * L, (1 - f) * L]
        direct = dijkstra(matrix(np.ones(len(a), bool), extra), directed=False, indices=n, limit=DETOUR * REACH_M)[:n]
        lonlat = gpd.GeoSeries([pt], crs=cfg.metric_crs).to_crs(4326).iloc[0]
        row = {"lon": lonlat.x, "lat": lonlat.y, "snap_street": e["street"].iloc[i], "nets": {}, "links": {}}
        calm = {}
        for k, op in nets.items():
            calm[k] = dijkstra(matrix(op, extra), directed=False, indices=n, limit=DETOUR * REACH_M)[:n]
            row["nets"][k] = count_ok(direct, calm[k])
        # single links: every closed link touching the calm reach today, built alone with its slip links
        op = nets["today"]
        miles, kind = prob.units["miles"].to_numpy(), prob.units["kind"].to_numpy()
        tiny = (kind == "unnamed") & (miles <= TINY_MI)
        reach = np.isfinite(calm["today"]) & (direct <= REACH_M)
        closed = kept & ~op
        cand = np.unique(unit[closed & (reach[a] | reach[b])])
        gains = {}
        for u in rng.choice(cand, size=min(40, len(cand)), replace=False):
            nodes = np.unique(np.r_[a[kept & (unit == u)], b[kept & (unit == u)]])
            touch = np.isin(a, nodes) | np.isin(b, nodes)
            ab = np.unique(unit[touch & closed & tiny[np.maximum(unit, 0)]]) if not tiny[u] else []
            o2 = op | np.isin(unit, np.r_[[u], ab])
            r = count_ok(direct, dijkstra(matrix(o2, extra), directed=False, indices=n, limit=DETOUR * REACH_M)[:n])
            gains[int(u)] = [r[k][0] - row["nets"]["today"][k][0] for k in CATS]
        row["links"] = gains
        out.append(row)
        print(f"  home {len(out)}/{count}: {row['snap_street'] or 'unnamed'}, {row['nets']['today']['jobs']}")
    units = np.unique(unit[kept & (unit >= 0)])
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "expected_reach.json").write_text(json.dumps({"units": units.tolist(), "homes": out}))
    print(f"[FrontDoor] Wrote {WORK / 'expected_reach.json'}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--expect", type=int, default=0, metavar="N", help="also route N random homes in Python for the parity check")
    ap.add_argument("--published", action="store_true", help="use the published network, without the corrections in packages/corrections.py")
    args = ap.parse_args()
    cfg = load_config()
    prob = load_problem(cfg)
    if not args.published:
        prob = for_page(prob)
    built = build(cfg, prob)
    if args.expect:
        expect(cfg, prob, built, args.expect)


if __name__ == "__main__":
    main()
