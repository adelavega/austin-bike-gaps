"""What each project would cost, built up from what is on the street instead of one price a mile.

Three steps, each kept on disk:

  fetch     City map layers around each block: driveways, inlets, 2-foot contours, parcels, tree canopy, pavement scores
  measure   what each block needs: feet of curb, driveways, side streets, signals, bus stops, inlets, slopes, creeks, room to the property line
  estimate  quantities times unit prices, plus the costs that come with any job, as a low, likely and high figure for each project

Unit prices (``research/unit_prices.csv``) are the middle half of winning TxDOT bids in the Austin district in 2025 and 2026 where
there is a matching bid item, City figures where there is one, and our own assumption where there is neither. The file says which.
The ranking (``greenways/together``) uses these prices for lanes and quiet streets (``ranked``, ``quiet``). Paths keep one flat price a
mile, because the check found our detail no better for them. Gaps we have not measured get the average for their kind of lane (``lane_rates``).
``check`` prices finished and contracted City projects the same way and compares (``research/project_costs_check.csv``).

Run: ``PYTHONPATH=src .venv/bin/python -m atx_bike.packages.costs [prices|fetch|measure 0/3|estimate|check]``
"""

from __future__ import annotations

import json
import re
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.interpolate import LinearNDInterpolator

from atx_bike.config import load_config
from atx_bike.packages import corrections as cr
from atx_bike.packages import opt_dollars as od
from atx_bike.packages import traffic

CFG = load_config()
ROOT = CFG.outputs_dir.parents[1]
RESEARCH, RAW, OUT = ROOT / "research", CFG.raw_dir / "costs", CFG.outputs_dir / "packages" / "costs"
FT, MILE = 3.28084, 5280.0
CITY = "https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services/"
BIDS = "https://data.texas.gov/resource/de7b-7dna.json"
# layer: service, fields, metres to each side of the street
LAYERS = {"curb_inlet": ("UTILITIESCOMMUNICATION_CurbInlet", (), 16), "combo_inlet": ("UTILITIESCOMMUNICATION_ComboInlet", (), 16), "grate_inlet": ("UTILITIESCOMMUNICATION_GrateInlet", (), 16),
          "contour": ("ELEVATION_contours_2021", ("ELEVATION",), 24), "pavement": ("TRANSPORTATION_pw_street_condition_scores", ("FULL_STREET_NAME", "GRADE"), 12),
          "canopy": ("tree_canopy_2022", (), 20), "parcel": ("EXTERNAL_tcad_parcel", (), 40), "bridge": ("PLANNINGCADASTRE_impervious_cover_2025", ("FEATURE",), 6)}
WHERE = {"bridge": "FEATURE='Bridge'"}
PATH_ROOM = 13                 # feet behind the curb for a path: 10 of concrete and 3 of space
KNOWN = RESEARCH / "project_costs_known.csv"


# ------------------------------------------------------------------------------------------------ blocks

def listed() -> list[int]:
    """Every block on the ranked list and the high-cost list."""
    rows = [pd.read_csv(RESEARCH / f)["units"].dropna() for f in ("one_list.csv", "high_cost_projects.csv")]
    return sorted({int(u) for s in pd.concat(rows) for u in str(s).split()})


def jobs() -> gpd.GeoDataFrame:
    """Street pieces by job. A job is a block on our lists (its number) or a City project to check against (its key)."""
    P, _ = cr.load()
    k = np.isin(P.edge_unit, listed())
    todo = k & ~(P.edge_calm | P.edge_pipeline)                     # leave out the part of a block that is already done, unless that is all of it
    k &= todo | ~np.isin(P.edge_unit, P.edge_unit[todo])
    lines = gpd.read_parquet(CFG.processed_dir / "austin_network_edges.parquet", columns=["edge_id", "geometry"]).to_crs(CFG.metric_crs).set_index("edge_id").geometry
    ours = gpd.GeoDataFrame({"job": P.edge_unit[k].astype(str), "edge": P.edge_id[k]}, geometry=lines.loc[P.edge_id[k]].to_numpy(), crs=CFG.metric_crs)
    f = OUT / "check_edges.parquet"
    return pd.concat([ours, gpd.read_parquet(f)], ignore_index=True) if f.exists() else ours


def known() -> pd.DataFrame:
    """City projects with a recorded cost."""
    return pd.read_csv(KNOWN).set_index("key")


