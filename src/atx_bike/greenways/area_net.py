"""Prepare the car model's inputs for the area around any quiet-street route.

    python -m atx_bike.greenways.area_net fetch grover     # City layers for the area (signs, addresses, curbs, counts)
    python -m atx_bike.greenways.area_net build grover     # streets, corners, counts and street levels

Each area is the set of superblocks (the land between big streets) that its route runs through. Everything for one area
goes in data/raw/areas/<name>/. The South 5th study came first and keeps its own files in data/raw/s5/.
"""
import collections
import json
import pickle
import sys
import warnings
from concurrent.futures import ThreadPoolExecutor

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import LineString, Point, box
from shapely.ops import polygonize, substring, unary_union

from atx_bike.greenways.diverter_net import FT, M, RAW, base, heading, trip_ends, turns

warnings.filterwarnings("ignore")
HOME = RAW / "areas"
ROUTES, DROPPED = "research/greenways/routes.geojson", "research/greenways/dropped_routes.geojson"
OSM = RAW / "osm/osm_ways_austin.parquet"
BIG = ["primary", "secondary", "motorway", "trunk", "motorway_link", "primary_link", "secondary_link"]
DRIVE = ["residential", "primary", "secondary", "tertiary", "unclassified", "living_street", "secondary_link", "primary_link", "tertiary_link", "motorway_link"]
# route: its name in routes.geojson. edge: smaller streets that also close off the area. more: streets the route is carried on along.
AREAS = {
    "grover": dict(route="Tisdale to Grover"),
    "clawson": dict(route="Bluebonnet and Clawson", more=["Vinson Drive", "Emerald Forest Drive"]),
    "wilson": dict(route="Live Oak and Wilson"),
    "woodhue": dict(route="Woodhue", edge=["West Dittmar Road"]),
    "lunar": dict(route="Merriwood and Lunar", edge=["West Dittmar Road", "East Dittmar Road"]),
    "east2nd": dict(route="East 2nd"),
    "nwhills": dict(route="Northwest Hills to Jefferson", edge=["Far West Boulevard", "Mesa Drive", "West 35th Street", "Exposition Boulevard", "Mount Bonnell Road"]),
    "medical": dict(route="Medical Parkway to Woodrow"),
    "monroe": dict(route="Monroe"),
}


def line_of(area):
    """The route as one line, in State Plane feet."""
    g = pd.concat([gpd.read_file(f).to_crs(FT) for f in (ROUTES, DROPPED)])
    return g[g.name == AREAS[area]["route"]].geometry.iloc[0]


def outline(area, ways):
    """The superblocks the route runs through, joined into one shape."""
    r = line_of(area)
    b = r.bounds
    B = box(b[0] - 9000, b[1] - 9000, b[2] + 9000, b[3] + 9000)
    q = ways[ways.intersects(B)]
    q = q[q.highway.isin(BIG) | q.name.isin(AREAS[area].get("edge", []))]
    P = [p for p in polygonize(unary_union([*q.geometry, B.boundary])) if p.area > 4e5 and p.intersection(r).length > 60]
    g = unary_union(P).buffer(350, join_style=2).buffer(-350, join_style=2)  # close the gap between the two sides of a freeway
    return max(shapely.get_parts(g), key=lambda p: p.area)


