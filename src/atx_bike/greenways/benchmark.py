"""Vancouver, Portland and Austin under one rule: is there a quiet street route beside each big street?

One set of OpenStreetMap (OSM) rules is used for all three cities.
  streets     ->  every street and path becomes quiet, big, small tertiary, link, freeway or unusable (`classify`)
  stretches   ->  a sample point every 100 m on every big street, each with the 1 (or 2) mile stretch around it
  parallel    ->  the best route between the two ends of the stretch on quiet streets and paths, inside a strip along
                  the big street, with at most 100 m per mile spent on any busier street
  why         ->  for each stretch that fails, the shortest single missing link that would fix it, and what is in its way
  fixes       ->  how far calming collectors, a short protected stretch or one new link would raise the pass rate
  anatomy     ->  the signed local bikeways as built: length, directness, turns, crossings, signals, car filters

Run:  PYTHONPATH=src .venv/bin/python -m atx_bike.greenways.benchmark [parse|parallel|fixes|anatomy|all] [city ...]
Needs the `osmium` command and the BBBike extracts (downloaded if missing). `all` takes about 20 minutes on one core.
Results: data/outputs/greenways/benchmark/. Write-up: research/greenways/vancouver_comparison.md.
"""

from __future__ import annotations

import heapq
import json
import subprocess
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from numba import njit
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.ops import substring

from atx_bike.config import PROJECT_ROOT

RAW = PROJECT_ROOT / "data" / "raw"
SRC = RAW / "greenways"
PARSED = SRC / "parsed"
OUT = PROJECT_ROOT / "data" / "outputs" / "greenways" / "benchmark"
CRS = {"Vancouver": 32610, "Portland": 32610, "Austin": 32614}
CITY_RELATION = {"Vancouver": 1852574, "Portland": 186579}  # Austin uses the City's own full-purpose limits
MILE = 1609.344

QUIET, PATH, TERTIARY, BIG, LINK, FREEWAY, SIDEPATH, FOOTWAY = range(8)
UNPAVED = {"ground", "dirt", "earth", "mud", "gravel", "pebblestone", "unpaved", "grass", "sand", "rock", "woodchips", "stepping_stones"}
SPEED_BUSY, SPEED_FREEWAY = 56, 80  # km/h: 35 and 50 mph
LAYERS = 21  # the route search counts metres of busy street in 20 steps up to the cap
CAP_PER_MILE = 100.0  # metres of busy street a route may use, per mile
TURN_COST = 25.0  # metres added per turn when choosing between routes; reported lengths leave it out
TURN_ANGLE = 45.0

WAY_TAGS = ["highway", "name", "ref", "lanes", "maxspeed", "oneway", "oneway:bicycle", "cycleway", "surface", "access", "bicycle",
            "motor_vehicle", "vehicle", "footway", "path", "bridge", "tunnel", "motorroad", "crossing", "lcn", "cyclestreet",
            "bicycle_road", "cycleway:both", "cycleway:left", "cycleway:right"]
NODE_TAGS = ["highway", "crossing", "crossing:signals", "barrier", "bicycle", "motor_vehicle", "traffic_calming", "flashing_lights"]
BARRIER_TAGS = ["railway", "waterway", "natural", "leisure", "landuse", "amenity", "aeroway", "tunnel", "name"]
NOT_STREETS = {"construction", "proposed", "abandoned", "raceway", "platform", "corridor", "elevator", "razed", "rest_area", "services", "via_ferrata", "bus_guideway"}


# --- 1. Read OSM -----------------------------------------------------------------------------------------------------
def boundary(city: str) -> shapely.Geometry:
    """City limits: the OSM relation for Vancouver and Portland, the City's full-purpose limits for Austin."""
    if city == "Austin":
        j = gpd.read_parquet(RAW / "coa" / "jurisdictions.parquet")
        return j[j.JURISDICTION_LABEL == "AUSTIN FULL PURPOSE"].to_crs(CRS[city]).union_all()
    pbf = PARSED / f"{city}_limits.osm.pbf"
    subprocess.run(["osmium", "getid", "-r", str(SRC / f"{city}.osm.pbf"), f"r{CITY_RELATION[city]}", "-o", str(pbf), "--overwrite"], check=True)
    out = subprocess.run(["osmium", "export", str(pbf), "-f", "geojson", "--geometry-types=polygon"], capture_output=True, check=True)
    shapes = gpd.read_file(out.stdout.decode())
    return shapes[shapes.name == city].to_crs(CRS[city]).union_all()


def fetch_austin_areas() -> None:
    """City annexation history (to date each area) and neighborhood names, from the City's open data."""
    base, pages = "https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services", []
    while not pages or len(pages[-1]) == 2000:
        query = urllib.parse.urlencode({"where": "JURISDICTION_TYPE='FULL'", "outFields": "EFFECTIVE_DATE", "orderByFields": "OBJECTID", "resultOffset": 2000 * len(pages), "outSR": 4326, "f": "geojson"})
        pages.append(gpd.read_file(f"{base}/BOUNDARIES_jurisdiction_history/FeatureServer/0/query?{query}"))
    a = pd.concat(pages)
    year = pd.to_datetime(a.EFFECTIVE_DATE, unit="ms").dt.year
    gpd.GeoDataFrame({"year": year.to_numpy()}, geometry=a.geometry.make_valid().to_numpy(), crs=4326).to_parquet(SRC / "austin_annexations.parquet")
    urllib.request.urlretrieve(f"{base}/Neighborhoods/FeatureServer/0/query?where=1%3D1&outFields=NEIGHNAME&outSR=4326&f=geojson", SRC / "austin_neighborhoods.geojson")


def parse(city: str) -> None:
    """Cut the extract to the city plus 1.8 km and save its streets, tagged points, bike routes and barriers."""
    import osmium

    PARSED.mkdir(parents=True, exist_ok=True)
    pbf = SRC / f"{city}.osm.pbf"
    if not pbf.exists():
        urllib.request.urlretrieve(f"https://download.bbbike.org/osm/bbbike/{city}/{city}.osm.pbf", pbf)
    if city == "Austin" and not (SRC / "austin_annexations.parquet").exists():
        fetch_austin_areas()
    limits = boundary(city)
    gpd.GeoDataFrame({"city": [city]}, geometry=[limits], crs=CRS[city]).to_parquet(PARSED / f"{city}_boundary.parquet")
    clip, cut = PARSED / f"{city}_clip.geojson", PARSED / f"{city}_clip.osm.pbf"
    clip.write_text(gpd.GeoSeries([limits.buffer(1800).simplify(100)], crs=CRS[city]).to_crs(4326).to_json())
    subprocess.run(["osmium", "extract", "-p", str(clip), str(pbf), "-o", str(cut), "--overwrite"], check=True)
    ways, nodes, rels = [], [], []
    for o in osmium.FileProcessor(str(cut)).with_locations():
        if o.is_way():
            kind = o.tags.get("highway")
            if kind is None or kind in NOT_STREETS or o.tags.get("area") == "yes":
                continue
            pts = [(n.ref, n.lon, n.lat) for n in o.nodes if n.location.valid()]
            if len(pts) > 1:
                ways.append((o.id, *map(list, zip(*pts)), *[o.tags.get(k) for k in WAY_TAGS]))
        elif o.is_node() and any(k in o.tags for k in ("highway", "crossing", "barrier", "traffic_calming")):
            nodes.append((o.id, o.lon, o.lat, *[o.tags.get(k) for k in NODE_TAGS]))
    for o in osmium.FileProcessor(str(pbf), osmium.osm.RELATION):
        t = o.tags
        if (t.get("type") == "route" and t.get("route") == "bicycle") or t.get("type") == "restriction":
            rels.append((o.id, t.get("type"), t.get("name") or t.get("description") or t.get("ref"), t.get("network"), t.get("cycle_network"),
                         t.get("state"), t.get("except"), json.dumps([(m.type, m.ref, m.role) for m in o.members])))
    pd.DataFrame(ways, columns=["way_id", "nodes", "lon", "lat", *WAY_TAGS]).to_parquet(PARSED / f"{city}_ways.parquet")
    pd.DataFrame(nodes, columns=["node", "lon", "lat", *NODE_TAGS]).to_parquet(PARSED / f"{city}_nodes.parquet")
    pd.DataFrame(rels, columns=["rel", "type", "name", "network", "cycle_network", "state", "except", "members"]).to_parquet(PARSED / f"{city}_relations.parquet")
    bar = PARSED / f"{city}_barriers.osm.pbf"
    subprocess.run(["osmium", "tags-filter", str(cut), "w/railway=rail,light_rail", "w/waterway=river,stream,canal", "nwr/natural=water",
                    "nwr/leisure=park,golf_course,nature_reserve,sports_centre", "nwr/landuse=cemetery,military,railway",
                    "nwr/amenity=university,college,school,hospital", "nwr/aeroway=aerodrome", "-o", str(bar), "--overwrite"], check=True)
    out = subprocess.run(["osmium", "export", str(bar), "-f", "geojsonseq", "-x", "print_record_separator=false", "--geometry-types=linestring,polygon"],
                         capture_output=True, check=True)
    feats = [json.loads(line) for line in out.stdout.decode().splitlines()]
    feats = [f for f in feats if any(k in f["properties"] for k in BARRIER_TAGS[:7])]
    gpd.GeoDataFrame(pd.DataFrame([{k: f["properties"].get(k) for k in BARRIER_TAGS} for f in feats]),
                     geometry=[shapely.geometry.shape(f["geometry"]) for f in feats], crs=4326).to_crs(CRS[city]).to_parquet(PARSED / f"{city}_barriers.parquet")