def match() -> None:
    """Find the street pieces of each City project in ``known`` from its line in the City's project tracker."""
    from atx_bike.greenways.city_maps import along

    net = gpd.read_parquet(CFG.processed_dir / "austin_network_edges.parquet", columns=["edge_id", "name", "highway", "geometry"]).to_crs(CFG.metric_crs)
    net = net[net["name"].notna() & ~net["highway"].astype(str).str.contains("foot|cycle|path|service|steps|motorway")]
    line = pd.concat([gpd.read_parquet(CFG.raw_dir / "coa" / f)[["project_id", "component_name_full", "current_phase_name_simple", "geometry"]] for f in ("moped_built_lines.parquet", "aaa_moped_lines.parquet")]).to_crs(CFG.metric_crs)
    want, out = {"curb": "Bike Lane - Protected|Shared Use", "posts": "Bike Lane - Protected", "path": "Shared Use"}, []
    for key, r in known().iterrows():
        if r["kind"] not in want or pd.isna(r["tracker_ids"]) or pd.isna(r["streets"]):
            continue
        ids = {int(float(x)) for x in str(r["tracker_ids"]).split()}
        g = line[line["project_id"].isin(ids) & line["component_name_full"].str.contains(want[r["kind"]]) & line["current_phase_name_simple"].isin(["Complete", "Construction"])].geometry
        e = net[net["name"].str.contains(r["streets"], case=False)]
        e = e[e.intersects(shapely.union_all(g.to_numpy()).buffer(60))]
        i, hit = along(e.geometry.to_numpy(), g.to_numpy(), 28)
        share = np.bincount(i, hit, len(e)) / np.maximum(np.bincount(i, minlength=len(e)), 1)
        e = e[share >= 0.6]
        out.append(gpd.GeoDataFrame({"job": key, "edge": e["edge_id"].to_numpy()}, geometry=e.geometry.to_numpy(), crs=CFG.metric_crs))
        print(f"{key} {r['name'][:45]:45} {r['miles']:.2f} mi recorded, {e.length.sum() / 1609.34:.2f} mi of street lines")
    OUT.mkdir(parents=True, exist_ok=True)
    pd.concat(out, ignore_index=True).to_parquet(OUT / "check_edges.parquet")


def streets() -> pd.DataFrame:
    """Each job's street, miles, width, lanes, speed and cars, whether it is divided, and what would be built: lane class, sides, posts or curb."""
    P, c = cr.load()
    b = pd.read_parquet(CFG.outputs_dir / "packages" / "buildability" / "units_buildability.parquet")
    r = pd.read_parquet(CFG.outputs_dir / "packages" / "buildability" / "edge_records.parquet")
    u = pd.Index(listed())
    t = pd.DataFrame({"street": b["street"], "miles": P.units["miles"], "width": b["pavement_width_ft"], "lanes": b["lanes"], "mph": b["speed_mph"]}).loc[u]
    t["dual"] = (r.groupby("unit")["dual"].mean() > 0.5).reindex(u).fillna(False)
    t["cars"] = traffic.cars().reindex(u).fillna(P.units["aadt"].reindex(u))
    t["cls"], t["sides"] = c["treatment_class"].loc[u].astype(int), 2
    t.loc[u.isin(od.one_way_units(P, c)), "sides"] = 1
    rate = c["cost"].loc[u] / 1e6 / t["miles"] if c["cost"].max() > 1e3 else c["cost"].loc[u] / t["miles"]
    t["kind"] = np.select([t["cls"] == 6, (rate < 0.25) | ((t["mph"] <= 30) & (t["cars"].fillna(0) < 10_000))], ["path", "posts"], "curb")
    t["flat"] = c["cost"].loc[u]
    t.index = t.index.astype(str)
    f = OUT / "check_edges.parquet"
    if f.exists():
        net = pd.read_parquet(CFG.processed_dir / "austin_network_edges.parquet", columns=["edge_id", "ctn_pavement_width", "effective_lanes", "effective_speed_mph", "aadt"]).set_index("edge_id")
        e, k = pd.read_parquet(f, columns=["job", "edge"]), known()
        size = gpd.read_parquet(f).set_index("edge").length
        e = e.join(net, on="edge").merge(r[["row", "dual"]], left_on="edge", right_on="row", how="left")
        e["size"] = size.reindex(e["edge"]).to_numpy()
        for key, g in e.groupby("job"):
            x = k.loc[key]
            dual = g["size"].sum() / 1609.34 > 1.5 * x["miles"] or bool(g["dual"].fillna(False).mean() > 0.5)
            t.loc[key, ["street", "miles", "width", "lanes", "mph", "dual", "cars", "cls", "sides", "kind"]] = [
                x["streets"].split("|")[0], x["miles"], pd.to_numeric(g["ctn_pavement_width"], errors="coerce").median(), g["effective_lanes"].median() * (2 if dual and g["effective_lanes"].median() < 4 else 1),
                g["effective_speed_mph"].median(), dual, g["aadt"].median(), 6 if x["kind"] == "path" else 2 if x["painted_lane_before"] else 3, x["sides"], x["kind"]]
    wide = np.where(t["lanes"].fillna(2) * 12 > 24, t["lanes"].fillna(2) * 12, 24)
    t["width"] = pd.to_numeric(t["width"]).where(pd.to_numeric(t["width"]) >= 18, pd.Series(wide, t.index)).astype(float)
    return t


# ------------------------------------------------------------------------------------------------ 1. fetch