def graph(ways, core):
    """Streets split at every junction. Joints between two like pieces are removed."""
    g = ways[ways.highway.isin(DRIVE) & ~ways.access.isin(["private", "no"])]
    g = g[g.intersects(core.buffer(2500))].to_crs(4326)
    n = collections.Counter()
    lines = []
    for r in g.itertuples():
        c = [tuple(np.round(p[:2], 7)) for p in r.geometry.coords]
        lines.append((r, c))
        for p in set(c):
            n[p] += 1
        n[c[0]] += 1
        n[c[-1]] += 1
    E = []
    for r, c in lines:
        i = 0
        for j in range(1, len(c)):
            if j == len(c) - 1 or n[c[j]] > 1:
                E.append(dict(a=c[i], b=c[j], pts=c[i:j + 1], name=r.name if isinstance(r.name, str) else "", hw=r.highway, ow=1 if r.oneway == "yes" else (-1 if r.oneway == "-1" else 0), lanes=r.lanes))
                i = j
    inc = collections.defaultdict(set)
    for k, e in enumerate(E):
        inc[e["a"]].add(k)
        inc[e["b"]].add(k)
    alive = set(range(len(E)))
    for p in list(inc):
        s = [k for k in inc[p] if k in alive]
        if len(s) != 2:
            continue
        e, f = E[s[0]], E[s[1]]
        if e["a"] == e["b"] or f["a"] == f["b"] or any(e[k] != f[k] for k in ("ow", "name", "hw")):
            continue
        if e["ow"] and not ((e["b"] == p and f["a"] == p) or (f["b"] == p and e["a"] == p)):
            continue
        if e["b"] == p and f["a"] == p:
            pts = e["pts"] + f["pts"][1:]
        elif f["b"] == p and e["a"] == p:
            pts = f["pts"] + e["pts"][1:]
        elif e["b"] == p:
            pts = e["pts"] + f["pts"][::-1][1:]
        else:
            pts = e["pts"][::-1] + f["pts"][1:]
        if pts[0] == pts[-1]:
            continue
        E.append(dict(e, pts=pts, a=pts[0], b=pts[-1]))
        k = len(E) - 1
        alive -= set(s)
        alive.add(k)
        inc[pts[0]].add(k)
        inc[pts[-1]].add(k)
    E = [E[k] for k in sorted(alive)]
    d = gpd.GeoDataFrame(E, geometry=[LineString(e["pts"]) for e in E], crs=4326).drop(columns="pts").to_crs(FT)
    for k in "ab":
        d[k] = [f"{p[0]:.7f},{p[1]:.7f}" for p in d[k]]
    d["m"] = d.length * M
    return d.reset_index(drop=True)


def segments(area, full, core):
    """Blocks inside the area plus one stub for every street that leaves it. Local blocks near the route are split in half."""
    import networkx as nx

    zone = core.buffer(110)
    ends = {}
    for r in full.itertuples():
        ends[r.a], ends[r.b] = Point(r.geometry.coords[0]), Point(r.geometry.coords[-1])
    inside = {k: zone.contains(p) for k, p in ends.items()}
    deg = pd.concat([full.a, full.b]).value_counts()
    rows = []
    for r in full.itertuples():
        ia, ib = inside[r.a], inside[r.b]
        if not (ia or ib):
            continue
        d = r._asdict()
        d.pop("Index")
        d["gate"] = ""
        if ia != ib:
            c = list(r.geometry.coords)
            line = LineString(c if ia else c[::-1])
            keep = min(line.length, 400.0)
            cut = substring(line, 0, keep)
            d["geometry"] = cut if ia else LineString(list(cut.coords)[::-1])
            d["m"] = keep * M
            d["b" if ia else "a"] = f"gate{r.Index}"
            d["gate"] = "" if deg[r.b if ia else r.a] == 1 else ("b" if ia else "a")  # "": a real dead end just past the edge
        rows.append(d)
    s = gpd.GeoDataFrame(rows, crs=FT)
    g = nx.Graph()
    g.add_edges_from(zip(s.a, s.b))
    big = max(nx.connected_components(g), key=len)
    s = s[s.a.isin(big)].reset_index(drop=True)
    s["cls"] = s.hw.map(base)
    line = carried(area, s)
    out = []
    for i, r in s.iterrows():
        d = dict(r.to_dict(), block=i)
        near = r.geometry.interpolate(0.5, normalized=True).distance(line) < 1500
        if near and r.gate == "" and r.cls in ("residential", "tertiary", "unclassified") and r.m > 36 and r.ow == 0:
            L, m = r.geometry.length, f"mid{i}"
            out.append(dict(d, b=m, geometry=substring(r.geometry, 0, L / 2), m=r.m / 2, half=1))
            out.append(dict(d, a=m, geometry=substring(r.geometry, L / 2, L), m=r.m / 2, half=2))
        else:
            out.append(dict(d, half=0))
    s = gpd.GeoDataFrame(out, crs=FT).reset_index(drop=True)
    pts = {}
    for r in s.itertuples():
        pts[r.a], pts[r.b] = r.geometry.coords[0], r.geometry.coords[-1]
    return s, pts


def carried(area, s):
    """The route line, plus any streets it is carried on along."""
    more = AREAS[area].get("more")
    line = line_of(area)
    return line if not more else unary_union([line, *s[s.name.isin(more)].geometry])