# --- 2. One classification for every city ------------------------------------------------------------------------------
def classify(w: pd.DataFrame) -> pd.DataFrame:
    """Give each OSM way a class. Tags only, so the same way would get the same class in any city."""
    text = w.maxspeed.fillna("")
    kmh = text.str.extract(r"(\d+)")[0].astype(float) * np.where(text.str.contains("mph"), 1.609, 1.0)
    lanes = pd.to_numeric(w.lanes, errors="coerce")
    h, one = w.highway, w.oneway.isin(["yes", "-1", "true", "1"])
    bike_ok, paved = w.bicycle.isin(["yes", "designated", "permissive", "official"]), ~w.surface.isin(UNPAVED)
    shut = (w.access.isin(["private", "no", "customers"]) & ~bike_ok) | w.bicycle.isin(["no", "private"])
    busy = (lanes >= 4) | (one & (lanes >= 2)) | (kmh >= SPEED_BUSY)
    cls = pd.Series(-1, index=w.index)
    cls[h.isin(["residential", "living_street", "unclassified", "road"]) & ~shut & ~((lanes >= 4) | (kmh >= SPEED_BUSY))] = QUIET
    cls[h.isin(["residential", "unclassified"]) & ~shut & ((lanes >= 4) | (kmh >= SPEED_BUSY))] = LINK
    cls[h.eq("tertiary")] = TERTIARY
    cls[h.eq("tertiary") & busy] = BIG
    cls[h.isin(["primary", "secondary", "trunk"])] = BIG
    cls[h.isin(["primary_link", "secondary_link", "tertiary_link"])] = LINK
    cls[h.isin(["motorway", "motorway_link", "trunk_link"]) | (h.eq("trunk") & ((kmh >= SPEED_FREEWAY) | w.motorroad.eq("yes") | w.bicycle.eq("no")))] = FREEWAY
    walk = h.isin(["path", "footway", "pedestrian"])
    cls[h.eq("cycleway") & ~shut & ~w.surface.isin(UNPAVED - {"gravel"})] = PATH
    cls[walk & ~shut & paved & bike_ok & ~w.footway.isin(["sidewalk"])] = PATH
    cls[h.eq("path") & ~shut & paved & w.surface.notna() & w.bicycle.isna()] = PATH
    cls[h.eq("footway") & w.footway.eq("crossing") & ~shut] = PATH
    cls[walk & cls.eq(-1) & ~w.bicycle.isin(["no"]) & ~w.access.isin(["private", "no"]) & paved & ~w.footway.isin(["sidewalk"])] = FOOTWAY
    return w.assign(cls=cls, oneway=one, tertiary=h.eq("tertiary"))[cls >= 0]


def split_ways(w: pd.DataFrame, crs: int) -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    """Cut the ways at every shared point. Returns street pieces (edges) and the points where they meet (nodes)."""
    n = w.nodes.str.len().to_numpy()
    ref, way = np.concatenate(w.nodes.to_numpy()), np.repeat(np.arange(len(w)), n)
    xy = shapely.get_coordinates(gpd.points_from_xy(np.concatenate(w.lon.to_numpy()), np.concatenate(w.lat.to_numpy()), crs=4326).to_crs(crs))
    first = np.r_[0, np.cumsum(n)[:-1]]
    uniq, inv, count = np.unique(ref, return_inverse=True, return_counts=True)
    cut = count[inv] > 1
    cut[first] = cut[first + n - 1] = True
    at = np.flatnonzero(cut)
    a, b = at[:-1], at[1:]
    keep = way[a] == way[b]
    a, b = a[keep], b[keep]
    size = b - a + 1
    take = np.repeat(a - np.r_[0, np.cumsum(size)[:-1]], size) + np.arange(size.sum())
    geom = shapely.linestrings(xy[take], indices=np.repeat(np.arange(len(a)), size))
    ends = np.unique(np.r_[inv[a], inv[b]])
    new = np.full(len(uniq), -1)
    new[ends] = np.arange(len(ends))
    xy_u = np.empty((len(uniq), 2))
    xy_u[inv] = xy
    e = w.iloc[way[a]].drop(columns=["nodes", "lon", "lat"]).reset_index(drop=True).assign(u=new[inv[a]], v=new[inv[b]])
    e = gpd.GeoDataFrame(e, geometry=geom, crs=crs)
    return e, pd.DataFrame({"osm": uniq[ends], "x": xy_u[ends, 0], "y": xy_u[ends, 1]})


def _bearing(line: np.ndarray, at_end: bool, reach: float = 20.0) -> np.ndarray:
    """Direction of travel (degrees) over the first or last 20 m of each line."""
    size = shapely.length(line)
    d = np.minimum(reach, size)
    p = shapely.line_interpolate_point(line, size - d if at_end else np.zeros(len(line)))
    q = shapely.line_interpolate_point(line, size if at_end else d)
    return np.degrees(np.arctan2(shapely.get_y(q) - shapely.get_y(p), shapely.get_x(q) - shapely.get_x(p)))