def fetch() -> None:
    import requests

    web, g = requests.Session(), jobs().dissolve("job").geometry
    RAW.mkdir(parents=True, exist_ok=True)

    def one(a) -> str | None:
        k, j = a
        service, fields, reach = LAYERS[k]
        f = RAW / f"{k}_{re.sub(r'[^A-Za-z0-9_-]', '_', j)}.json"
        if f.exists():
            return None
        area = gpd.GeoSeries([g[j].buffer(reach).simplify(2)], crs=g.crs).to_crs(4326).iloc[0]
        ring = {"rings": [[[round(x, 6), round(y, 6)] for x, y in q.exterior.coords] for q in shapely.get_parts(area)], "spatialReference": {"wkid": 4326}}
        got: list = []
        while True:
            for wait in (1, 2, 4, 8):
                try:
                    r = web.post(f"{CITY}{service}/FeatureServer/0/query", timeout=40, data={
                        "where": WHERE.get(k, "1=1"), "geometry": json.dumps(ring), "geometryType": "esriGeometryPolygon", "inSR": 4326, "outSR": 4326, "spatialRel": "esriSpatialRelIntersects",
                        "outFields": ",".join(("OBJECTID", *fields)), "geometryPrecision": 6, "resultOffset": len(got), "resultRecordCount": 2000, "f": "geojson"}).json()
                except (requests.RequestException, ValueError) as e:
                    r = {"error": str(e)}
                if "features" in r:
                    break
                time.sleep(wait)
            else:
                return f"{k} {j}: {str(r)[:120]}"
            got += r["features"]
            if len(r["features"]) < 2000:
                break
        f.write_text(json.dumps(got))
        return None

    with ThreadPoolExecutor(8) as ex:
        bad = [x for x in ex.map(one, [(k, j) for k in LAYERS for j in g.index]) if x]
    for k in LAYERS:
        (RAW / f"{k}.parquet").unlink(missing_ok=True)
    print(f"{len(g)} jobs, {len(LAYERS)} layers, {len(bad)} failed", bad[:3])


def layer(k: str) -> gpd.GeoDataFrame:
    f = RAW / f"{k}.parquet"
    if not f.exists():
        rows = {}
        for p in RAW.glob(f"{k}_*.json"):
            for x in json.loads(p.read_text()):
                if x["geometry"]:
                    g = json.dumps(x["geometry"])
                    rows[x["properties"]["OBJECTID"] or g] = (g, *(x["properties"][q] for q in LAYERS[k][1]))
        v = list(rows.values())
        g = gpd.GeoDataFrame({q: [a[i + 1] for a in v] for i, q in enumerate(LAYERS[k][1])}, geometry=shapely.from_geojson([a[0] for a in v]), crs=4326).to_crs(CFG.metric_crs)
        g.geometry = g.geometry.make_valid()
        g.to_parquet(f)
    return gpd.read_parquet(f)


# ------------------------------------------------------------------------------------------------ 2. measure

def plain(s) -> str:
    """A street name without its type and direction, to match one source with another."""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\b(st|street|rd|road|dr|drive|blvd|boulevard|ln|lane|ave|avenue|pkwy|parkway|[nsew]|north|south|east|west|[nsew]b)\b", "", str(s).lower()))