# ---- City layers -----------------------------------------------------------------------------------------------------
SERVER = "https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services/"
LAYERS = ["Sign_Assets_Maint_Public_View", "Traffic_Calming_Devices", "LOCATION_address_points", "PLANNINGCADASTRE_impervious_cover_2025", "tree_canopy_2022",
          "Traffic_Count_Location", "Turning_Movement_Counts", "TPW_ADMIN_local_area_traffic_management"]


def _ask(url, **q):
    import time
    import urllib.parse
    import urllib.request

    for k in range(4):
        try:
            return json.loads(urllib.request.urlopen(url, data=urllib.parse.urlencode(q).encode(), timeout=90).read())
        except Exception as e:  # the server drops some requests; try again
            err = e
            time.sleep(1 + 2 * k)
    raise err


def fetch(area):
    ways = gpd.read_parquet(OSM).to_crs(FT)
    d = HOME / area
    d.mkdir(parents=True, exist_ok=True)
    core = outline(area, ways)
    gpd.GeoSeries([core], crs=FT).to_file(d / "core.geojson")
    near = core.intersection(line_of(area).buffer(4000))
    wide, tight = (",".join(f"{v:.5f}" for v in gpd.GeoSeries([x], crs=FT).to_crs(4326).total_bounds) for x in (core.buffer(300), near))

    def one(name):
        f = d / f"{name}_0.parquet"
        if f.exists():
            return f"{name}: kept"
        u = SERVER + name + "/FeatureServer/0/query"
        q = dict(where="1=1", geometry=tight if name in ("PLANNINGCADASTRE_impervious_cover_2025", "tree_canopy_2022") else wide, geometryType="esriGeometryEnvelope", inSR=4326, outSR=4326, outFields="*", f="geojson")
        n = _ask(u, **{**q, "returnCountOnly": "true", "f": "json"}).get("count", 0)
        if not n:
            return f"{name}: none here"
        step = 1000
        with ThreadPoolExecutor(5) as ex:
            got = [x for part in ex.map(lambda o: _ask(u, **q, resultOffset=o, resultRecordCount=step).get("features", []), range(0, n, step)) for x in part]
        g = gpd.GeoDataFrame.from_features(got, crs=4326)
        for c in g.columns:
            if c != "geometry" and g[c].dtype == object:
                g[c] = g[c].astype(str)
        g.to_parquet(f)
        return f"{name}: {len(g)} of {n}"

    with ThreadPoolExecutor(3) as ex:
        for x in ex.map(one, LAYERS):
            print(area, x, flush=True)


# ---- counts, street levels, bike lanes -------------------------------------------------------------------------------
def counts(s, core):
    """Counted cars a day (2010 and 2015) and the State's 2023 estimate for each block."""
    R = RAW / "greenways"
    rows = []
    q0 = s[~s.hw.str.contains("link")]
    for f, v, y in (("counts_txdot_2015_saturation", "F2015_TRAF", 2015), ("counts_txdot_2015_aadt", "F2015_TRAF", 2015), ("counts_city_2010_saturation", "SATURATION_TRAFFIC_COUNTS", 2010)):
        q = gpd.read_parquet(R / f"{f}.parquet").to_crs(FT)
        q = q[q.within(core.buffer(300))]
        for g, val in zip(q.geometry, pd.to_numeric(q[v], errors="coerce")):
            dist = q0.distance(g)
            k = dist.idxmin()
            if dist[k] < 90 and val > 0:
                rows.append((y, int(s.block[k]), s.name[k], round(dist[k]), float(val), s.cls[k]))
    c = pd.DataFrame(rows, columns=["year", "block", "name", "ft", "v", "cls"]).drop_duplicates(["year", "block", "v"])
    a = gpd.read_parquet(R / "aadt_2023_travis_links.parquet").to_crs(FT)
    a = a[a.intersects(core.buffer(800))]
    a = a[a.geom_type == "LineString"]
    v, h, nm = a.aadt.astype(float).values, np.array([heading(g, "a") for g in a.geometry]), a.street_nm.astype(str).str.lower().values
    tr = shapely.STRtree(a.geometry.values)
    out = {}
    for r in s.drop_duplicates("block").itertuples():
        m = r.geometry.interpolate(0.5, normalized=True)
        i = tr.query(m, predicate="dwithin", distance=45)
        i = i[np.abs((h[i] - heading(r.geometry, "a") + 90) % 180 - 90) < 35]
        if len(i) and (nm[i] == r.name.lower()).any():
            i = i[nm[i] == r.name.lower()]
        out[int(r.block)] = (v[i].sum() if len(i) else np.nan, len(i))
    est = pd.DataFrame(out, index=["aadt23", "nl"]).T.rename_axis("block").reset_index()
    return c, est