def _turn(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.abs((np.asarray(b) - np.asarray(a) + 180.0) % 360.0 - 180.0)


@dataclass
class Net:
    """A street network ready for routing. `quiet` marks the pieces a greenway may use without limit."""

    e: gpd.GeoDataFrame
    n: pd.DataFrame
    limits: shapely.Geometry
    quiet: np.ndarray = field(init=False)
    usable: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        g = self.e.geometry.to_numpy()
        self.u, self.v, self.len = self.e.u.to_numpy(np.int64), self.e.v.to_numpy(np.int64), shapely.length(g)
        self.b0, self.b1 = _bearing(g, False), _bearing(g, True)
        ends = np.r_[self.u, self.v]
        order = np.argsort(ends, kind="stable")
        self.adj = (order % len(g)).astype(np.int64)  # edge ids around each node
        self.ptr = np.r_[0, np.cumsum(np.bincount(ends, minlength=len(self.n)))].astype(np.int64)
        self.deg = np.diff(self.ptr)
        self.tree = shapely.STRtree(g)
        self._sidepaths()
        self.use(set())
        self.work = np.full(2 * len(g) * LAYERS, np.inf), np.full(2 * len(g) * LAYERS, -1, np.int64)

    def _sidepaths(self) -> None:
        """A path within 20 m of a big street and running the same way is part of that street, not a quiet parallel."""
        c = self.e.cls.to_numpy().copy()
        paths, big = np.flatnonzero(np.isin(c, [PATH, FOOTWAY])), np.flatnonzero(np.isin(c, [BIG, TERTIARY, FREEWAY, LINK]))
        g = self.e.geometry.to_numpy()
        i, j = shapely.STRtree(g[big]).query(shapely.line_interpolate_point(g[paths], 0.5, normalized=True), predicate="dwithin", distance=20)
        chord = lambda k: np.degrees(np.arctan2(self.n.y.to_numpy()[self.v[k]] - self.n.y.to_numpy()[self.u[k]], self.n.x.to_numpy()[self.v[k]] - self.n.x.to_numpy()[self.u[k]]))
        d = _turn(chord(paths[i]), chord(big[j]))
        c[paths[i[np.minimum(d, 180 - d) < 30]]] = SIDEPATH
        self.e["cls"] = c

    def use(self, options: set[str]) -> Net:
        """Pick the rules: the main ones, or one of the tests (`tertiary quiet`, `streets only`, `all footways`, `residential only`)."""
        c = self.e.cls.to_numpy()
        self.quiet = np.isin(c, [QUIET, PATH] + [TERTIARY] * ("tertiary quiet" in options) + [FOOTWAY] * ("all footways" in options))
        if "tertiary quiet" in options:
            self.quiet |= self.e.tertiary.to_numpy()
        if "streets only" in options:
            self.quiet &= c != PATH
        if "residential only" in options:
            self.quiet &= ~self.e.highway.isin(["unclassified"]).to_numpy()
        self.usable = self.quiet | np.isin(c, [TERTIARY, BIG, LINK, SIDEPATH])
        is_big = c == BIG
        if "tertiary big" in options:
            is_big = is_big | self.e.tertiary.to_numpy()
        if "no tertiary" in options or "tertiary quiet" in options:
            is_big = is_big & ~self.e.tertiary.to_numpy()
        self.is_big = is_big
        self.big_node = np.bincount(np.r_[self.u, self.v], np.tile(is_big, 2), minlength=len(self.n)) > 0
        self.quiet_node = np.bincount(np.r_[self.u, self.v], np.tile(self.quiet, 2), minlength=len(self.n)) > 0
        return self


def load(city: str) -> Net:
    edges, nodes = split_ways(classify(pd.read_parquet(PARSED / f"{city}_ways.parquet")), CRS[city])
    return Net(edges, nodes, gpd.read_parquet(PARSED / f"{city}_boundary.parquet").geometry[0])


# --- 3. Big-street stretches ---------------------------------------------------------------------------------------------
def chains(net: Net) -> list[tuple[np.ndarray, np.ndarray, shapely.LineString]]:
    """Join big-street pieces end to end, going straight on (same name first). Returns (nodes, distance along, line) for each."""
    big, name = np.flatnonzero(net.is_big), net.e.name.fillna("").to_numpy()
    one = net.e.oneway.to_numpy()
    out_dir = {}  # (edge, node) -> direction pointing away from the node
    at: dict[int, list[int]] = {}
    for k in big:
        for node, d in ((net.u[k], net.b0[k]), (net.v[k], net.b1[k] + 180)):
            out_dir[k, node] = d
            at.setdefault(node, []).append(k)
    mate: dict[tuple[int, int], int] = {}
    for node, ks in at.items():
        pairs = []
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                if a == b or (one[a] and one[b] and (net.v[a] == node) == (net.v[b] == node)):
                    continue
                bend = 180 - _turn(out_dir[a, node], out_dir[b, node])
                if bend < 50:
                    pairs.append((bend - 30 * (name[a] == name[b]), a, b))
        used = set()
        for _, a, b in sorted(pairs):
            if a not in used and b not in used:
                mate[a, node], mate[b, node] = b, a
                used |= {a, b}
    seen, result = set(), []
    starts = [(k, x) for k in big for x in (net.u[k], net.v[k]) if (k, x) not in mate] + [(k, net.u[k]) for k in big]
    geoms = net.e.geometry.to_numpy()
    for k, node in starts:
        if k in seen:
            continue
        nodes, pts, dist = [node], [], [0.0]
        while k is not None and k not in seen:
            seen.add(k)
            c = shapely.get_coordinates(geoms[k])
            forward = net.u[k] == nodes[-1]
            pts.append(c if forward else c[::-1])
            nodes.append(net.v[k] if forward else net.u[k])
            dist.append(dist[-1] + net.len[k])
            k = mate.get((k, nodes[-1]))
        result.append((np.array(nodes), np.array(dist), shapely.LineString(np.concatenate(pts))))
    return result


def samples(net: Net, step: float = 100.0) -> gpd.GeoDataFrame:
    """A point every `step` metres on every big street in the city. A road drawn as two one-way halves counts once."""
    rows, pts = [], []
    net.chains = chains(net)
    for c, (_, dist, line) in enumerate(net.chains):
        at = np.arange(step / 2, dist[-1], step)
        p = shapely.line_interpolate_point(line, at)
        pts.append(p)
        rows.append(pd.DataFrame({"chain": c, "at": at, "metres": step}))
    s = gpd.GeoDataFrame(pd.concat(rows, ignore_index=True), geometry=np.concatenate(pts), crs=net.e.crs)
    shapely.prepare(net.limits)
    s = s[shapely.contains(net.limits, s.geometry.to_numpy())].reset_index(drop=True)
    big = np.flatnonzero(net.is_big)
    g, name, one = net.e.geometry.to_numpy()[big], net.e.name.fillna("?").to_numpy()[big], net.e.oneway.to_numpy()[big]
    tree = shapely.STRtree(g)
    own = big[tree.nearest(s.geometry.to_numpy())]
    s["name"], s["highway"], s["edge"] = net.e.name.to_numpy()[own], net.e.highway.to_numpy()[own], own
    i, j = tree.query(s.geometry.to_numpy(), predicate="dwithin", distance=45)
    away = _turn(net.b0[own[i]], net.b0[big[j]]) > 120
    twin = (net.e.name.fillna("?").to_numpy()[own[i]] == name[j]) & one[j] & net.e.oneway.to_numpy()[own[i]] & away
    s.loc[np.unique(i[twin]), "metres"] *= 0.5
    return s


# --- 4. The route search ---------------------------------------------------------------------------------------------------
@njit(cache=True)
def _search(u, v, size, b0, b1, quiet, ptr, adj, deg, ok, src, src_cost, dst, dst_cost, limit, cap, turn_cost, dist, pred, node_cost):
    """Cheapest route by street piece, counting turns and metres on busier streets (in 20 steps up to `cap`).

    With no `dst`, fills `node_cost` with the cost to every node instead. Returns (cost, last state); follow `pred` for the route.
    """
    layers, step = LAYERS, max(cap, 1.0) / (LAYERS - 1)
    heap = [(0.0, np.int64(-1))]
    heap.pop()
    touched = [np.int64(0)]
    touched.pop()
    best, last = limit, np.int64(-1)
    goal = {np.int64(-1): 0.0}
    for k in range(len(dst)):
        goal[dst[k]] = dst_cost[k]

    def _push(cost, d, layer, frm):
        s = d * layers + layer
        if cost < dist[s]:
            if dist[s] == np.inf:
                touched.append(s)
            dist[s] = cost
            pred[s] = frm
            heapq.heappush(heap, (cost, s))

    for k in range(len(src)):
        for a in range(ptr[src[k]], ptr[src[k] + 1]):
            e = adj[a]
            if ok[e]:
                used = 0 if quiet[e] else int(round(size[e] / step))
                if used < layers:
                    _push(src_cost[k] + size[e], 2 * e + (0 if u[e] == src[k] else 1), used, np.int64(-2 - src[k]))
    while len(heap):
        cost, s = heapq.heappop(heap)
        if cost > dist[s]:
            continue
        if cost >= best:
            break
        d, layer = s // layers, s % layers
        e, back = d // 2, d % 2
        node = u[e] if back else v[e]
        if len(dst) == 0:
            if cost < node_cost[node]:
                node_cost[node] = cost
        elif node in goal and cost + goal[node] < best:
            best, last = cost + goal[node], s
        heading = b0[e] + 180.0 if back else b1[e]
        for a in range(ptr[node], ptr[node + 1]):
            f = adj[a]
            if f == e or not ok[f]:
                continue
            used = layer if quiet[f] else layer + int(round(size[f] / step))
            if used >= layers:
                continue
            fback = 0 if u[f] == node else 1
            h2 = b1[f] + 180.0 if fback else b0[f]
            bend = abs((h2 - heading + 180.0) % 360.0 - 180.0)
            _push(cost + size[f] + (turn_cost if bend > 45.0 and deg[node] > 2 and size[e] > 20 and size[f] > 20 else 0.0), 2 * f + fback, used, s)
    path = [np.int64(0)]
    path.pop()
    s, start = last, np.int64(-1)
    while s >= 0:
        path.append(s // layers)
        s = pred[s]
        start = -2 - s if s < 0 else start
    for t in touched:
        dist[t] = np.inf
    return best, start, np.array(path[::-1], dtype=np.int64)


def _run(net: Net, ok, src, src_cost, dst, dst_cost, limit, cap, node_cost=None):
    empty = np.empty(0) if node_cost is None else node_cost
    return _search(net.u, net.v, net.len, net.b0, net.b1, net.quiet, net.ptr, net.adj, net.deg, ok, np.asarray(src, np.int64), np.asarray(src_cost, float),
                   np.asarray(dst, np.int64), np.asarray(dst_cost, float), limit, cap, TURN_COST, *net.work, empty)


def _groups(at: np.ndarray, reach: float) -> np.ndarray:
    """Number the runs of points that lie within `reach` of the one before (sorted distances along a route)."""
    return np.r_[0, np.cumsum(np.diff(at) > reach)] if len(at) else np.empty(0, int)


def route_line(net: Net, path: np.ndarray) -> shapely.LineString:
    g = net.e.geometry.to_numpy()
    return shapely.LineString(np.concatenate([shapely.get_coordinates(g[k // 2])[:: -1 if k % 2 else 1] for k in path]))


def route_facts(net: Net, path: np.ndarray, start: int) -> dict:
    """Length, turns, metres on busier streets and big-street crossings of one route (directed pieces).

    A turn is a change of direction over 45 degrees that lasts: junctions within 40 m count together, so a small traffic
    circle, a median or a short offset at a crossing is not a turn.
    """
    e, back = path // 2, path % 2
    nodes = np.r_[start, np.where(back, net.u[e], net.v[e])].astype(np.int64)
    along = np.cumsum(net.len[e])[:-1]
    inner, line, turns = nodes[1:-1], route_line(net, path), 0
    at = along[net.deg[inner] > 2]
    if len(at):
        g = pd.Series(at).groupby(_groups(at, 40)).agg(["first", "last"]).to_numpy()
        xy = lambda x: shapely.get_coordinates(shapely.line_interpolate_point(line, np.clip(x, 0, line.length)))
        i, o = xy(g[:, 0]) - xy(g[:, 0] - 30), xy(g[:, 1] + 30) - xy(g[:, 1])
        turns = int((_turn(np.degrees(np.arctan2(i[:, 1], i[:, 0])), np.degrees(np.arctan2(o[:, 1], o[:, 0]))) > TURN_ANGLE).sum())
    big = net.big_node[inner]
    return {"route_m": net.len[e].sum(), "turns": turns, "busy_m": net.len[e][~net.quiet[e]].sum(), "cross": inner[big], "cross_at": along[big], "edges": e}


def parallel(net: Net, s: gpd.GeoDataFrame, miles: float = 1.0, strip: float = 400.0, ends: str = "door", cap: float | None = None,
             keep: bool = False) -> pd.DataFrame:
    """Best quiet route for the stretch around each sample point.

    ends="door": from the big street back to the big street, so getting to the quiet street and back is counted.
    ends="along": starts and finishes on any quiet street level with the ends, so only the running distance is counted.
    Ends may slide by up to 150 m ("door") or 100 m ("along") to reach a corner; the ratio uses the distance really covered.
    """
    target, cap = miles * MILE, CAP_PER_MILE * miles if cap is None else cap
    ok = np.zeros(len(net.e), np.bool_)
    xy = net.n[["x", "y"]].to_numpy()
    rows = []
    for c, at in zip(s.chain, s["at"]):
        nodes, dist, line = net.chains[c]
        size = min(target, dist[-1])
        row = {"stretch_m": size, "ratio": np.nan}
        rows.append(row)
        if size < target / 2:
            row["ratio"] = -1.0  # the street is too short to test
            continue
        a = float(np.clip(at - size / 2, 0, dist[-1] - size))
        part = substring(line, a, a + size)
        near = net.tree.query(part.buffer(strip, quad_segs=4), predicate="contains")
        near = near[net.usable[near]]
        if ends == "door":
            i, j = (np.flatnonzero((np.abs(dist - x) <= 150) & net.quiet_node[nodes]) for x in (a, a + size))
            src, dst, s_at, d_at = nodes[i], nodes[j], dist[i] - a, dist[j] - a
        else:
            q = near[net.quiet[near]]
            around = np.unique(np.r_[net.u[q], net.v[q]])
            pos = shapely.line_locate_point(part, shapely.points(xy[around]))
            src, dst = around[pos <= 100], around[pos >= size - 100]
            s_at, d_at = pos[pos <= 100], pos[pos >= size - 100]
        if not len(src) or not len(dst) or not len(near):
            continue
        ok[near] = True
        cost, start, path = _run(net, ok, src, np.maximum(s_at, 0), dst, np.maximum(size - d_at, 0), 2.5 * size, cap)
        ok[near] = False
        if not len(path):
            continue
        f = route_facts(net, path, start)
        stop = net.u[path[-1] // 2] if path[-1] % 2 else net.v[path[-1] // 2]
        covered = d_at[dst == stop].max() - s_at[src == start].min()
        row |= {"ratio": f["route_m"] / max(covered, 1.0), "route_m": f["route_m"], "turns": f["turns"], "busy_m": f["busy_m"], "n_cross": len(f["cross"])}
        if keep:
            row |= {"route": f["edges"], "cross": f["cross"], "start": start}
    return pd.DataFrame(rows, index=s.index)


def share(s: pd.DataFrame, r: pd.DataFrame, limit: float) -> float:
    """Share of tested big-street miles whose best quiet route is no more than `limit` times as long."""
    t = r.ratio != -1
    return float(s.metres[t & (r.ratio <= limit)].sum() / s.metres[t].sum())


# --- 5. Why stretches fail ------------------------------------------------------------------------------------------------------
REASONS = ["freeway", "railway", "creek or river", "park, campus or other large site", "must ride the big street", "dead ends or streets that do not meet",
           "no quiet street there"]


class Barriers:
    """Freeways, railways, water and large sites near a missing link."""

    def __init__(self, net: Net, city: str) -> None:
        b = gpd.read_parquet(PARSED / f"{city}_barriers.parquet")
        g = b.geometry.make_valid().to_numpy()
        area, open_air = shapely.get_dimensions(g) == 2, ~b.tunnel.isin(["yes", "culvert", "building_passage", "covered"]).to_numpy()
        e, wide = net.e.geometry.to_numpy(), (b.waterway.eq("river") & ~area & open_air) | (b.natural.eq("water") & area)
        self.sets = {
            "freeway": e[(net.e.cls == FREEWAY) & ~net.e.tunnel.eq("yes")],
            "railway": g[b.railway.notna() & ~area & open_air],
            "creek or river": g[(b.waterway.notna() & ~area & open_air) | wide],
            "wide water": g[wide],
            "park, campus or other large site": g[area & (b[["leisure", "landuse", "amenity", "aeroway"]].notna().any(axis=1)) & (shapely.area(g) > 8000)],
            "must ride the big street": e[np.isin(net.e.cls, [BIG, TERTIARY, LINK, SIDEPATH])],
        }
        self.trees = {k: shapely.STRtree(v) for k, v in self.sets.items()}

    def reason(self, link: shapely.LineString) -> str:
        """What the missing link would have to cross. The hardest barrier wins. Sites count if they cover 40% of the link;
        small creeks count only on links up to 300 m, since almost any longer line in Austin crosses one."""
        size = max(link.length, 1.0)
        for k in ("freeway", "railway", "creek or river" if size <= 300 else "wide water"):
            if len(self.trees[k].query(link, predicate="intersects")):
                return "creek or river" if k == "wide water" else k
        covered = lambda k, d: link.intersection(shapely.union_all(shapely.buffer(self.sets[k][self.trees[k].query(link, predicate="dwithin", distance=d)], d))).length / size
        if covered(REASONS[3], 0) > 0.4:
            return REASONS[3]
        if covered(REASONS[4], 12) > 0.6:
            return REASONS[4]
        return REASONS[5] if size <= 300 else REASONS[6]


def _chain_of_links(xy: np.ndarray, part_of: np.ndarray, starts: np.ndarray, stops: np.ndarray) -> list[shapely.LineString]:
    """Fewest metres of new link that join any start to any stop, hopping between unconnected parts of the quiet network."""
    n = part_of.max() + 1
    d = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    order = np.argsort(part_of, kind="stable")
    first = np.r_[0, np.cumsum(np.bincount(part_of, minlength=n))[:-1]]
    w = np.minimum.reduceat(np.minimum.reduceat(d[np.ix_(order, order)], first, axis=0), first, axis=1)
    cost, prev, todo = np.full(n, np.inf), np.full(n, -1), np.ones(n, bool)
    cost[part_of[starts]] = 0
    goal = np.unique(part_of[stops])
    while True:
        k = int(np.argmin(np.where(todo, cost, np.inf)))
        todo[k] = False
        if k in goal:
            break
        better = todo & (cost[k] + w[k] < cost)
        cost[better], prev[better] = cost[k] + w[k][better], k
    links = []
    while prev[k] >= 0:
        a, b = np.flatnonzero(part_of == prev[k]), np.flatnonzero(part_of == k)
        i, j = np.unravel_index(np.argmin(d[np.ix_(a, b)]), (len(a), len(b)))
        links.append(shapely.LineString([xy[a[i]], xy[b[j]]]))
        k = prev[k]
    return links


def why(net: Net, bar: Barriers, s: gpd.GeoDataFrame, miles: float = 1.0, strip: float = 400.0, limit: float = 1.25, cap: float | None = None) -> gpd.GeoDataFrame:
    """What it would take to fix each failed stretch, and what is in the way.

    First, the shortest single link that brings the quiet route within `limit` (up to 800 m). If there is none, the chain of
    links with the fewest new metres. The reason is what the longest link would have to cross; `all_reasons` lists every link's.
    """
    target, xy = miles * MILE, net.n[["x", "y"]].to_numpy()
    cap = (CAP_PER_MILE * miles if cap is None else cap) / 2  # half for each side of the missing link
    ok, geoms, scratch = np.zeros(len(net.e), np.bool_), net.e.geometry.to_numpy(), np.full(len(net.n), -1)
    rows, links = [], []
    for c, at in zip(s.chain, s["at"]):
        _, dist, line = net.chains[c]
        size = min(target, dist[-1])
        a = float(np.clip(at - size / 2, 0, dist[-1] - size))
        part = substring(line, a, a + size)
        near = net.tree.query(part.buffer(strip, quad_segs=4), predicate="contains")
        near = near[net.usable[near]]
        q = near[net.quiet[near]]
        around = np.unique(np.r_[net.u[q], net.v[q]])
        pos = shapely.line_locate_point(part, shapely.points(xy[around]))
        ends = shapely.get_coordinates(shapely.line_interpolate_point(part, [0, size]))
        k = np.maximum(np.ceil(net.len[q] / 40).astype(int), 1) + 1  # points every 40 m or less on each quiet piece
        edge = np.repeat(q, k)
        t = (np.arange(len(edge)) - np.repeat(np.cumsum(k) - k, k)) / np.repeat(k - 1, k) * net.len[edge]
        p = np.vstack([shapely.get_coordinates(shapely.line_interpolate_point(geoms[edge], t)).reshape(-1, 2), ends])
        reach = []
        ok[near] = True
        for side, (pick, offset) in enumerate(((pos <= 100, pos), (pos >= size - 100, size - pos))):
            cost = np.full(len(net.n), np.inf)
            if pick.any():
                _search(net.u, net.v, net.len, net.b0, net.b1, net.quiet, net.ptr, net.adj, net.deg, ok, around[pick], offset[pick], np.empty(0, np.int64),
                        np.empty(0), limit * size, cap, 0.0, *net.work, cost)
                cost[around[pick]] = np.minimum(cost[around[pick]], offset[pick])
            at_points = np.minimum(cost[net.u[edge]] + t, cost[net.v[edge]] + net.len[edge] - t)
            reach.append(np.r_[at_points, [0.0, np.inf] if side == 0 else [np.inf, 0.0]])  # a link may also start on the big street itself
        ok[near] = False
        (i,), (j,) = (np.nonzero(x < np.inf) for x in reach)
        gap = np.hypot(p[i, None, 0] - p[None, j, 0], p[i, None, 1] - p[None, j, 1])
        gap[reach[0][i][:, None] + reach[1][j][None, :] + gap > limit * size] = np.inf
        x, y = np.unravel_index(np.argmin(gap), gap.shape)
        if gap[x, y] < 1:
            rows.append({"gap_m": 0.0, "breaks": 0, "reason": "near miss"})
            links.append(None)
        elif gap[x, y] < 800:
            links.append(shapely.LineString([p[i[x]], p[j[y]]]))
            found = bar.reason(links[-1])
            rows.append({"gap_m": gap[x, y], "breaks": 1, "longest_m": gap[x, y], "new_m": gap[x, y], "reason": found, "all_reasons": found})
        else:
            m = len(around)
            scratch[around] = np.arange(m)
            _, label = connected_components(coo_matrix((np.ones(len(q)), (scratch[net.u[q]], scratch[net.v[q]])), shape=(m, m)), directed=False)
            thin = np.r_[xy[around], p[:-2][(t > 0) & (t < net.len[edge])][::2], ends]
            of = np.r_[label, label[scratch[net.u[edge[(t > 0) & (t < net.len[edge])][::2]]]], label.max(initial=-1) + np.array([1, 2])]
            place = np.r_[pos, shapely.line_locate_point(part, shapely.points(thin[m:]))]
            chain = _chain_of_links(thin, of, np.flatnonzero(place <= 100), np.flatnonzero(place >= size - 100))
            chain = sorted(chain, key=lambda x: -x.length)
            found = [bar.reason(x) for x in chain] or ["winding"]
            links.append(shapely.MultiLineString(chain) if chain else None)
            rows.append({"gap_m": np.inf, "breaks": len(chain), "longest_m": chain[0].length if chain else 0.0, "new_m": sum(x.length for x in chain),
                         "reason": found[0], "all_reasons": "; ".join(sorted(set(found), key=found.index))})
    return gpd.GeoDataFrame(rows, index=s.index, geometry=links, crs=net.e.crs)


# --- 6. Extra facts about each sample point ------------------------------------------------------------------------------------------
def _chord(net: Net, k: np.ndarray) -> np.ndarray:
    x, y = net.n.x.to_numpy(), net.n.y.to_numpy()
    return np.degrees(np.arctan2(y[net.v[k]] - y[net.u[k]], x[net.v[k]] - x[net.u[k]]))


def _same_way(a: np.ndarray, b: np.ndarray, tolerance: float) -> np.ndarray:
    d = _turn(a, b)
    return np.minimum(d, 180 - d) < tolerance


def describe(net: Net, s: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Geometry only, no routing: is there any quiet street running the same way within 400 m? Is this a freeway frontage road?"""
    p, edge = s.geometry.to_numpy(), s.edge.to_numpy()
    way = _chord(net, edge)
    dx, dy = -np.sin(np.radians(way)) * 400, np.cos(np.radians(way)) * 400
    x, y = shapely.get_x(p), shapely.get_y(p)
    across = shapely.linestrings(np.stack([np.c_[x - dx, y - dy], np.c_[x + dx, y + dy]], axis=1))
    i, j = net.tree.query(across, predicate="intersects")
    hit = (net.e.cls.to_numpy()[j] == QUIET) & _same_way(way[i], _chord(net, j), 25)
    s["parallel_piece"] = np.isin(np.arange(len(s)), i[hit])
    i, j = net.tree.query(p, predicate="dwithin", distance=120)
    hit = (net.e.cls.to_numpy()[j] == FREEWAY) & (net.len[j] > 60) & _same_way(way[i], _chord(net, j), 25)
    s["frontage"] = np.isin(np.arange(len(s)), i[hit])
    return s


def grid_facts(net: Net) -> dict:
    """How grid-like the streets are: share of junctions with four or more arms, and of dead ends, paths left out."""
    street = np.isin(net.e.cls, [QUIET, TERTIARY, BIG, LINK])
    arms = np.bincount(np.r_[net.u[street], net.v[street]], minlength=len(net.n))
    inside = shapely.contains_xy(net.limits, net.n.x, net.n.y)
    n1, n3, n4 = ((arms[inside] == 1).sum(), (arms[inside] == 3).sum(), (arms[inside] >= 4).sum())
    centre = shapely.contains(net.limits, shapely.line_interpolate_point(net.e.geometry.to_numpy(), 0.5, normalized=True))
    km = lambda c: net.len[centre & (net.e.cls == c)].sum() / 1000
    area = net.limits.area / 1e6
    return {"area_km2": area, "four_way_share": n4 / (n1 + n3 + n4), "dead_end_share": n1 / (n1 + n3 + n4),
            "quiet_km_per_km2": km(QUIET) / area, "big_km_per_km2": km(BIG) / area, "tertiary_km_per_km2": km(TERTIARY) / area}


# --- 7. Crossings and signals -------------------------------------------------------------------------------------------------------------
class Signals:
    def __init__(self, net: Net, city: str) -> None:
        n = pd.read_parquet(PARSED / f"{city}_nodes.parquet")
        xy = gpd.points_from_xy(n.lon, n.lat, crs=4326).to_crs(CRS[city])
        self.points = n.assign(x=xy.x, y=xy.y)
        lit = n.highway.eq("traffic_signals") | n.crossing.eq("traffic_signals") | n["crossing:signals"].eq("yes")
        marked = lit | n.crossing.isin(["marked", "zebra", "uncontrolled"]) | n.flashing_lights.isin(["yes", "button"])
        self.lit, self.marked = (cKDTree(self.points.loc[m, ["x", "y"]]) for m in (lit, marked))

    def at(self, xy: np.ndarray, reach: float = 25.0) -> np.ndarray:
        return self.lit.query(xy)[0] <= reach


def quiet_crossings(net: Net) -> pd.DataFrame:
    """Every place in the city where a quiet street runs straight across a big street. A divided road counts once."""
    q = np.flatnonzero(net.e.cls.to_numpy() == QUIET)
    arm = pd.DataFrame({"node": np.r_[net.u[q], net.v[q]], "dir": np.r_[net.b0[q], net.b1[q] + 180]})
    arm = arm[net.big_node[arm.node]]
    pair = arm.merge(arm, on="node")
    nodes = np.unique(pair.node[_turn(pair.dir_x, pair.dir_y) > 140])
    xy = net.n.loc[nodes, ["x", "y"]].to_numpy()
    inside = shapely.contains_xy(net.limits, xy)
    nodes, xy = nodes[inside], xy[inside]
    a, b = cKDTree(xy).query_pairs(45, output_type="ndarray").T
    _, group = connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(len(xy), len(xy))), directed=False)
    return pd.DataFrame({"node": nodes, "x": xy[:, 0], "y": xy[:, 1], "crossing": group})


def signal_share(c: pd.DataFrame, lit: np.ndarray) -> tuple[int, float]:
    g = pd.Series(lit).groupby(c.crossing.to_numpy()).any()
    return len(g), float(g.mean())


# --- 8. Anatomy of the signed bikeways -------------------------------------------------------------------------------------------------------
def bikeways(city: str) -> pd.DataFrame:
    """Signed local bike routes in OSM. In Vancouver only the City's own; planned routes are left out."""
    r = pd.read_parquet(PARSED / f"{city}_relations.parquet")
    r = r[(r.type == "route") & (r.network == "lcn") & ~r.state.isin(["proposed"])]
    if city == "Vancouver":
        r = r[r.cycle_network.eq("CA:BC:Vancouver") | r.cycle_network.isna()]
    ways = r.members.map(lambda m: [ref for kind, ref, _ in json.loads(m) if kind == "w"])
    return r.assign(ways=ways)[["rel", "name", "ways"]]


def main_path(net: Net, on: np.ndarray) -> tuple[np.ndarray, int]:
    """The longest end-to-end run of a signed route (directed pieces). Small breaks in the OSM route are bridged by nearby streets."""
    box = shapely.union_all(net.e.geometry.to_numpy()[on]).buffer(60)
    near = net.tree.query(box, predicate="contains")
    near = near[(net.e.cls.to_numpy()[near] != FREEWAY)]
    near = np.unique(np.r_[near, on])
    cost = net.len[near] * np.where(np.isin(near, on), 1.0, 8.0) + 0.01
    ids, inv = np.unique(np.r_[net.u[near], net.v[near]], return_inverse=True)
    a, b = inv[: len(near)], inv[len(near):]
    order = np.argsort(-cost)  # keep the cheapest of parallel pieces: later entries overwrite earlier ones
    pick = {}
    for k in order:
        pick[a[k], b[k]] = pick[b[k], a[k]] = k
    ij = np.array(list(pick))
    g = csr_matrix((cost[list(pick.values())], ij.T), shape=(len(ids), len(ids)))
    mine = np.unique(np.r_[inv[np.flatnonzero(np.isin(near, on))], inv[len(near) + np.flatnonzero(np.isin(near, on))]])
    best = None
    for seed in mine[:: max(len(mine) // 5, 1)]:  # try a few starting points in case the route is in separate parts
        d = dijkstra(g, indices=seed)
        far = mine[np.argmax(np.where(np.isfinite(d[mine]), d[mine], -1))]
        d, prev = dijkstra(g, indices=far, return_predecessors=True)
        end = mine[np.argmax(np.where(np.isfinite(d[mine]), d[mine], -1))]
        if best is None or d[end] > best[0]:
            best = d[end], far, end, prev
    _, far, k, prev = best
    path = []
    while k != far:
        e = near[pick[prev[k], k]]
        path.append(2 * e + (0 if net.u[e] == ids[prev[k]] else 1))
        k = prev[k]
    return np.array(path[::-1], dtype=np.int64), int(ids[far])


def filters_on(net: Net, sig: Signals, e: np.ndarray, line: shapely.LineString, starts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where along a route cars cannot follow: posts, planters and gates; short car-free pieces; one-way except bikes."""
    w = net.e.iloc[e]
    no_car = w.highway.isin(["cycleway", "path", "footway", "pedestrian"]) | w.motor_vehicle.isin(["no", "private"]) | w.vehicle.isin(["no"]) | w.access.eq("no")
    sides = w[["cycleway", "cycleway:left", "cycleway:right", "cycleway:both"]].fillna("").agg(" ".join, axis=1)
    contra = w.oneway.to_numpy() & (w["oneway:bicycle"].eq("no") | sides.str.contains("opposite")).to_numpy() & ~no_car.to_numpy()
    size, no_car = net.len[e], no_car.to_numpy()
    run = np.r_[0, np.cumsum(np.diff(no_car.astype(int)) != 0)]
    long_run = pd.Series(size).groupby(run).transform("sum").to_numpy() > 150
    at = [starts[no_car & ~long_run]]
    b = sig.points[sig.points.barrier.isin(["bollard", "planter", "kerb", "block", "cycle_barrier", "gate", "swing_gate", "lift_gate", "jersey_barrier", "bus_trap", "yes"])]
    p = shapely.points(b[["x", "y"]].to_numpy())
    p = p[shapely.dwithin(p, line, 1.0)]
    at.append(shapely.line_locate_point(line, p))
    at.append(starts[contra & ~np.r_[False, contra[:-1]]])
    return np.sort(np.concatenate(at)), no_car & long_run


def anatomy(net: Net, city: str, sig: Signals) -> gpd.GeoDataFrame:
    """One row per signed bikeway that is mostly on quiet streets and at least half a mile long inside the city."""
    inside = shapely.contains(net.limits, shapely.line_interpolate_point(net.e.geometry.to_numpy(), 0.5, normalized=True))
    rows, lines = [], []
    cls, way = net.e.cls.to_numpy(), net.e.way_id.to_numpy()
    bans = pd.read_parquet(PARSED / f"{city}_relations.parquet")
    bans = bans[(bans.type == "restriction") & bans["except"].fillna("").str.contains("bicycle")]
    ban_nodes = {ref for m in bans.members for kind, ref, role in json.loads(m) if role == "via" and kind == "n"}
    has_ban = net.n.osm.isin(ban_nodes).to_numpy()
    tert = np.bincount(np.r_[net.u, net.v], np.tile(cls == TERTIARY, 2), minlength=len(net.n)) > 0
    for r in bikeways(city).itertuples():
        on = np.flatnonzero(np.isin(way, r.ways) & inside)
        if net.len[on].sum() < MILE / 2:
            continue
        path, start = main_path(net, on)
        f = route_facts(net, path, start)
        e, miles = f["edges"], f["route_m"] / MILE
        line = route_line(net, path)
        mix = {k: net.len[e][np.isin(cls[e], c)].sum() / f["route_m"] for k, c in
               {"quiet": [QUIET], "path": [PATH, FOOTWAY, SIDEPATH], "tertiary": [TERTIARY], "big": [BIG, LINK]}.items()}
        starts = np.r_[0, np.cumsum(net.len[e])[:-1]]
        stops, off_street = filters_on(net, sig, e, line, starts)
        nodes = np.r_[start, np.where(path % 2, net.u[e], net.v[e])].astype(np.int64)
        near_big = net.big_node[nodes] & ~np.r_[False, cls[e] == BIG] | net.big_node[nodes] & ~np.r_[cls[e] == BIG, False]
        at = np.r_[starts, f["route_m"]]
        inner = np.arange(1, len(nodes) - 1)
        cross, xy = {}, net.n.loc[nodes, ["x", "y"]].to_numpy()
        for kind, flag in (("big", near_big), ("tertiary", tert[nodes] & ~net.big_node[nodes])):
            k = inner[flag[inner]]
            g = _groups(at[k], 60)
            cross[kind] = pd.DataFrame({"g": g, "lit": sig.at(xy[k]) if len(k) else [], "marked": sig.marked.query(xy[k])[0] <= 25 if len(k) else []}).groupby("g").any()
        w1 = np.arange(0, max(f["route_m"] - MILE, 0) + 1, 100)
        p, q = shapely.line_interpolate_point(line, w1), shapely.line_interpolate_point(line, np.minimum(w1 + MILE, f["route_m"]))
        rows.append({"city": city, "rel": r.rel, "name": r.name, "miles": miles, **{f"share_{k}": v for k, v in mix.items()},
                     "directness": f["route_m"] / max(shapely.distance(shapely.Point(line.coords[0]), shapely.Point(line.coords[-1])), 1.0),
                     "directness_1mi": float(np.median(np.minimum(MILE, f["route_m"]) / np.maximum(shapely.distance(p, q), 1.0))),
                     "turns": f["turns"], "cross_big": len(cross["big"]), "cross_big_signal": int(cross["big"].lit.sum()), "cross_big_marked": int(cross["big"].marked.sum()),
                     "cross_tertiary": len(cross["tertiary"]), "cross_tertiary_signal": int(cross["tertiary"].lit.sum()),
                     "filters": len(np.unique(_groups(stops, 40))), "bike_exempt_turn_bans": int(has_ban[nodes].sum()), "street_miles": net.len[e][~off_street].sum() / MILE})
        lines.append(line)
    g = gpd.GeoDataFrame(rows, geometry=lines, crs=net.e.crs)
    g = g[(g.miles >= 0.5) & (g.share_quiet >= 0.5) & (g.share_big <= 0.2)].sort_values("miles", ascending=False).reset_index(drop=True)
    keep: list[int] = []  # some routes share a street under two names: keep the longer one
    for k, line in enumerate(g.geometry):
        if not keep or line.intersection(shapely.union_all(g.geometry[keep].to_numpy()).buffer(15)).length < 0.5 * line.length:
            keep.append(k)
    g = g.loc[keep].reset_index(drop=True)
    big = np.flatnonzero(net.is_big)
    big_tree = shapely.STRtree(net.e.geometry.to_numpy()[big])
    to_big, to_next = [], []
    for k, line in enumerate(g.geometry):
        at = np.arange(50, line.length, 100)
        p, q = shapely.line_interpolate_point(line, at), shapely.line_interpolate_point(line, np.minimum(at + 20, line.length))
        way_k = np.degrees(np.arctan2(shapely.get_y(q) - shapely.get_y(p), shapely.get_x(q) - shapely.get_x(p)))
        i, j = big_tree.query(p, predicate="dwithin", distance=1500)
        same = _same_way(way_k[i], _chord(net, big[j]), 25)
        d = pd.Series(shapely.distance(p[i[same]], net.e.geometry.to_numpy()[big[j[same]]])).groupby(i[same]).min()
        to_big.append(d.median())
        side = np.radians(way_k)[:, None]
        reach = np.stack([np.c_[shapely.get_x(p) - 3000 * np.sin(side[:, 0]) * z, shapely.get_y(p) + 3000 * np.cos(side[:, 0]) * z] for z in (-1, 1)], axis=1)
        ray, best = shapely.linestrings(reach), np.full(len(p), np.nan)
        for m, other in enumerate(g.geometry):
            if m == k:
                continue
            hit = shapely.intersection(ray, other)
            for h in np.flatnonzero(~shapely.is_empty(hit)):
                for z in shapely.get_parts(shapely.points(shapely.get_coordinates(hit[h]))):
                    d0 = z.distance(p[h])
                    s0 = other.project(z)
                    c = shapely.get_coordinates([other.interpolate(max(s0 - 15, 0)), other.interpolate(s0 + 15)])
                    if d0 > 40 and _same_way(way_k[h], np.degrees(np.arctan2(*(c[1] - c[0])[::-1])), 25):
                        best[h] = np.nanmin([best[h], d0])
        to_next.append(np.nanmedian(best) if np.isfinite(best).any() else np.nan)
    return g.assign(to_big_m=to_big, to_next_greenway_m=to_next)


# --- 9. Tables -----------------------------------------------------------------------------------------------------------------------------------
TESTS = {  # name -> (rule options, cap in metres per mile)
    "main rules": (set(), None), "no metre on a busier street": (set(), 0.0), "up to 200 m on busier streets": (set(), 200.0), "up to 500 m on busier streets": (set(), 500.0),
    "tertiary streets count as quiet": ({"tertiary quiet"}, None), "all tertiary streets count as big": ({"tertiary big"}, None),
    "no tertiary street counts as big": ({"no tertiary"}, None), "streets only, no paths": ({"streets only"}, None),
    "every mapped footpath allowed": ({"all footways"}, None), "residential streets only": ({"residential only"}, None)}


def city_classes() -> Net:
    """Austin again, with the City's own street levels in place of the OSM class: level 1 quiet, 2 collector, 3-4 big."""
    d = gpd.read_parquet(PROJECT_ROOT / "data" / "outputs" / "prioritization" / "austin_master_edges_with_moped.parquet")
    d = d[d.highway != "service"].reset_index(drop=True)
    blank = pd.Series(None, index=d.index, dtype=object)
    e = classify(d.assign(motorroad=blank, crossing=blank))
    e = gpd.GeoDataFrame(e[["highway", "name", "oneway", "tertiary", "cls"]], geometry=d.geometry[e.index], crs=d.crs).assign(level=d.asmp_street_level, a=d.u, b=d.v)
    road = e.cls.isin([QUIET, TERTIARY, BIG]) & e.level.notna()
    e.loc[road, "cls"] = e.level[road].map({1: QUIET, 2: TERTIARY, 3: BIG, 4: BIG, 5: FREEWAY}).astype(int)
    e = e.reset_index(drop=True)
    ids, inv = np.unique(np.r_[e.a, e.b], return_inverse=True)
    ends = np.vstack([shapely.get_coordinates(shapely.get_point(e.geometry.to_numpy(), k)) for k in (0, -1)])
    xy = np.empty((len(ids), 2))
    xy[inv] = ends
    e["u"], e["v"] = inv[: len(e)], inv[len(e):]
    return Net(e, pd.DataFrame({"osm": ids, "x": xy[:, 0], "y": xy[:, 1]}), boundary("Austin"))


def summary(s: pd.DataFrame, r: pd.DataFrame, **labels) -> dict:
    good = r.ratio.between(0, 1.25)
    return labels | {"miles_tested": s.metres[r.ratio != -1].sum() / MILE, "too_short_share": s.metres[r.ratio == -1].sum() / s.metres.sum(),
                     **{f"within_{x}": share(s, r, x) for x in (1.1, 1.25, 1.4)}, "turns_per_mile": (r.turns[good].sum() / r.route_m[good].sum() * MILE) if good.any() else np.nan}


def hexagons(area: shapely.Geometry, crs, width: float = 2000.0) -> gpd.GeoDataFrame:
    x0, y0, x1, y1 = area.bounds
    r, corner = width / np.sqrt(3), np.radians(np.arange(30, 390, 60))
    cells = [shapely.Polygon(np.c_[cx + r * np.cos(corner), cy + r * np.sin(corner)])
             for row, cy in enumerate(np.arange(y0, y1 + width, 1.5 * r)) for cx in np.arange(x0 - (row % 2) * width / 2, x1 + width, width)]
    h = gpd.GeoDataFrame(geometry=cells, crs=crs)
    return h[h.intersects(area)].reset_index(drop=True)


def by_area(s: pd.DataFrame, label: pd.Series, kind: str) -> pd.DataFrame:
    """Pass shares and reasons for failing, by area."""
    t = s[s.tested].assign(area=label)
    out = []
    for name, d in t.groupby("area"):
        m, bad = d.metres, ~(d.along_1mi <= 1.25)
        out.append({"kind": kind, "area": name, "big_street_miles": m.sum() / MILE, **{f"along_{x}": m[d.along_1mi <= x].sum() / m.sum() for x in (1.1, 1.25, 1.4)},
                    **{f"door_{x}": m[d.door_1mi <= x].sum() / m.sum() for x in (1.1, 1.25, 1.4)}, "along_2mi_1.25": m[d.along_2mi.between(0, 1.25)].sum() / m[d.along_2mi != -1].sum(),
                    "parallel_piece": m[d.parallel_piece].sum() / m.sum(), "fails_one_link_300m": m[bad & (d.gap_m <= 300)].sum() / max(m[bad].sum(), 1),
                    "pass_if_links_300m": m[~bad | (d.gap_m <= 300)].sum() / m.sum(), **{f"fail: {k}": m[bad & (d.reason == k)].sum() / max(m[bad].sum(), 1) for k in [*REASONS, "near miss"]}})
    return pd.DataFrame(out)


def run_city(city: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    net = load(city)
    s = describe(net, samples(net))
    table = []
    for ends in ("along", "door"):
        for miles in (1, 2):
            r = parallel(net, s, miles, 400, ends, keep=(ends, miles) == ("along", 1))
            s[f"{ends}_{miles}mi"], s[f"{ends}_{miles}mi_turns"] = r.ratio.round(4), r.turns
            table.append(summary(s, r, city=city, test="main rules", ends=ends, miles=miles, strip_m=400))
            if "route" in r:
                main = r
    for miles, strip in ((1, 200), (1, 800), (0.5, 400)):
        for ends in ("along", "door"):
            q = s.iloc[::4]
            table.append(summary(q, parallel(net, q, miles, strip, ends), city=city, test="main rules", ends=ends, miles=miles, strip_m=strip))
    s["tested"] = s.along_1mi != -1
    bad = s[s.tested & ~(s.along_1mi <= 1.25)]
    w = why(net, Barriers(net, city), bad)
    s = s.join(w.drop(columns="geometry"))
    s["result"] = np.where(~s.tested, "too short to test", np.where(s.along_1mi <= 1.25, "quiet route", "no quiet route"))
    place = gpd.GeoDataFrame(s.drop(columns=["edge"]), geometry=[substring(net.chains[c][2], max(a - 50, 0), a + 50) for c, a in zip(s.chain, s["at"])], crs=s.crs)
    place.drop(columns=["chain", "at"]).to_parquet(OUT / f"{city.lower()}_stretches.parquet")
    w.dropna(subset="geometry").join(s[["name", "metres"]]).to_parquet(OUT / f"{city.lower()}_missing_links.parquet")
    good = main.ratio.between(0, 1.25)
    used = np.unique(np.concatenate(main.route[good].to_list()))
    net.e.iloc[used][["name", "highway", "geometry"]].to_parquet(OUT / f"{city.lower()}_quiet_routes.parquet")

    # breakdowns
    parts = [by_area(s, pd.Series("whole city", s.index), "city"), by_area(s, s.frontage.map({True: "freeway frontage road", False: "other big street"}), "road type")]
    hexes = hexagons(net.limits, net.e.crs)
    centre = gpd.GeoDataFrame(geometry=s.geometry, crs=s.crs)
    cell = gpd.sjoin(centre, hexes, predicate="within").index_right.groupby(level=0).first().reindex(s.index)
    h = by_area(s, cell, "hexagon")
    hexes.join(h.set_index("area").drop(columns="kind"), how="inner").to_parquet(OUT / f"{city.lower()}_hexagons.parquet")
    if city == "Austin":
        tag = lambda g, col: gpd.sjoin(centre, g[[col, "geometry"]].to_crs(s.crs), predicate="within")[col].groupby(level=0).min().reindex(s.index)
        year = tag(gpd.read_parquet(SRC / "austin_annexations.parquet"), "year")
        s["era"] = pd.cut(year, [0, 1946, 1951, 1969, 1989, 2100], labels=["1 in the city by 1946", "2 joined 1946-1951", "3 joined 1952-1969", "4 joined 1970-1989", "5 joined since 1990"]).astype(object)
        s["old_city"] = np.where(year <= 1951, "inside the 1951 limits", "outside the 1951 limits")
        s["district"] = tag(gpd.read_parquet(RAW / "coa" / "council_districts.parquet").assign(d=lambda x: x.COUNCIL_DISTRICT.astype(int)), "d")
        s["neighborhood"] = tag(gpd.read_file(SRC / "austin_neighborhoods.geojson"), "NEIGHNAME")
        parts += [by_area(s, s[k], k) for k in ("old_city", "era", "district", "neighborhood")]
        parts.append(by_area(s[~s.frontage], s.old_city[~s.frontage], "old_city, no frontage roads"))
        place.drop(columns=["chain", "at"]).join(s[["era", "old_city", "district", "neighborhood"]]).to_parquet(OUT / "austin_stretches.parquet")
    pd.concat(parts).assign(city=city).round(4).to_csv(OUT / f"areas_{city.lower()}.csv", index=False)

    # crossings: signals where quiet streets cross big streets, everywhere and on the quiet routes just found
    sig, rows = Signals(net, city), []
    c = quiet_crossings(net)
    xy = c[["x", "y"]].to_numpy()
    on_route = np.isin(c.crossing, c.crossing[np.isin(c.node, np.concatenate(main.cross[good].to_list()))])
    tag_in = {"all": np.ones(len(c), bool), "on the quiet routes found": on_route}
    if city == "Austin":
        lights = gpd.read_parquet(RAW / "coa" / "signals.parquet").to_crs(s.crs)
        lights = lights[lights.SIGNAL_STATUS == "TURNED_ON"]
        ann = gpd.read_parquet(SRC / "austin_annexations.parquet").to_crs(s.crs)
        old = shapely.contains_xy(ann[ann.year <= 1951].union_all(), xy)
        tag_in |= {"inside the 1951 limits": old, "on the quiet routes found, inside the 1951 limits": old & on_route}
        own = cKDTree(shapely.get_coordinates(lights.geometry.to_numpy())).query(xy)[0] <= 40
        both = pd.DataFrame({"osm": sig.at(xy), "city": own}).groupby(c.crossing.to_numpy()).any()
        rows.append({"city": city, "where": "check: City signal records within 40 m", "crossings": len(both), "signal_share": both.city.mean(), "agree": (both.osm == both.city).mean()})
    for k, m in tag_in.items():
        n, x = signal_share(c[m], sig.at(xy[m]))
        rows.append({"city": city, "where": k, "crossings": n, "signal_share": x})
    pd.DataFrame(rows).to_csv(OUT / f"crossings_{city.lower()}.csv", index=False)

    # the same routes under other rules, on every sixth sample point
    tests = [(name, net, *v) for name, v in TESTS.items()] + ([("City street levels, not OSM classes", city_classes(), set(), None)] if city == "Austin" else [])
    for name, other, options, cap in tests:
        other.use(options)
        q = describe(other, samples(other)).iloc[::6]
        r = parallel(other, q, 1, 400, "along", cap=cap)
        table.append(summary(q, r, city=city, test=name, ends="along", miles=1, strip_m=400))
        if city == "Austin":
            old = ann[ann.year <= 1951].union_all()
            m = shapely.contains(old, q.geometry.to_numpy())
            table.append(summary(q[m], r[m], city="Austin, 1951 limits", test=name, ends="along", miles=1, strip_m=400))
    pd.DataFrame(table).round(4).to_csv(OUT / f"parallel_{city.lower()}.csv", index=False)


def run_fixes(city: str) -> None:
    """How far a few tools would go: calm the collectors, allow a short protected stretch on a busier street, add one short link."""
    net, rows = load(city), []
    base = samples(net).iloc[::6]
    areas = {city: np.ones(len(base), bool)}
    if city == "Austin":
        ann = gpd.read_parquet(SRC / "austin_annexations.parquet").to_crs(base.crs)
        areas["Austin, 1951 limits"] = shapely.contains(ann[ann.year <= 1951].union_all(), base.geometry.to_numpy())
    bar = Barriers(net, city)
    for calm in (False, True):
        for cap in (100.0, 500.0):
            net.use(set())
            if calm:  # small tertiary streets become quiet; the big streets being tested stay the same
                net.quiet = net.quiet | (net.e.cls == TERTIARY).to_numpy()
                net.quiet_node = np.bincount(np.r_[net.u, net.v], np.tile(net.quiet, 2), minlength=len(net.n)) > 0
            r = parallel(net, base, 1, 400, "along", cap=cap)
            bad = base[(r.ratio != -1) & ~(r.ratio <= 1.25)]
            gap = why(net, bar, bad, cap=cap).gap_m.reindex(base.index)
            for name, m in areas.items():
                t = m & (r.ratio != -1).to_numpy()
                got = lambda ok: base.metres[t & ok].sum() / base.metres[t].sum()
                ok = (r.ratio <= 1.25).to_numpy()
                rows.append({"area": name, "collectors_calmed": calm, "busier_street_m_per_mile": cap, "within_1.25": got(ok),
                             **{f"plus_one_link_{x}m": got(ok | (gap <= x).to_numpy()) for x in (100, 200, 300)}})
    pd.DataFrame(rows).round(4).to_csv(OUT / f"fixes_{city.lower()}.csv", index=False)


def run_anatomy(city: str) -> None:
    net = load(city)
    sig = Signals(net, city)
    g = anatomy(net, city, sig)
    g.to_parquet(OUT / f"greenways_{city.lower()}.parquet")
    g.drop(columns="geometry").round(3).to_csv(OUT / f"greenways_{city.lower()}.csv", index=False)
    s, m, on = samples(net), g.miles, g.street_miles
    beside = {}
    for reach in (400, 800):  # share of big-street miles with a signed greenway running the same way nearby
        parts = np.concatenate([[shapely.LineString(p) for p in zip(shapely.get_coordinates(x)[:-1], shapely.get_coordinates(x)[1:])] for x in shapely.segmentize(g.geometry.to_numpy(), 100)])
        c = shapely.get_coordinates(parts).reshape(-1, 4)
        i, j = shapely.STRtree(parts).query(s.geometry.to_numpy(), predicate="dwithin", distance=reach)
        ok = _same_way(_chord(net, s.edge.to_numpy()[i]), np.degrees(np.arctan2(c[j, 3] - c[j, 1], c[j, 2] - c[j, 0])), 25)
        beside[f"big_street_share_with_greenway_{reach}m"] = s.metres[np.isin(np.arange(len(s)), i[ok])].sum() / s.metres.sum()
    q = lambda col: {f"{col}_median": g[col].median(), f"{col}_p25": g[col].quantile(0.25), f"{col}_p75": g[col].quantile(0.75)}
    row = {"city": city, "routes": len(g), "route_miles": m.sum(), "miles_per_sq_mile": m.sum() / (net.limits.area / MILE**2), **q("miles"), **q("directness"), **q("directness_1mi"),
           "turns_per_mile": g.turns.sum() / m.sum(), "big_crossings_per_mile": g.cross_big.sum() / m.sum(), "big_crossings": g.cross_big.sum(), "big_crossings_with_signal": g.cross_big_signal.sum() / g.cross_big.sum(),
           "big_crossings_signal_or_marked": g.cross_big_marked.sum() / g.cross_big.sum(), "routes_with_every_big_crossing_signalled": (g.cross_big_signal == g.cross_big)[g.cross_big > 0].mean(),
           "tertiary_crossings_per_mile": g.cross_tertiary.sum() / m.sum(), "tertiary_crossings_with_signal": g.cross_tertiary_signal.sum() / g.cross_tertiary.sum(),
           "car_filters_per_mile": g.filters.sum() / on.sum(), **q("to_big_m"), **q("to_next_greenway_m"),
           **{f"share_{k}": (g[f"share_{k}"] * m).sum() / m.sum() for k in ("quiet", "path", "tertiary", "big")}, **beside, **grid_facts(net)}
    pd.Series(row).to_frame("value").rename_axis("measure").reset_index().assign(city=city).to_csv(OUT / f"anatomy_{city.lower()}.csv", index=False)


def combine() -> None:
    """One table per topic for all the cities finished so far."""
    for kind in ("parallel", "areas", "crossings", "fixes", "anatomy"):
        files = [f for c in CRS if (f := OUT / f"{kind}_{c.lower()}.csv").exists()]
        if files:
            d = pd.concat([pd.read_csv(f) for f in files])
            if kind == "anatomy":
                d = d[d.measure != "city"].pivot(index="measure", columns="city", values="value").reindex(columns=list(CRS)).reset_index()
            d.to_csv(OUT / f"all_{kind}.csv", index=False)


def main(step: str = "all", *cities: str) -> None:
    for city in cities or CRS:
        if step in ("parse", "all"):
            parse(city)
        if step in ("parallel", "all"):
            run_city(city)
        if step in ("fixes", "all"):
            run_fixes(city)
        if step in ("anatomy", "all"):
            run_anatomy(city)
    combine()


if __name__ == "__main__":
    main(*sys.argv[1:])