def measure(part: int = 0, parts: int = 1) -> None:
    """What is on and beside each job. Lengths in feet, along the street."""
    net = gpd.read_parquet(CFG.processed_dir / "austin_network_edges.parquet").to_crs(CFG.metric_crs)
    walk = gpd.read_parquet(CFG.raw_dir / "greenways" / "sidewalks.parquet", columns=["PEDESTRIAN_FACILITY_TYPE", "geometry"])
    sig = gpd.read_parquet(CFG.raw_dir / "coa" / "signals.parquet").to_crs(CFG.metric_crs)
    sig = sig[sig["SIGNAL_STATUS"] == "TURNED_ON"]
    bus = pd.read_parquet(CFG.raw_dir / "transit" / "capmetro_stops_freq.parquet")
    bus = gpd.GeoDataFrame(bus, geometry=gpd.points_from_xy(bus["stop_lon"], bus["stop_lat"]), crs=4326).to_crs(CFG.metric_crs)
    bus = bus[bus["weekday_departures"] > 0]
    creek = gpd.read_parquet(CFG.raw_dir / "coa" / "creeks.parquet").to_crs(CFG.metric_crs)
    inlet = pd.concat([layer(k) for k in ("curb_inlet", "combo_inlet", "grate_inlet")], ignore_index=True)
    land = {"net": net, "walk": walk, "sig": sig, "bus": bus, "creek": creek, "inlet": inlet, **{k: layer(k) for k in ("contour", "pavement", "canopy", "parcel", "bridge")}}
    tree = {k: shapely.STRtree(v.geometry.to_numpy()) for k, v in land.items()}

    def near(k, g):
        return land[k].iloc[np.unique(tree[k].query(g, predicate="intersects"))]

    def same(names, nm) -> np.ndarray:
        return np.array([plain(a) == nm for a in names], bool)

    info, rows = streets(), []
    for job, g in list(jobs().groupby("job"))[part::parts]:
        line = shapely.line_merge(shapely.union_all(g.geometry.to_numpy()))
        at = info.loc[job]
        nm, L, dual, width, lanes = plain(at["street"]), at["miles"] * MILE, bool(at["dual"]), at["width"], at["lanes"]
        half = (max(13, (width - 14) / 4) if dual else width / 2) / FT      # from our line to the curb. A divided street has one line each way and about 14 ft of median
        side = line.buffer(half + 12)
        ends = line.boundary.buffer(25)                              # a corner or signal at the end of a job is shared with the next one, so it counts as half

        def count(q) -> float:
            return float((1 - 0.5 * q.intersects(ends)).sum()) if len(q) else 0.0

        m = {"job": job, "street": at["street"], "length_ft": L, "width_ft": width, "lanes": lanes, "divided": dual}
        s = near("walk", side)
        s = s.assign(l=s.geometry.intersection(side).length * FT)
        d = s[(s["PEDESTRIAN_FACILITY_TYPE"] == "DRIVEWAY") & (s["l"] > 5)]
        m |= {"driveways": len(d), "driveway_ft": d["l"].sum(), "sidewalk_ft": s.loc[s["PEDESTRIAN_FACILITY_TYPE"] == "EXISTING_SIDEWALK", "l"].sum()}
        o = near("net", line.buffer(3))
        o = o[~o["edge_id"].isin(g["edge"]) & ~o["highway"].astype(str).str.contains("foot|cycle|path|service|steps|motorway") & o["name"].notna()]
        m["side_street_legs"] = count(gpd.GeoSeries(o.geometry.intersection(line.buffer(3)))[~same(o["name"], nm)])
        k = near("sig", line.buffer(half + 8))
        m |= {"signals": count(k[k["SIGNAL_TYPE"] == "TRAFFIC"]), "beacons": count(k[k["SIGNAL_TYPE"] == "PHB"])}
        k = near("bus", side)
        m["bus_stops"] = int(np.array([nm in plain(a) or plain(a) in nm for a in k["on_street"]], bool).sum())
        m["inlets"] = len(near("inlet", line.buffer(half + 4)))
        strip = side.difference(line.buffer(half)).simplify(1)
        m["canopy"] = min(1.0, shapely.area(shapely.intersection(near("canopy", strip).geometry.to_numpy(), strip)).sum() / max(strip.area, 1))
        k = near("pavement", line.buffer(6))
        k = k[same(k["FULL_STREET_NAME"], nm)]
        k = k.assign(l=k.geometry.intersection(line.buffer(8)).length)
        m |= {f"pavement_{q}": k.loc[k["GRADE"] == q, "l"].sum() / k["l"].sum() if k["l"].sum() else np.nan for q in "CDF"}
        z = [q for c in near("creek", line).geometry for q in shapely.get_parts(c.intersection(line))]
        m["creeks"] = len({(round(q.centroid.x / 40), round(q.centroid.y / 40)) for q in z})
        m["bridge_ft"] = shapely.union_all(near("bridge", line).geometry.to_numpy()).intersection(line).length * FT / (2 if dual else 1)
        m |= beside(g.geometry, line, half, dual, near("contour", line.buffer(half + 22)), land["parcel"].geometry.to_numpy(), tree["parcel"])
        rows.append(m)
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(OUT / f"measured_{part}of{parts}.parquet")
    print(part, len(rows))


def beside(lines, line, half, dual, contour, parcel, parcel_tree) -> dict:
    """Every 16 m along the street and on each side: how much the ground rises or falls just behind the curb, and the room to the property line."""
    P, N = [], []
    for g in lines:
        at = np.arange(8, max(g.length, 9), 16.0)
        a, b = (shapely.get_coordinates(shapely.line_interpolate_point(g, np.clip(at + q, 0, g.length))) for q in (-1, 1))
        v = b - a
        n = np.hypot(*v.T)
        v, mid = v[n > 0] / n[n > 0, None], ((a + b) / 2)[n > 0]
        for s in (1,) if dual else (1, -1):                       # a divided street has its curb on the right of each line
            P.append(mid)
            N.append(np.c_[v[:, 1], -v[:, 0]] * s)
    P, N = np.vstack(P), np.vstack(N)
    rise = np.zeros(len(P))
    if len(contour) > 1:
        c = shapely.segmentize(contour.geometry.to_numpy(), 5)
        xy, up = shapely.get_coordinates(c), np.repeat(contour["ELEVATION"].to_numpy(float), shapely.get_num_coordinates(c))
        zone = line.buffer(half + 40)
        shapely.prepare(zone)
        ok = shapely.contains_xy(zone, xy)
        if ok.sum() > 3 and len(np.unique(up[ok])) > 1:
            f = LinearNDInterpolator(xy[ok], up[ok])
            rise = np.abs(np.nan_to_num(f(P + N * (half + 6)) - f(P + N * (half + 1))))
    steep = rise > 2.5                                             # feet over 16 feet, about 15%
    pts, ray = shapely.points(P), shapely.linestrings(np.stack([P, P + N * 36], 1))
    a, h = parcel_tree.query(ray, predicate="intersects")
    hit = np.full(len(P), 36.0)
    np.minimum.at(hit, a, shapely.distance(pts[a], shapely.intersection(ray[a], parcel[h])))
    room = (hit - half) * FT
    room[np.unique(parcel_tree.query(pts, predicate="within")[0])] = np.nan
    some = np.isfinite(room).any()
    return {"steep": steep.mean(), "rise_ft": rise[steep].mean() if steep.any() else 0.0,
            "room_ft": np.nanmedian(room) if some else np.nan, "short_ft": np.nanmean(np.clip(PATH_ROOM - room, 0, PATH_ROOM)) if some else np.nan}