def levels(s):
    """City street level, pavement width in feet and posted speed for each block."""
    c = gpd.read_parquet(RAW / "greenways/ctn_full.parquet").to_crs(FT)
    c = c[(c.LINE_TYPE == "On-Street") & c.geometry.notna()].reset_index(drop=True)
    tr = shapely.STRtree(c.geometry.values)
    rows = {}
    for r in s.drop_duplicates("block").itertuples():
        p = r.geometry.interpolate(0.5, normalized=True)
        i = tr.query(p, predicate="dwithin", distance=60)
        i = i[np.argsort([g.distance(p) for g in c.geometry.values[i]])] if len(i) else i
        pick = lambda col: next((float(x) for x in c[col].values[i] if pd.notna(x) and float(x) > 0), np.nan)
        rows[int(r.block)] = (r.name, pick("STREET_LEVEL"), pick("PAVEMENT_WIDTH"), pick("SPEED_LIMIT"))
    return pd.DataFrame(rows, index=["name", "level", "width", "speed"]).T.rename_axis("block")


LANES = {"Bike Lane": "lane", "Bike Lane - wParking": "lane", "Bike Lane - Climbing": "climb", "Bike Lane - Buffered": "buffered", "Bike Lane - Protected One-Way": "protected", "Bike Lane - Protected Two-Way": "protected"}


def lanes(s):
    """The bike lane each block has today, from the City's bikeway map ('' for none)."""
    b = gpd.read_parquet(RAW / "coa/bicycle_facilities.parquet").to_crs(FT)
    b = b[b.BICYCLE_FACILITY.isin(LANES)].explode(index_parts=False).reset_index(drop=True)
    tr = shapely.STRtree(b.geometry.values)
    h = np.array([heading(g, "a") for g in b.geometry])
    out = {}
    for r in s.itertuples():
        hit = collections.Counter()
        for f in (0.2, 0.5, 0.8):
            i = tr.query(r.geometry.interpolate(f, normalized=True), predicate="dwithin", distance=45)
            i = i[np.abs((h[i] - heading(r.geometry, "a") + 90) % 180 - 90) < 40]
            for k in {LANES[b.BICYCLE_FACILITY[j]] for j in i}:
                hit[k] += 1
        out.setdefault(int(r.block), collections.Counter()).update(hit)
    n = s.groupby("block").size()
    return {b: next((k for k in ("protected", "buffered", "lane", "climb") if c[k] >= 1.5 * n[b]), "") for b, c in out.items()}


def build(area):
    d = HOME / area
    ways = gpd.read_parquet(OSM).to_crs(FT)
    core = gpd.read_file(d / "core.geojson").to_crs(FT).geometry.iloc[0]
    s, pts = segments(area, graph(ways, core), core)
    T = turns(s, pts, d)
    z, parcels = trip_ends(s, core, d)
    c, est = counts(s, core)
    lv = levels(s)
    lv["lane"] = pd.Series(lanes(s))
    (d / "net.pkl").write_bytes(pickle.dumps((s, core, pts, T, z, parcels[["seg", "LAND_USE", "units", "jobs_trips", "geometry"]])))
    c.to_parquet(d / "counts.parquet")
    est.to_parquet(d / "est.parquet")
    lv.astype({"level": float, "width": float, "speed": float}).to_parquet(d / "level.parquet")
    print(area, "half blocks", len(s), "blocks", s.block.nunique(), "gates", (s.gate != "").sum(), "zones", int(((z.units + z["shop"]) > 0).sum()), "homes", int(z.units.sum()), "shop trips", int(z["shop"].sum()), "signals", len(T["signal"]), "all-way", len(T["allway"]), "counts", c.groupby("year").size().to_dict(), flush=True)


def load(area):
    return pickle.loads((HOME / area / "net.pkl").read_bytes())


if __name__ == "__main__":
    {"fetch": fetch, "build": build}[sys.argv[1]](sys.argv[2])