# ------------------------------------------------------------------------------------------------ 3. prices

# item: TxDOT bid item (a pattern), unit. Low, likely and high are the quarter points of winning bids in the Austin district since 2025
BID = {"slab": (r"^CONC SIDEWALKS \(5\"\)", "sq yd", "5-inch concrete path"), "driveway": (r"^DRIVEWAYS \(CONC\)", "sq yd", "concrete driveway"), "driveway_out": (r"^REMOV.*CONC \(DRIVEWAYS\)", "sq yd", "take out a driveway"),
       "walk_out": (r"^REMOV.*CONC \(SIDEWALK", "sq yd", "take out a sidewalk"), "gutter": (r"^CONC CURB & GUTTER \(TY II\)", "ft", "curb and gutter"), "gutter_out": (r"^REMOV.*CONC \(CURB", "ft", "take out a curb"),
       "ramp": (r"^CURB RAMPS", "each", "curb ramp"), "wall": (r"^RETAINING WALL \(SPREAD", "sq ft", "retaining wall"), "inlet": (r"^INLET \(COMPL\)", "each", "storm drain inlet"), "line": (r"^REFL PAV MRK TY I \(W\)6\"\(SLD", "ft", "new 6-inch stripe"),
       "sign": (r"^IN SM RD SN SUP&AM TY10BWG\(1\)SA\(P\)", "each", "small road sign"), "sod": (r"^(BLOCK|ROLL) SODDING", "sq yd", "grass"), "asphalt": (r"^D-GR HMA TY-D", "ton", "asphalt"), "plane": (r"^PLANE.*ASPH CONC PAV ?\((0\" TO )?2\"\)", "sq yd", "mill 2 inches of asphalt")}
CITY_2026 = "City Council memo on protected lanes, 2026: services.austintexas.gov/edims/document.cfm?id=487514"
OURS = "our assumption"
SET = [  # item, what it is, unit, low, likely, high, source
    ("posts", "flexible posts and bases, one side", "ft", 2, 7.5, 12, CITY_2026 + ". High end is ours"),
    ("curb", "concrete curb beside a bike lane, one side", "ft", 30, 37.5, 45, CITY_2026),
    ("line_out", "remove an old stripe", "ft", 0.6, 1.0, 2.0, "winning TxDOT bids for 4 and 6-inch stripes, Austin district, 2025 and 2026"),
    ("symbol", "bike symbol and arrow", "each", 330, 390, 460, "winning TxDOT bids, Austin district, 2025 and 2026"),
    ("green", "green paint where one street or driveway crosses", "each", 700, 1800, 3500, OURS),
    ("signal_lane", "signal changes for a bike lane, one intersection of a 4-lane street", "each", 10_000, 45_000, 150_000, OURS + ". A whole new signal was bid at about $380,000"),
    ("signal_path", "signal, button and ramp changes for a path, one intersection of a 4-lane street", "each", 20_000, 60_000, 150_000, OURS),
    ("stop_lane", "bus stop rebuilt as an island", "each", 5_000, 30_000, 80_000, OURS),
    ("stop_path", "bus stop moved for a path", "each", 3_000, 12_000, 30_000, OURS),
    ("corner", "concrete work at a side street corner", "each", 0, 2_500, 8_000, OURS + ", from bid prices for ramps"),
    ("cushions", "a set of speed cushions", "each", 3_000, 5_000, 8_000, OURS),
    ("base", "digging and crushed rock under a path", "sq yd", 15, 22, 32, "built from TxDOT bids for rock and excavation"),
    ("utility", "poles, meters and boxes in the way, one side", "mile", 50_000, 150_000, 450_000, OURS),
    ("tree", "take out a tree and plant new ones", "each", 600, 1_500, 3_000, "TxDOT bids for removal, plus our allowance for planting"),
    ("culvert", "lengthen a culvert", "each", 15_000, 50_000, 150_000, OURS),
    ("bridge", "path bridge", "ft", 2_400, 3_200, 4_000, "winning TxDOT bids for path bridges of 50 to 104 feet"),
    ("land", "land or an easement", "sq ft", 20, 45, 100, OURS + ". The County no longer shares land values in its map"),
]
ON_TOP = [  # share of the items, or a multiplier
    ("setup", "contractor set-up and traffic control, share of items", "share", 0.12, 0.18, 0.25, "about what TxDOT bids in Austin show"),
    ("small", "small items not listed, and changes during work, share of items", "share", 0.10, 0.20, 0.35, OURS),
    ("office", "City design, staff and inspection: whole project over building contract", "times", 1.35, 1.50, 1.70, "finished City projects: middle half 1.34 to 1.69"),
]


def prices() -> None:
    """Write ``research/unit_prices.csv``."""
    import requests

    rows = requests.get(BIDS, timeout=50, params={"$where": "district_division='Austin' AND low_bidder_flag=true AND project_actual_let_date>='2025-01-01'", "$limit": 50000,
                                                 "$select": "bid_item_description,bid_item_unit_price_amount,project_id"}).json()
    b = pd.DataFrame(rows)
    b["p"] = b["bid_item_unit_price_amount"].astype(float)
    out = []
    for k, (pat, unit, what) in BID.items():
        x = b[b["bid_item_description"].astype(str).str.contains(pat, regex=True)]
        q = x["p"].quantile([0.25, 0.5, 0.75]).round(2)
        out.append((k, what, unit, *q, f"{x['project_id'].nunique()} winning TxDOT bids, Austin district, 2025 and 2026"))
    t = pd.DataFrame(out + SET + ON_TOP, columns=["item", "what", "unit", "low", "likely", "high", "source"])
    t["assumed"] = t["source"].str.startswith(OURS)
    t.to_csv(RESEARCH / "unit_prices.csv", index=False)
    print(t.to_string())


# ------------------------------------------------------------------------------------------------ 4. estimate

# How far our figures were from what City projects really cost (``check``): the spread of the log of the ratio. Sets the low and high figures,
# so that about 8 in 10 projects should fall between them
SPREAD = {"path": 0.72, "lane": 0.52}
GROUP = {"stripes, signs and green paint": ["line_out", "line", "symbol", "sign", "green"], "posts": ["posts"], "concrete curb": ["curb"], "signals": ["signal_lane", "signal_path"], "bus stops": ["stop_lane", "stop_path"],
         "corners and ramps": ["corner", "ramp"], "speed cushions": ["cushions"], "the path itself": ["slab", "base", "walk_out", "sod"], "driveways": ["driveway", "driveway_out"], "curb and drains": ["gutter", "gutter_out", "inlet"],
         "walls on slopes": ["wall"], "poles and boxes": ["utility"], "trees": ["tree"], "creek crossings": ["culvert", "bridge"], "land": ["land"]}


def amounts(t: pd.DataFrame) -> pd.DataFrame:
    """How much of each item every job needs. ``t`` has what was measured and what would be built."""
    L, n = t["length_ft"], t["sides"]
    half = n / 2                                                    # counts are for both sides of the street
    path, legs = (t["kind"] == "path").astype(float), t["side_street_legs"]
    lane, calm = 1 - path, t["cls"] == 1
    gap = ((t["driveway_ft"] + 30 * legs + 60 * t["bus_stops"]) / (2 * L)).clip(0.05, 0.6)      # no posts or curb across driveways, corners and bus stops
    run = L * n * (1 - gap)
    add = (t["cls"] == 2) & (t["kind"] == "posts")                   # posts on a painted lane that is already there: signals stay as they are, and half the bus stops
    old = np.select([t["cls"] == 2, calm], [0.0, 1.0], t["lanes"] - 1.0)                        # stripes to take out. An existing bike lane keeps its lines
    new = np.where(t["cls"] == 2, 0.0, t["lanes"] - 1.0) + 2 * n
    big = (t["lanes"] / 4).clip(0.5, 2)                              # a signal where more lanes meet takes more work
    sy = L * n / 9                                                   # square yards for each foot of width
    # the ground also drops beside a bridge, which is priced as a bridge. Past 8 feet a path would sit part of the way down the slope
    steep = L * n * (t["steep"] - t["bridge_ft"] / L).clip(lower=0) * t["rise_ft"].clip(2, 8)
    return pd.DataFrame({
        "line_out": lane * L * old, "line": lane * L * new, "symbol": lane * L * n / 300, "sign": lane * L * n / 500, "green": lane * legs * half,
        "posts": (t["kind"] == "posts") * run, "curb": (t["kind"] == "curb") * run, "cushions": calm * lane * L / 400,
        "signal_lane": lane * ~add * t["signals"] * big, "stop_lane": lane * t["bus_stops"] * half * np.where(add, 0.5, 1), "corner": lane * ~add * legs * half,
        # a path 10 feet wide, with 6 feet of new grass. It rebuilds every driveway, a quarter of the curb, 3 in 10 drains, and 7 in 10 steep spots get a wall
        "slab": path * sy * 10, "base": path * sy * 11, "sod": path * sy * 6, "walk_out": path * t["sidewalk_ft"] * half * 4.5 / 9,
        "driveway": path * t["driveway_ft"] * half * 15 / 9, "driveway_out": path * t["driveway_ft"] * half * 15 / 9, "gutter": path * L * n * 0.25, "gutter_out": path * L * n * 0.25,
        "inlet": path * t["inlets"] * half * 0.3, "ramp": path * legs * half * 2, "signal_path": path * t["signals"] * big, "stop_path": path * t["bus_stops"] * half,
        "wall": path * steep * 0.7, "utility": path * L * n / MILE, "tree": path * L * n * 12 * t["canopy"] / 600 * 0.3, "culvert": path * t["creeks"] * (t["bridge_ft"] < 20),
        "bridge": path * t["bridge_ft"] * half * (t["bridge_ft"] >= 20), "land": path * t["short_ft"] * L * n * 0.35})             # where room is short, the path mostly narrows. About a third is bought


def table() -> pd.DataFrame:
    """What was measured and what would be built, by job."""
    m = pd.concat([pd.read_parquet(f) for f in sorted(OUT.glob("measured_*.parquet"))]).drop_duplicates("job").set_index("job")
    return m.drop(columns=["street", "lanes", "divided", "width_ft"]).join(streets(), how="inner").assign(short_ft=lambda x: x["short_ft"].fillna(0))


def cost(t: pd.DataFrame) -> pd.DataFrame:
    """Each job's likely cost in dollars by group of items, with everything that comes on top."""
    p = pd.read_csv(RESEARCH / "unit_prices.csv").set_index("item")["likely"]
    item = amounts(t) * (1 + p["setup"]) * (1 + p["small"]) * p["office"]
    item = item * p[item.columns]
    return pd.DataFrame({g: item[c].sum(axis=1) for g, c in GROUP.items()})


def around(likely, path_share):
    """Low and high figures."""
    w = np.exp(1.28 * (SPREAD["lane"] + (SPREAD["path"] - SPREAD["lane"]) * path_share))
    return likely / w, likely * w


# Quiet routes, from their detailed plans: miles of slow street, half closures, beacons, miles of protected lane, feet of path
# Bluebonnet also needs the lane on Banister. That block is a project on our list too, so it is priced there and paid for once (``SHARED``)
QUIET = {"Bluebonnet and Clawson": (1.5, 2, 0, 0, 0), "South 5th": (2.7, 7, 0, 0, 0), "East 2nd": (1.28, 0, 0, 0, 0), "Woodhue": (0.73, 1, 0, 0, 0), "Live Oak and Wilson": (1.51, 1, 1, 0, 0),
         "Medical Parkway to Woodrow": (1.0, 0, 0, 0.9, 0), "Northwest Hills to Jefferson": (2.4, 0, 1, 0, 410), "Merriwood and Lunar": (1.8, 1, 0, 0, 0), "Monroe": (1.65, 0, 0, 0, 0),
         "Tisdale to Grover": (2.3, 0, 1, 0.77, 0)}                               # not on the list
# What those cost with everything included, $M: low, likely, high. Slow streets and beacons are what the City's own recent ones came to, in 2026 dollars
WHOLE = {"slow street, a mile": (0.30, 0.45, 0.95), "half closure": (0.03, 0.06, 0.12), "beacon": (0.26, 0.33, 0.46), "protected lane, a mile": (0.25, 0.55, 1.30), "path, a foot": (0.0005, 0.0009, 0.0016)}
LEAST = 50_000
SHARED = {"Bluebonnet and Clawson": [1874]}         # the block of Banister south of Marcy


def blocks() -> pd.DataFrame:
    """Every measured block: what it has, where the money goes, and the price the ranking uses (``rank_usd``)."""
    t = table()
    group, p = cost(t), pd.read_csv(RESEARCH / "unit_prices.csv").set_index("item")["likely"]
    # the City normally repaves from its street budget, so this stays out of the total
    t["repave"] = np.where(t["kind"] == "path", 0, t["length_ft"] * t["width"] / 9 * t["pavement_F"].fillna(0) * (0.11 * p["asphalt"] + p["plane"])) * (1 + p["setup"]) * (1 + p["small"]) * p["office"]
    t = pd.concat([t, group.add_prefix("usd: "), group.sum(axis=1).rename("likely_usd")], axis=1)
    t["rank_usd"] = np.where(t["kind"] == "path", t["miles"] * cr.PATH_PER_MILE * 1e6, t["likely_usd"])
    t.to_parquet(OUT / "blocks.parquet")
    return t


def ranked(units) -> float:
    """Dollars the ranking uses for these blocks: built up block by block for lanes, one flat price a mile for paths."""
    b = pd.read_parquet(OUT / "blocks.parquet", columns=["rank_usd"])["rank_usd"]
    return max(float(b.loc[[str(int(u)) for u in units]].sum()), LEAST)


def quiet(name: str, closures: bool = True) -> float:
    """Dollars the ranking uses for a quiet route, without what ``SHARED`` says it shares."""
    return sum(v[1] * q * 1e6 for (w, v), q in zip(WHOLE.items(), QUIET[name]) if closures or w != "half closure")


def lane_rates() -> pd.Series:
    """Average price of our measured lanes, $M a mile, by kind of lane change (``treatment_class``), and for all of them ("all")."""
    b = pd.read_parquet(OUT / "blocks.parquet", columns=["cls", "kind", "miles", "likely_usd"])
    b = b[(b["kind"] != "path") & b.index.str.isdigit()]
    g = b.groupby(b["cls"].astype(int))[["likely_usd", "miles"]].sum()
    r = g["likely_usd"] / g["miles"] / 1e6
    r.index = r.index.astype(object)
    r["all"] = b["likely_usd"].sum() / b["miles"].sum() / 1e6
    return r


def estimate() -> None:
    """Low, likely and high cost of every ranked and high-cost project, and where the money goes."""
    t = blocks()
    group = t.filter(like="usd: ").rename(columns=lambda c: c[5:])
    flat_quiet = gpd.read_file(RESEARCH / "greenways" / "routes.geojson").set_index("name")["flat_musd"]
    rows = []
    for which, f in (("ranked", "one_list.csv"), ("high cost", "high_cost_projects.csv")):
        for i, r in pd.read_csv(RESEARCH / f).iterrows():
            name = r["name"] if "name" in r.index else r["street"]
            row = {"list": which, "rank": r.get("rank", i + 1), "name": name, "from": r["from"], "to": r["to"], "miles": r["miles"]}
            if pd.notna(r["units"]):
                k = [str(int(u)) for u in str(r["units"]).split()]
                g, b = group.loc[k].sum(), t.loc[k]
                likely, path = max(g.sum(), LEAST), b["kind"] == "path"
                low, high = around(likely, group.loc[b.index[path]].sum().sum() / g.sum())
                rank, flat = ranked(k), b["flat"].sum()
                row |= {"what": ", ".join(f"{w} {b.loc[b['kind'] == c, 'miles'].sum():.1f} mi" for c, w in (("path", "path behind the curb"), ("curb", "lanes with concrete curb"), ("posts", "lanes with posts")) if (b["kind"] == c).any()),
                        "driveways": int(b["driveways"].sum()), "signals": int(b["signals"].sum()), "bus_stops": int(b["bus_stops"].sum()), "repaving_extra_musd": b["repave"].sum() / 1e6}
            else:
                v = {w: np.array(v) * q * 1e6 for (w, v), q in zip(WHOLE.items(), QUIET[name]) if q}
                g = pd.Series({w.split(",")[0]: x[1] for w, x in v.items()})
                if name in SHARED:
                    c = ranked(SHARED[name])
                    v["shared"] = np.array([around(c, 0)[0], c, around(c, 0)[1]])
                    g["protected lane"] = c
                low, likely, high = sum(v.values())
                rank, flat = likely, flat_quiet[name]
                row["what"] = "quiet street"
            top = g.sort_values(ascending=False)
            top = top[top > 0.08 * g.sum()].head(4)
            row |= {"cost_musd": rank / 1e6, "low_musd": max(low, LEAST) / 1e6, "likely_musd": likely / 1e6, "high_musd": high / 1e6, "flat_musd": flat, "main_costs": ", ".join(f"{a} {v / g.sum():.0%}" for a, v in top.items())}
            rows.append(row)
    d = pd.DataFrame(rows)
    d["cost_per_mile"] = d["cost_musd"] / d["miles"]
    f = RESEARCH / "project_costs.csv"
    if f.exists() and "flat_rank" in (old := pd.read_csv(f)):        # where each project stood when every lane had one flat price. Kept from that run, 1 January 2027
        d.insert(2, "flat_rank", old.drop_duplicates(["list", "name", "from"]).set_index(["list", "name", "from"])["flat_rank"].reindex(pd.MultiIndex.from_frame(d[["list", "name", "from"]])).astype("Int64").to_numpy())
    d.round(3).to_csv(f, index=False)
    print(d.groupby("list")[["flat_musd", "cost_musd", "low_musd", "likely_musd", "high_musd"]].sum().round(1))


def check() -> None:
    """Price City projects the way we price ours, and compare with what the City recorded, in 2026 dollars, and with one flat price a mile."""
    k, t = known(), table()
    t = t[t.index.isin(k.index)]
    r = k.loc[t.index, ["name", "kind", "miles", "sides", "year", "cost_usd", "use"]].copy()
    r["recorded_2026"] = r["cost_usd"] * 1.04 ** (2026 - r["year"].clip(upper=2026))
    r["ours"] = cost(t).sum(axis=1)
    r["flat"] = np.where(r["kind"] == "path", 3.0 * r["sides"], 0.6) * r["miles"] * 1e6          # $6M a mile for both sides, or $0.6M for lanes
    r["ours_over_recorded"], r["flat_over_recorded"] = r["ours"] / r["recorded_2026"], r["flat"] / r["recorded_2026"]
    for c in ("recorded_2026", "ours", "flat"):
        r[c + "_per_mile"] = r[c] / r["miles"]
    r.round(3).sort_values(["kind", "recorded_2026_per_mile"]).to_csv(RESEARCH / "project_costs_check.csv")
    print(r.assign(recorded=r["recorded_2026_per_mile"] / 1e6, ours_mi=r["ours_per_mile"] / 1e6)[["name", "kind", "use", "sides", "recorded", "ours_mi", "ours_over_recorded"]].round(2).to_string())
    low, high = around(r["ours"], r["kind"] == "path")
    for what, k in (("lanes", r["kind"] != "path"), ("lanes, best records only", (r["kind"] != "path") & (r["use"] == "A")), ("paths", r["kind"] == "path")):
        for who in ("flat", "ours"):
            x = np.log(r.loc[k, f"{who}_over_recorded"])
            rate = np.corrcoef(np.log(r.loc[k, f"{who}_per_mile"]), np.log(r.loc[k, "recorded_2026_per_mile"]))[0, 1]
            print(f"{what}, {who}: {k.sum()} projects, middle ratio {np.exp(x.median()):.2f}, typical miss {np.exp(x.abs().median()):.2f} times, spread {x.std():.2f}, goes with the real cost a mile {rate:.2f}")
        print(f"   inside our low to high: {(r['recorded_2026'].between(low, high) & k).sum()}")


if __name__ == "__main__":
    step, *arg = sys.argv[1:] or ["estimate"]
    if step == "measure":
        measure(*map(int, (arg or ["0/1"])[0].split("/")))
    else:
        {"prices": prices, "match": match, "fetch": fetch, "estimate": estimate, "check": check}[step]()
