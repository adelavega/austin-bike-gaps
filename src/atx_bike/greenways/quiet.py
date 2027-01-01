"""How quiet is each street? Cars per day, speed and comfort facts for every network edge.

Run from the repo root:

    PYTHONPATH=src .venv/bin/python -m atx_bike.greenways.quiet download   # City and TxDOT counts, speed studies, devices
    PYTHONPATH=src .venv/bin/python -m atx_bike.greenways.quiet routes     # simple car assignment (about 15 minutes, one core)
    PYTHONPATH=src .venv/bin/python -m atx_bike.greenways.quiet build      # features, model, tests, quiet_edges.parquet

What is measured
    - Weekday car counts with speeds on about 290 mostly local streets: City speed studies, May 2021 and May-September 2023.
    - One-day counts at about 1,650 places on all kinds of streets, done in 2010 and again in 2015 (saturation counts).
What is modeled
    - Cars per day everywhere else. The main input is a yearly traffic estimate for each OpenStreetMap piece that the City
      holds for Travis County (2022 and 2023). Its maker is not named. It looks like it comes from vehicle location data.
      It runs low, so it is scaled to the City's own 2021 and 2023 counts. A simple car assignment fills the places it misses.
    - 85th-percentile speed, from the City speed studies.
Not used
    - TxDOT's traffic number for local streets: it is a filler (195 or 204 on four of five local street records).
      The network's `aadt` column carries it.
Needs, besides `download`: data/raw/greenways/osm_barrier_nodes.parquet for gates (optional) and the usual processed network.

Output: data/outputs/greenways/quiet_edges.parquet, one row per edge_id. Counts are cars per day on a weekday, both
directions together (one direction on a divided street or a one-way street).
"""

from __future__ import annotations

import difflib
import json
import re
import subprocess
import sys
import time
import urllib.parse as up
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "data/raw/greenways"
CACHE = RAW / "quiet_cache"
OUT = ROOT / "data/outputs/greenways"
MASTER = ROOT / "data/outputs/prioritization/austin_master_edges_with_moped.parquet"
ARC = "https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services/"
CRS = 32614

STREET = ["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street",
          "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"]
BIG = ["motorway", "trunk", "primary", "secondary", "motorway_link", "trunk_link", "primary_link", "secondary_link"]
SMALL = ["residential", "living_street", "unclassified", "tertiary"]
PATHS = ["path", "cycleway", "footway", "pedestrian", "bridleway", "track"]

# class limits, cars per day. Vancouver's target for a local street bikeway is under 500. NACTO's bicycle boulevard pages prefer
# under 1,500 and allow up to 3,000 only on limited stretches.
QUIET_CUTS = [(500, "very_quiet"), (1500, "quiet"), (3000, "borderline"), (np.inf, "busy")]

LAYERS = [  # service, layer, file, fields
    ("traffic_counts", 0, "counts_city_2010_saturation", "*"),
    ("traffic_counts", 1, "counts_city_2013_annual", "*"),
    ("Traffic_Count_Location", 0, "count_locations_city_no_totals", "*"),
    ("Traffic_Impact_Analysis_Traffic_Counts", 0, "counts_tia", "*"),
    ("TXDOT_2015_Saturation_Counts", 0, "counts_txdot_2015_saturation", "*"),
    ("TXDOT_2015_AADT_Counts", 0, "counts_txdot_2015_aadt", "*"),
    ("TIA_Intersection_Volumes", 0, "tia_intersection_volumes", "*"),
    ("TRANSPORTATION_local_area_traffic_management", 0, "calming_devices", "*"),
    ("SpeedManagement_LocationsWithAttachments", 0, "speed_study_locations", "*"),
    ("speed_mgmt_program_map", 1, "speed_study_limits_2020", "OBJECTID,road_name,street_lev,max_85th,F85thSpeed,studylocat,LATM30"),
    ("CSD_Living_Streets_Viability_FME", 0, "living_streets_viability",
     "SEGMENT_ID,FULL_STREET_NAME,PAVEMENT_WIDTH,SPEED_LIMIT,STREET_LEVEL,ONE_WAY,MAINTENANCE_AGENCY,CAPMETRO_ROUTE,"
     "HS_PS_EXCLUSION_ZONE,NBP_EXCLUSION_ZONE,THRU_LANE_COUNT,TOTAL_LANE_COUNT,ROAD_CLASS"),
    ("Traffic_Count_Data_Collection_Requests_Non_Edit", 0, "count_requests", "*"),
    ("aadt_2023_travis", 0, "aadt_2023_travis_links", "*"),
    ("aadt_2022_travis", 0, "aadt_2022_travis_links", "*"),
    ("Comprehensive_Transportation_Network_Maint_Non_Edit_View", 0, "ctn_full",
     "SEGMENT_ID,FULL_STREET_NAME,LINE_TYPE,FACILITY_TYPE,ONE_WAY,CTM_BUILT_STATUS,SPEED_LIMIT,THRU_LANE_COUNT,TOTAL_LANE_COUNT,"
     "STREET_LEVEL,MAINTENANCE_AGENCY,ROAD_CLASS,PAVEMENT_WIDTH,SLOPE,BIKE_MAP_GRADE,BIKE_LEVEL_OF_COMFORT"),
    ("Land_Spot_Elevations_Year_2003", 0, "spot_elevations_2003", "ELEVATION,FEATURE_CODE"),
    ("School_Zones", 0, "school_zones", "*"),
]


# ---------------------------------------------------------------- download

def _get(url: str) -> dict:
    last = None
    for i in range(4):
        r = subprocess.run(["curl", "-s", "--compressed", "--max-time", "90", url], capture_output=True).stdout
        try:
            d = json.loads(r)
            if "error" not in d:
                return d
            last = d
        except json.JSONDecodeError:
            last = r[:200]
        time.sleep(1 + i)
    raise RuntimeError(f"{url} {last}")


def _layer(service: str, layer: int, name: str, fields: str, page: int = 2000) -> None:
    path = RAW / f"{name}.parquet"
    if path.exists():
        return
    feats: list = []
    while True:
        q = up.urlencode(dict(where="1=1", outFields=fields, outSR=4326, f="geojson", resultOffset=len(feats), resultRecordCount=page))
        d = _get(f"{ARC}{up.quote(service)}/FeatureServer/{layer}/query?{q}")
        x = d.get("features", [])
        feats += x
        more = d.get("exceededTransferLimit") or d.get("properties", {}).get("exceededTransferLimit")
        if not x or (len(x) < page and not more):
            break
    gpd.GeoDataFrame.from_features(feats, crs=4326).to_parquet(path)
    print(name, len(feats))


def download() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    for args in LAYERS:
        _layer(*args)
    # one spreadsheet per direction per 2023 speed study
    d = RAW / "speed_studies_xlsx"
    d.mkdir(exist_ok=True)
    svc, att = "SpeedManagement_LocationsWithAttachments", []
    for lo in range(0, 400, 50):
        q = up.quote(f"OBJECTID>={lo} AND OBJECTID<{lo + 50}")
        for g in _get(f"{ARC}{svc}/FeatureServer/0/queryAttachments?definitionExpression={q}&f=json").get("attachmentGroups", []):
            att += [(g["parentObjectId"], a["id"], a["name"], a["size"], a["contentType"]) for a in g["attachmentInfos"]]
    (d / "index.json").write_text(json.dumps(att))
    for oid, aid, *_ in att:
        f = d / f"{oid}_{aid}.xlsx"
        if not f.exists():
            subprocess.run(["curl", "-s", "--max-time", "60", "-o", str(f), f"{ARC}{svc}/FeatureServer/0/{oid}/attachments/{aid}"])
    print("speed study sheets", len(att))


# ---------------------------------------------------------------- counts

SUFFIX = (r"\b(street|st|drive|dr|lane|ln|road|rd|avenue|ave|av|boulevard|blvd|court|ct|circle|cir|cv|cove|parkway|pkwy|trail|trl|tr|"
          r"way|wy|place|pl|terrace|ter|loop|lp|path|bend|bnd|pass|run|hwy|highway|north|south|east|west|n|s|e|w|nb|sb|eb|wb|bd)\b")


def norm(s) -> str:
    """Street name without type, direction or punctuation."""
    s = re.sub(r"[.'’]", "", str(s).lower().replace("&", " and "))
    s = re.sub(r"(\d+)(st|nd|rd|th)\b", r"\1", s)
    s = re.sub(r"[^a-z0-9]", "", re.sub(SUFFIX, " ", s))
    return "" if s in ("nan", "none") else s


def street_of(label) -> str:
    """'Duke Ave East of Rutgers Ave' -> 'duke'."""
    s = re.sub(r"\b(Bet\.?|b/w)\s", " between ", str(label), flags=re.I)
    s = re.sub(r"\b([NSEW]) of\b", " south of ", s, flags=re.I)
    s = re.sub(r"(?<=[a-z])(Ln|Dr|St|Rd)\b", r" \1", s)
    return norm(re.split(r"\s(?:(?:north|south|east|west)\s+of|between|near|at)\b", s, maxsplit=1, flags=re.I)[0])


def same_name(a, b) -> bool:
    if not isinstance(a, str) or not isinstance(b, str) or not a or not b:
        return False
    return a == b or (min(len(a), len(b)) >= 5 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.82)


def parse_speed_sheets() -> pd.DataFrame:
    """Hourly speed bins from the 2023 City sheets: 24-hour volume, 85th percentile, share over 25 and 30 mph."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    d = RAW / "speed_studies_xlsx"
    rows = []
    for oid, aid, name, *_ in json.loads((d / "index.json").read_text()):
        z = zipfile.ZipFile(d / f"{oid}_{aid}.xlsx")
        ss = ["".join(t.text or "" for t in si.iter(ns + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(ns + "si")]
        rv: dict = {}
        for c in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(ns + "c"):
            v = c.find(ns + "v")
            if v is None or v.text is None:
                continue
            col, row = re.match(r"([A-Z]+)(\d+)", c.get("r")).groups()
            rv.setdefault(int(row), {})[col] = ss[int(v.text)] if c.get("t") == "s" else v.text
        vals = [v for r in rv.values() for v in r.values()]
        pick = lambda k: next((v[len(k):].strip() for v in vals if v.startswith(k)), None)
        bins = np.zeros(13)
        for r in range(11, 35):
            bins += [float(rv.get(r, {}).get(chr(66 + i), 0) or 0) for i in range(13)]
        v85 = next((float([x for x in r.values() if re.fullmatch(r"\d+(\.\d+)?", x)][2]) for r in rv.values() if "Speed" in r.values()), np.nan)
        rows.append(dict(oid=oid, label=pick("Location:"), date=pick("Start Date:"), dir=pick("Direction:"), vol=bins.sum(), v85=v85,
                         p25=bins[3:].sum() / bins.sum(), p30=bins[4:].sum() / bins.sum()))
    return pd.DataFrame(rows)


def load_counts() -> gpd.GeoDataFrame:
    """All counts as one table: count (two-way cars per day), source, year, v85, matched edge_id."""
    rd = lambda f: gpd.read_parquet(RAW / f"{f}.parquet").to_crs(CRS)

    def num(g, col, src, yr):
        o = gpd.GeoDataFrame(dict(count=pd.to_numeric(g[col], errors="coerce"), source=src, year=yr), geometry=g.geometry, crs=g.crs)
        return o[o["count"] > 0]

    parts = [num(rd("counts_city_2010_saturation"), "SATURATION_TRAFFIC_COUNTS", "saturation_2010", 2010),
             num(rd("counts_txdot_2015_saturation"), "F2015_TRAF", "saturation_2015", 2015),
             num(rd("counts_city_2013_annual"), "ANNUAL_TRAFFIC_COUNTS", "annual_2013", 2013),
             num(rd("counts_txdot_2015_aadt"), "AADT_Count", "annual_2015", 2015)]
    t = rd("counts_tia")
    t["yr"] = pd.to_datetime(t.START_DATE, unit="ms").dt.year
    s = t[t.yr == 2021]
    a = pd.DataFrame(dict(label=s.DATA_FILE, v1=s.NB_EB, v2=s.SB_WB, v85=s.SPEED_85_PERCENT, v50=s.SPEED_50_PERCENT, yr=2021,
                          source="speed_study_2021", geometry=s.geometry))
    d = parse_speed_sheets().merge(rd("speed_study_locations").rename(columns={"OBJECTID": "oid"})[["oid", "geometry"]], on="oid")
    f = d.dir.str[0].isin(["N", "E"])
    b = pd.DataFrame(dict(label=d.label, v1=np.where(f, d.vol, np.nan), v2=np.where(f, np.nan, d.vol), v85=d.v85, v50=np.nan, p25=d.p25,
                          p30=d.p30, yr=pd.to_datetime(d.date, errors="coerce").dt.year, source="speed_study_2023", geometry=d.geometry))
    a = pd.concat([a, b], ignore_index=True)
    a["key"] = a.label.map(street_of)
    xy = np.c_[[p.x for p in a.geometry], [p.y for p in a.geometry]]
    grp = np.full(len(a), -1)
    for i in range(len(a)):
        if grp[i] < 0:
            near = (np.hypot(*(xy - xy[i]).T) < 120) & [same_name(a.key[i], k) for k in a.key] & (grp < 0) & (a.source == a.source[i]).values
            near[i] = True
            grp[near] = i
    rows = []
    for _, x in a.groupby(grp):
        n1, n2 = x.v1.notna().any(), x.v2.notna().any()
        if not (n1 or n2):
            continue
        v, w = x.v1.mean(), x.v2.mean()
        k = x.v1.fillna(x.v2).fillna(0) + 1
        avg = lambda c: np.average(x[c].dropna(), weights=k[x[c].notna()]) if x[c].notna().any() else np.nan
        rows.append(dict(count=v + w if n1 and n2 else 2 * np.nansum([v, w]), source=x.source.iloc[0], year=x.yr.iloc[0],
                         label=x.label.iloc[0], key=x.key.iloc[0], both_ways=n1 and n2, v85=avg("v85"), v50=avg("v50"), p25=avg("p25"), p30=avg("p30"),
                         geometry=shapely.Point(xy[x.index].mean(axis=0))))
    parts.append(gpd.GeoDataFrame(rows, geometry="geometry", crs=CRS))
    c = pd.concat(parts, ignore_index=True)

    e = gpd.read_parquet(MASTER, columns=["edge_id", "name", "highway", "in_austin_fp", "is_dual_carriageway", "ctn_full_street_name", "coa_full_street_name", "geometry"])
    e = e[e.highway.isin(STREET)].reset_index(drop=True)
    k1, k2 = e.name.map(norm).values, e.coa_full_street_name.fillna(e.ctn_full_street_name).map(norm).values
    q, k = shapely.STRtree(e.geometry.values).query(c.geometry.values, predicate="dwithin", distance=60)
    m = pd.DataFrame(dict(q=q, k=k, d=shapely.distance(c.geometry.values[q], e.geometry.values[k]), key=c.key.values[q], n1=k1[k], n2=k2[k]))
    # named studies must match the street name; unnamed points take the nearest street within 15 m
    m["ok"] = [(same_name(a, x) or same_name(a, y)) if isinstance(a, str) and a else dd < 15 for a, x, y, dd in zip(m.key, m.n1, m.n2, m.d)]
    best = m[m.ok].sort_values("d").drop_duplicates("q").set_index("q")
    alt = m.join(best[["n1", "d"]].rename(columns={"n1": "bn", "d": "bd"}), on="q").query("n1 != bn").groupby("q").d.min()
    c["edge_id"] = -1
    c.loc[best.index, "edge_id"] = e.edge_id.values[best.k]
    c["match_m"] = best.d
    c["ambiguous"] = c.key.isna() & ((alt.reindex(c.index) - c.match_m) < 8)  # a cross street is almost as close
    return c.merge(e[["edge_id", "name", "highway", "in_austin_fp", "is_dual_carriageway"]], on="edge_id", how="left")


# ---------------------------------------------------------------- street facts

def _bearing_at(g, p):
    t, n = shapely.line_locate_point(g, p), shapely.length(g)
    v = (shapely.get_coordinates(shapely.line_interpolate_point(g, np.clip(t + 5, 0, n)))
         - shapely.get_coordinates(shapely.line_interpolate_point(g, np.clip(t - 5, 0, n))))
    return np.arctan2(v[:, 1], v[:, 0])


def match_lines(e: gpd.GeoDataFrame, lines: gpd.GeoDataFrame, dist: float, same: np.ndarray | None = None, bonus=None) -> pd.DataFrame:
    """For each edge midpoint, the closest roughly parallel line. `bonus(q, k)` returns True where names or ids agree."""
    mid = shapely.line_interpolate_point(e.geometry.values, 0.5, normalized=True)
    q, k = shapely.STRtree(lines.geometry.values).query(mid, predicate="dwithin", distance=dist)
    d = shapely.distance(mid[q], lines.geometry.values[k])
    ang = np.abs(np.sin(_bearing_at(e.geometry.values[q], mid[q]) - _bearing_at(lines.geometry.values[k], mid[q])))
    b = bonus(q, k) if bonus else np.zeros(len(q), bool)
    m = pd.DataFrame(dict(q=q, k=k, d=d, same=b, s=d + 20 * ang - 20 * b))[b | ((ang < 0.35) & (d < dist * 0.67))]
    return m.sort_values("s").drop_duplicates("q").set_index("q")


def edge_facts() -> pd.DataFrame:
    """Traffic estimate, width, slope, calming, one-way, private, school for each car-carrying edge."""
    cols = ["edge_id", "osm_id", "u", "v", "highway", "service", "access", "bicycle", "oneway", "oneway_bicycle", "cycleway", "cycleway_left", "cycleway_right",
            "cycleway_both", "name", "length_m", "effective_speed_mph", "effective_lanes", "asmp_street_level", "ctn_slope", "ctn_pavement_width", "txdot_adt_cur",
            "txdot_f_system", "bridge", "tunnel", "coa_full_street_name", "facility_existing", "in_austin_fp", "is_dual_carriageway", "geometry"]
    e = gpd.read_parquet(MASTER, columns=cols)
    e = e[e.highway.isin(STREET + ["service"])].reset_index(drop=True)
    x0 = lambda f: gpd.read_parquet(RAW / f"{f}.parquet").to_crs(CRS).explode(index_parts=False).reset_index(drop=True)

    for y in (2022, 2023):
        a = x0(f"aadt_{y}_travis_links")
        a = a[a.length > 0].reset_index(drop=True)
        m = match_lines(e, a, 12, bonus=lambda q, k: e.osm_id.values[q] == a.osm_id.values[k])
        e.loc[m.index, f"link{y}"] = a.aadt.values[m.k].astype(float)
    # TxDOT writes the same number on thousands of local streets: treat any number used on 40+ local records as filler
    inv = pd.read_parquet(ROOT / "data/raw/txdot/roadway_inventory.parquet", columns=["ADT_CUR", "F_SYSTEM"])
    vc = inv[inv.F_SYSTEM == 7].ADT_CUR.value_counts()
    filler = vc.index[vc >= 40]
    e["txdot"] = e.txdot_adt_cur.where(~e.txdot_adt_cur.isin(filler))

    c = x0("ctn_full")
    c = c[(c.LINE_TYPE != "Off-Street") & (c.length > 0)].reset_index(drop=True)
    en, cn = e.name.map(norm).values, c.FULL_STREET_NAME.map(norm).values
    m = match_lines(e, c, 15, bonus=lambda q, k: (en[q] == cn[k]) & (en[q] != ""))
    g = lambda col: pd.Series(c[col].values[m.k], index=m.index)
    w = pd.to_numeric(g("PAVEMENT_WIDTH"), errors="coerce")
    e["width_ft"] = w.where(w.between(8, 120)).reindex(e.index).fillna(e.ctn_pavement_width)
    e["ctn_slope"] = pd.to_numeric(g("SLOPE"), errors="coerce").reindex(e.index).fillna(e.ctn_slope)
    e["agency"] = g("MAINTENANCE_AGENCY").reindex(e.index)
    e["level"] = e.asmp_street_level.fillna(pd.to_numeric(g("STREET_LEVEL"), errors="coerce").where(lambda s: s <= 5).reindex(e.index))

    e["slope_pct"] = slopes(e)

    # calming devices still in place, within 12 m of the edge and on the same street
    d = gpd.read_parquet(RAW / "calming_devices.parquet").to_crs(CRS)
    d = d[(d.STATUS == "ACTIVE") & (d.DEVICE_TYPE != "PEDESTRIAN_ISLAND")].reset_index(drop=True)
    small = e[e.highway.isin(STREET)]
    q, k = shapely.STRtree(small.geometry.values).query(d.geometry.values, predicate="dwithin", distance=15)
    dn = d.DEVICE_STREET.map(norm).values
    h = pd.DataFrame(dict(q=q, i=small.index.values[k], d=shapely.distance(d.geometry.values[q], small.geometry.values[k]),
                          nm=[same_name(a, b) for a, b in zip(dn[q], en[small.index.values[k]])]))
    h = h.assign(s=h.d - 15 * h.nm).sort_values("s").drop_duplicates("q")
    h["bump"] = d.DEVICE_TYPE.values[h.q]
    e["calming_count"] = h.groupby("i").size().reindex(e.index).fillna(0).astype(int)
    e["humps"] = h[h.bump.isin(["SPEED_CUSHION", "SPEED_HUMP", "SPEED_TABLE"])].groupby("i").size().reindex(e.index).fillna(0).astype(int)

    contra = pd.concat([e[x].astype(str).str.contains("opposite") for x in ["cycleway", "cycleway_left", "cycleway_right", "cycleway_both"]], axis=1).any(axis=1)
    e["oneway_no_bike"] = e.oneway.isin(["yes", "-1"]) & ~(e.oneway_bicycle == "no") & ~contra & ~e.is_dual_carriageway

    gates = gpd.read_parquet(RAW / "osm_barrier_nodes.parquet").to_crs(CRS) if (RAW / "osm_barrier_nodes.parquet").exists() else None
    priv = e.access.isin(["private", "no"]) | (e.agency == "Private")
    e["gate"] = False
    if gates is not None:
        gg = gates[gates.barrier.isin(["gate", "lift_gate", "swing_gate", "sliding_gate"]) & ~gates.bicycle.isin(["yes", "designated", "permissive"])]
        q, k = shapely.STRtree(e.geometry.values).query(gg.geometry.values, predicate="dwithin", distance=0.5)
        e.loc[np.unique(k), "gate"] = True
    e["gated_private"] = priv | e.gate

    z = gpd.read_parquet(RAW / "school_zones.parquet").to_crs(CRS)
    z = z[z.geometry.notna()]
    sc = gpd.read_parquet(ROOT / "data/raw/coa/schools.parquet").to_crs(CRS)
    e["school"] = False
    e.loc[np.unique(shapely.STRtree(e.geometry.values).query(z.geometry.values, predicate="dwithin", distance=8)[1]), "school"] = True
    e.loc[np.unique(shapely.STRtree(e.geometry.values).query(sc.geometry.values, predicate="dwithin", distance=90)[1]), "school"] = True

    # straightness: length of the edge and its same-name neighbours without a bend is hard to get; use end-to-end over length
    p0, p1 = shapely.get_point(e.geometry.values, 0), shapely.get_point(e.geometry.values, -1)
    e["straight"] = shapely.distance(p0, p1) / np.maximum(e.length_m, 1)
    comp = street_components(e)
    e["street_id"] = comp
    e["street_len"] = e.groupby("street_id").length_m.transform("sum")
    bign = set(e.u[e.highway.isin(BIG)]) | set(e.v[e.highway.isin(BIG)])
    t = pd.concat([e[["street_id", "u"]].rename(columns={"u": "n"}), e[["street_id", "v"]].rename(columns={"v": "n"})]).drop_duplicates()
    e["big_ends"] = e.street_id.map(t[t.n.isin(bign)].groupby("street_id").size()).fillna(0)
    return e


def street_components(e: pd.DataFrame) -> np.ndarray:
    """Connected pieces with the same street name are one street."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    nm = e.name.map(norm).values
    x = pd.concat([pd.DataFrame(dict(i=e.index, n=e.u.values, nm=nm)), pd.DataFrame(dict(i=e.index, n=e.v.values, nm=nm))])
    x = x[x.nm != ""].sort_values(["nm", "n"])
    same = (x.nm.values[1:] == x.nm.values[:-1]) & (x.n.values[1:] == x.n.values[:-1])
    a, b = x.i.values[1:][same], x.i.values[:-1][same]
    return connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(len(e), len(e))), directed=False)[1]


def slopes(e: gpd.GeoDataFrame, step: float = 60) -> np.ndarray:
    """Steepest ~60 m stretch of each edge, percent, from the City's 170,000 spot elevations (2003)."""
    from scipy.interpolate import LinearNDInterpolator
    from scipy.spatial import cKDTree
    s = gpd.read_parquet(RAW / "spot_elevations_2003.parquet").to_crs(CRS)
    z = pd.to_numeric(s.ELEVATION, errors="coerce").values
    ok = (z > 350) & (z < 1500)
    xy = np.c_[s.geometry.x, s.geometry.y][ok]
    f, tree = LinearNDInterpolator(xy, z[ok] * 0.3048), cKDTree(xy)
    L = np.maximum(e.geometry.length.values, 0.1)
    n = np.maximum(np.round(L / step), 1).astype(int)
    i = np.repeat(np.arange(len(L)), n + 1)
    k = np.concatenate([np.arange(j + 1) for j in n])
    pt = shapely.get_coordinates(shapely.line_interpolate_point(e.geometry.values[i], k / n[i] * L[i]))
    h = f(pt)
    h[tree.query(pt)[0] > 120] = np.nan
    same = i[1:] == i[:-1]
    # short pieces: divide by at least 40 m, so a small height error does not look like a hill
    gr = (np.abs(np.diff(h)) / np.maximum(L[i[1:]] / n[i[1:]], 40))[same] * 100
    out = pd.Series(gr).groupby(i[1:][same]).max().reindex(range(len(L))).values
    return np.where((out > 30) | e.bridge.notna().values | e.tunnel.notna().values, np.nan, out)


# ---------------------------------------------------------------- simple car assignment

FREE_MPH = dict(motorway=62, trunk=48, primary=34, secondary=31, tertiary=25, unclassified=22, residential=18, living_street=12, service=9,
                motorway_link=38, trunk_link=30, primary_link=25, secondary_link=22, tertiary_link=20)
# car trips per home per day (both ways), and how fast interest falls with minutes away, by purpose. Round numbers, not fitted.
PURPOSE = dict(work=(1.7, 14.0), shop=(3.0, 5.5), school=(0.8, 3.5), other=(1.0, 8.0), visit=(0.9, 6.0))
SHARE = dict(work=0.25, shop=0.35, school=0.12, other=0.13, visit=0.15)


def _car_graph():
    e = gpd.read_parquet(MASTER, columns=["edge_id", "u", "v", "highway", "service", "access", "oneway", "length_m", "effective_speed_mph", "asmp_street_level",
                                          "obs_allspeed", "obs_pmallspeed", "geometry"])
    e = e[e.highway.isin(STREET + ["service"]) & ~e.service.isin(["parking_aisle", "driveway", "drive-through", "emergency_access"])].reset_index(drop=True)
    n = pd.read_parquet(ROOT / "data/processed/austin_network_nodes.parquet", columns=["node_id", "is_signalized"])
    ids = np.unique(np.r_[e.u.values, e.v.values])
    ui, vi = np.searchsorted(ids, e.u.values), np.searchsorted(ids, e.v.values)
    sig = np.isin(ids, n.node_id[n.is_signalized].values)
    big = e.highway.isin(BIG).values | (e.asmp_street_level >= 3).fillna(False).values
    base = e.highway.map(FREE_MPH).values.astype(float)
    mid = e.highway.isin(["tertiary", "secondary", "primary"]).values
    base[mid] = np.clip(0.78 * e.effective_speed_mph.fillna(30).values[mid], 18, 45)
    obs, pm = e.obs_allspeed.values.astype(float), e.obs_pmallspeed.values.astype(float)
    off = np.where(np.isfinite(obs) & big, obs, base)
    peak = np.where(np.isfinite(pm) & big, pm, np.where(big, base * 0.85, base))
    deg = np.bincount(np.r_[ui, vi], minlength=len(ids))
    L = e.length_m.values

    def cost(mph, wait):  # seconds; signals cost `wait` from a small street and half that along a big one; 4 s at other corners
        at = lambda x: np.where(sig[x], np.where(big, wait * 0.5, wait), np.where((deg[x] >= 3) & ~big, 4.0, 0))
        t = L / (mph * 0.44704)
        return t + at(vi), t + at(ui)

    ow = e.oneway.values.astype(object)
    fw = ~(ow == "-1")
    bw = ~((ow == "yes") | ((ow != "no") & e.highway.isin(["motorway", "motorway_link"]).values))
    return e, ids, ui, vi, big, cost(off, 14), cost(peak, 26), e.access.isin(["private", "no"]).values, fw, bw


def _demand(e):
    """Census homes (2020) and jobs (2024) by block, spread over the block's streets by length, mostly onto small streets for homes."""
    b = gpd.read_parquet(ROOT / "data/raw/census/census_blocks_2020_austin.parquet").to_crs(CRS)
    w = pd.read_parquet(ROOT / "data/raw/census/lodes_wac_2024_austin.parquet").rename(columns={"geoid20": "GEOID20"})
    b["GEOID20"], w["GEOID20"] = b.GEOID20.astype(str), w.GEOID20.astype(str)
    b = b.merge(w, on="GEOID20", how="left").fillna({c: 0 for c in w.columns if c != "GEOID20"})
    fh = dict(residential=1, living_street=1, unclassified=0.8, tertiary=0.5, secondary=0.1, primary=0.05, service=0.25)
    fj = dict(residential=0.15, living_street=0.3, unclassified=0.8, tertiary=0.8, secondary=1, primary=1, service=0.5)
    cand = np.where(e.highway.isin(list(fh)))[0]
    mids = shapely.line_interpolate_point(e.geometry.values[cand], 0.5, normalized=True)
    tr = shapely.STRtree(mids)
    q, k = tr.query(b.geometry.values, predicate="dwithin", distance=20)
    hw, L = pd.Series(e.highway.values[cand[k]]), e.length_m.values[cand[k]]
    out = {}
    for name, col, fac in [("home", "HOUSING20", fh), ("jobs", "workplace_jobs", fj), ("retail", "retail_jobs", fj), ("food", "food_hosp_jobs", fj),
                           ("edu", "education_jobs", fj), ("health", "healthcare_jobs", fj)]:
        ww = L * hw.map(fac).values
        s = np.bincount(q, ww, minlength=len(b))
        ev = np.zeros(len(e))
        np.add.at(ev, cand[k], b[col].values[q] * ww / np.maximum(s[q], 1e-9))
        miss = (s == 0) & (b[col].values > 0)
        if miss.any():
            np.add.at(ev, cand[tr.nearest(shapely.centroid(b.geometry.values[miss]))], b[col].values[miss])
        out[name] = ev
    return out


def _tree_code():
    from numba import njit

    @njit
    def tree_edges(pred, indptr, indices, data, eid, pe, big, big_pe):
        for x in range(len(pred)):
            p = pred[x]
            pe[x], big_pe[x] = -1, 0
            if p < 0:
                continue
            best = 1e18
            for j in range(indptr[p], indptr[p + 1]):
                if indices[j] == x and data[j] < best:
                    best, pe[x] = data[j], eid[j]
            if pe[x] >= 0:
                big_pe[x] = big[pe[x]]

    @njit
    def push(dist, pred, prod, big_pe, pe, f_tot, f_thr, order):
        """Push trips down the tree to the root. A trip is 'through' on a small street if it used a big street before and will again."""
        n = len(dist)
        own, came = prod.copy(), np.zeros(n)
        ahead = np.zeros(n, np.uint8)
        for i in range(n):
            x = order[i]
            if not np.isfinite(dist[x]):
                break
            if pred[x] >= 0:
                ahead[x] = ahead[pred[x]] or big_pe[x]
        for i in range(n - 1, -1, -1):
            x = order[i]
            p = pred[x]
            if not np.isfinite(dist[x]) or p < 0:
                continue
            k, tot = pe[x], own[x] + came[x]
            if tot <= 0:
                continue
            f_tot[k] += tot
            if big_pe[x]:
                came[p] += tot
            else:
                if ahead[p]:
                    f_thr[k] += came[x]
                own[p] += own[x]
                came[p] += came[x]
    return tree_edges, push


def routes(n_dest: int = 2400) -> None:
    """Every home sends trips to 2,400 sampled places by its quickest route; half the runs use rush-hour speeds. Saves cars per street piece."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import dijkstra
    tree_edges, push = _tree_code()
    rng = np.random.default_rng(7)
    e, ids, ui, vi, big, co, cp, priv, fw, bw = _car_graph()
    n, m = len(ids), len(e)
    dm = _demand(e)
    node = lambda x: np.bincount(ui, x / 2, minlength=n) + np.bincount(vi, x / 2, minlength=n)
    H = node(dm["home"])
    att = dict(work=node(dm["jobs"]), shop=node(dm["retail"] + dm["food"]), school=node(dm["edu"]), other=node(dm["health"] + 0.3 * dm["jobs"]), visit=H)
    f_tot, f_thr, big8 = np.zeros(m), np.zeros(m), big.astype(np.uint8)
    pe, bp = np.zeros(n, np.int64), np.zeros(n, np.uint8)

    def tree(i, dest, seed):
        c = co if i % 2 == 0 else cp
        nz = np.exp(np.random.default_rng(seed).normal(0, 0.13, m))  # people do not all judge time the same way
        af, ab = c[0] * nz + 120.0 * priv, c[1] * nz + 120.0 * priv
        a, b = np.r_[ui[fw], vi[bw]], np.r_[vi[fw], ui[bw]]
        w, ed = np.r_[af[fw], ab[bw]], np.r_[np.where(fw)[0], np.where(bw)[0]]
        if (i // 2) % 2 == 0:  # half the trips go to the place, half come home from it
            a, b = b, a
        o = np.lexsort((w, b, a))
        a, b, w, ed = a[o], b[o], w[o], ed[o]
        k = np.r_[True, (a[1:] != a[:-1]) | (b[1:] != b[:-1])]
        a, b, w, ed = a[k], b[k], w[k], ed[k]
        M = csr_matrix((w, b, np.r_[0, np.cumsum(np.bincount(a, minlength=n))]), shape=(n, n))
        dist, pred = dijkstra(M, indices=dest, return_predecessors=True, limit=3600)
        return M, ed, dist, pred

    for pur, (rate, tau) in PURPOSE.items():
        K, A = int(n_dest * SHARE[pur]), att[pur]
        dest, seeds = rng.choice(n, K, p=A / A.sum()), rng.integers(1 << 31, size=K)
        pull = lambda dist: np.where(np.isfinite(dist), np.exp(-dist / 60 / tau), 0)
        den = np.zeros(n)
        for i in range(K):
            den += pull(tree(i, dest[i], seeds[i])[2])
        prod = np.where(den > 0, H * rate / np.maximum(den, 1e-300), 0)
        for i in range(K):
            M, ed, dist, pred = tree(i, dest[i], seeds[i])
            tree_edges(pred, M.indptr, M.indices, M.data, ed, pe, big8, bp)
            push(dist, pred, prod * pull(dist), bp, pe, f_tot, f_thr, np.argsort(dist))
        print(pur, K, flush=True)
    pd.DataFrame(dict(edge_id=e.edge_id, load=f_tot, load_thru=f_thr, home=dm["home"], jobs=dm["jobs"], retail=dm["retail"] + dm["food"], edu=dm["edu"], big=big)
                 ).to_parquet(CACHE / "car_loads.parquet")


# ---------------------------------------------------------------- model

def features(e: pd.DataFrame) -> pd.DataFrame:
    lg = lambda x, lo: np.log(np.clip(np.asarray(x, float), lo, None))
    f = pd.DataFrame(index=e.index)
    link = np.exp(pd.concat([pd.Series(lg(e.link2022, 10), e.index).where(e.link2022.notna()), pd.Series(lg(e.link2023, 10), e.index).where(e.link2023.notna())], axis=1).mean(axis=1))
    f["l_link"] = np.log(link)
    f["l_link23"] = pd.Series(lg(e.link2023, 10), e.index).where(e.link2023.notna()) - f.l_link
    f["l_link23"] = f.l_link23.fillna(0)
    f["tertiary"] = (e.highway == "tertiary").astype(float)
    f["unclassified"] = (e.highway == "unclassified").astype(float)
    f["lvl2"], f["lvl3"] = (e.level == 2).astype(float), (e.level >= 3).astype(float)
    f["wide"] = ((e.width_ft.fillna(28) - 28) / 10).clip(-1, 2)
    f["l_streetlen"] = np.log(e.street_len.clip(50, 5000)) - 6.5
    f["big_ends"] = e.big_ends.clip(0, 3)
    if "load" in e:
        f["l_load"], f["l_thru"] = lg(e.load.fillna(0), 10), lg(e.load_thru.fillna(0), 10)
    f["old"] = f["may21"] = 0.0  # predictions are for the 2023 level
    return f


def training(e: pd.DataFrame, c: pd.DataFrame) -> pd.DataFrame:
    """One row per street piece and era, small streets inside the city, target in log cars per day."""
    c = c[(c.edge_id >= 0) & ~c.ambiguous & c.in_austin_fp.eq(True) & c.highway.isin(SMALL) & ~c.source.isin(["developer_study", "annual_2013", "annual_2015"])].copy()
    c["y"] = np.log(c["count"] / np.where(c.is_dual_carriageway, 2, 1))
    c["old"] = c.source.str.startswith("saturation").astype(float)
    g = c.groupby(["edge_id", "old"]).agg(y=("y", "mean"), n=("y", "size"), v85=("v85", "mean"), p25=("p25", "mean"), p30=("p30", "mean"), year=("year", "max"),
                                         x=("geometry", lambda s: s.iloc[0].x), yy=("geometry", lambda s: s.iloc[0].y)).reset_index()
    pos = pd.Series(e.index, index=e.edge_id)
    g["i"] = pos.reindex(g.edge_id).values
    g = g[g.i.notna()].astype({"i": int})
    # May 2021 traffic was still below normal; 2010-15 counts were above today's. Both get their own level in the model.
    g["may21"] = ((g.old == 0) & (g.year == 2021)).astype(float)
    g["area"] = (g.x // 3000).astype(int).astype(str) + "_" + (g.yy // 3000).astype(int).astype(str)
    return g


class LogModel:
    """Weighted ridge on log inputs. Boosted trees on top were tried and gave no better answers on held-out areas."""

    def __init__(self, cols):
        self.cols = cols

    def fit(self, X, y, w):
        from sklearn.linear_model import Ridge
        from sklearn.preprocessing import StandardScaler
        from sklearn.pipeline import make_pipeline
        A = self._x(X)
        self.m = make_pipeline(StandardScaler(), Ridge(alpha=3.0)).fit(A, y, ridge__sample_weight=w)
        return self

    def _x(self, X):
        A = X[self.cols].copy()
        for k in ("l_link", "l_load"):
            if k in A:
                A[k + "_sq"] = (A[k] - 6) ** 2
                A[k + "_ter"] = A[k] * X.tertiary
        return A

    def predict(self, X):
        return self.m.predict(self._x(X))


def crossval(X, t, cols, folds=10, seed=0, w_old=0.35):
    """Predict each count from a model that saw no count within its 3 km square."""
    rng = np.random.default_rng(seed)
    areas = t.area.unique()
    fold = dict(zip(areas, rng.integers(0, folds, len(areas))))
    f = t.area.map(fold).values
    out = np.full(len(t), np.nan)
    A = X.loc[t.i].reset_index(drop=True)
    A[["old", "may21"]] = t[["old", "may21"]].values
    w = np.where(t.old == 1, w_old, 1.0)
    for k in range(folds):
        tr, te = f != k, f == k
        if te.any():
            out[te] = LogModel(cols).fit(A[tr], t.y.values[tr], w[tr]).predict(A[te])
    return out


def score(y, p, name):
    r = p - y
    a, b = np.exp(y), np.exp(p)
    cut, c15, c5 = b < 1000, b < 1500, b < 500
    return dict(model=name, n=len(y), r2_log=round(1 - np.var(r) / np.var(y), 2), bias_pct=round(100 * (np.exp(np.median(r)) - 1)),
                typical_miss_pct=round(100 * (np.exp(np.median(np.abs(r))) - 1)), factor80=round(np.exp(np.quantile(np.abs(r), .8)), 2),
                n_pred_lt1000=int(cut.sum()), of_those_gt1500_pct=round(100 * (a[cut] > 1500).mean(), 1), of_those_gt1000_pct=round(100 * (a[cut] > 1000).mean(), 1),
                n_pred_lt1500=int(c15.sum()), of_those_gt1500=round(100 * (a[c15] > 1500).mean(), 1), of_those_gt3000=round(100 * (a[c15] > 3000).mean(), 1),
                n_pred_lt500=int(c5.sum()), of_those_gt500=round(100 * (a[c5] > 500).mean(), 1), of_those_gt1000=round(100 * (a[c5] > 1000).mean(), 1),
                n_true_gt1500=int((a > 1500).sum()), caught_pct=round(100 * (b[a > 1500] > 1500).mean(), 1))


def carry_over(e, t, resid, reach=1500.0, keep=0.6):
    """A count on the same street says how far the model is off there: carry 60% of the miss to 800 m, fading to nothing at 1.5 km."""
    d = pd.DataFrame(dict(sid=e.street_id.values[t.i], x=t.x.values, yy=t.yy.values, r=np.asarray(resid), old=t.old.values))
    small = e.highway.isin(SMALL) & e.street_id.isin(d.sid)
    mid = shapely.line_interpolate_point(e.geometry.values[small], 0.5, normalized=True)
    m = pd.DataFrame(dict(i=e.index[small], sid=e.street_id[small].values, mx=shapely.get_x(mid), my=shapely.get_y(mid))).merge(d, on="sid")
    m["d"] = np.hypot(m.x - m.mx, m.yy - m.my)
    m = m[m.d < reach]
    m["fade"] = np.clip((reach - m.d) / (reach - 800), 0, 1)
    m["w"] = m.fade / (m.d + 100) * np.where(m.old == 1, 0.5, 1)
    s = m.groupby("i").apply(lambda q: keep * q.fade.max() * np.average(q.r, weights=q.w), include_groups=False)
    return s.reindex(e.index).fillna(0).values


SPEED_COLS = ["s_width", "s_humps", "s_limit", "s_ladt", "s_long", "s_straight", "s_tertiary", "s_slope"]


def speed_features(e, adt):
    """Street setting that goes with speed. Humps and straightness are taken over the same street within reach of the edge."""
    f = pd.DataFrame(index=e.index)
    f["s_width"] = e.width_ft.fillna(30).clip(18, 50)
    mid = shapely.line_interpolate_point(e.geometry.values, 0.5, normalized=True)
    xy = np.c_[shapely.get_x(mid), shapely.get_y(mid)]
    # humps per 1000 ft on this street within 200 m
    from scipy.spatial import cKDTree
    hump = np.zeros(len(e))
    leng = np.zeros(len(e))
    small = np.where(e.highway.isin(SMALL))[0]
    tree = cKDTree(xy[small])
    sid, L, H = e.street_id.values, e.length_m.values, e.humps.values
    for a, nb in zip(small, tree.query_ball_point(xy[small], 200)):
        nb = small[np.asarray(nb)]
        nb = nb[sid[nb] == sid[a]]
        hump[a], leng[a] = H[nb].sum(), L[nb].sum()
    f["hump_rate"] = hump / np.maximum(leng, 100) * 304.8
    f["s_humps"] = f.hump_rate.clip(0, 3)
    f["s_limit"] = e.effective_speed_mph.clip(20, 40)
    f["s_ladt"] = np.log(np.clip(adt, 30, None))
    f["s_long"] = np.log(e.street_len.clip(80, 4000))
    f["s_straight"] = e.straight.clip(0.7, 1)
    f["s_tertiary"] = (e.highway == "tertiary").astype(float)
    f["s_slope"] = e.slope_pct.fillna(2).clip(0, 10)
    return f


def fit_speed(sf, t):
    from sklearn.linear_model import Ridge
    from sklearn.model_selection import GroupKFold, cross_val_predict
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    s = t[(t.old == 0) & t.v85.notna()]
    A = sf.loc[s.i, SPEED_COLS].reset_index(drop=True)
    m = make_pipeline(StandardScaler(), Ridge(alpha=5.0))
    p = cross_val_predict(m, A, s.v85.values, groups=s.area.values, cv=GroupKFold(10))
    m.fit(A, s.v85.values)
    miss = s.v85.values - p
    info = dict(n=len(s), typical_miss_mph=round(float(np.median(np.abs(miss))), 1), sd_mph=round(float(miss.std()), 2), r2=round(1 - float(miss.var() / s.v85.var()), 2),
                effect_per_sd=dict(zip(SPEED_COLS, m[-1].coef_.round(2).tolist())), sd=dict(zip(SPEED_COLS, A.std().round(2).tolist())))
    return m.predict(sf[SPEED_COLS]), miss.std(), info


def quiet_class(x):
    return np.select([x < c for c, _ in QUIET_CUTS], [n for _, n in QUIET_CUTS], QUIET_CUTS[-1][1])


# ---------------------------------------------------------------- build

LINK_COLS = ["l_link", "l_link23", "tertiary", "unclassified", "lvl2", "lvl3", "wide", "l_streetlen", "big_ends", "old", "may21"]
ROUTE_COLS = ["l_load", "l_thru", "tertiary", "unclassified", "lvl2", "lvl3", "wide", "l_streetlen", "big_ends", "old", "may21"]


def build() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    c = load_counts()
    c.to_parquet(CACHE / "counts_matched.parquet")
    e = edge_facts()
    if (CACHE / "car_loads.parquet").exists():
        e = e.merge(pd.read_parquet(CACHE / "car_loads.parquet", columns=["edge_id", "load", "load_thru", "home", "jobs"]), on="edge_id", how="left")
    e.to_parquet(CACHE / "edge_facts.parquet")
    f = features(e)
    t = training(e, c)
    has = f.l_link.notna()
    t["has"] = has.loc[t.i].values
    tests = []

    # main model: streets with the City's yearly estimate; fallback: the simple car assignment
    t1 = t[t.has].reset_index(drop=True)
    p1 = crossval(f, t1, LINK_COLS)
    new = (t1.old == 0).values
    loc = f.tertiary.loc[t1.i].values == 0
    tests += [score(t1.y.values[k], p1[k], n) for n, k in [("main, 2021 and 2023 counts", new), ("main, 2021 and 2023, residential only", new & loc), ("main, 2010-15 counts", ~new)]]
    w = np.where(t1.old == 1, 0.35, 1.0)
    A = f.loc[t1.i].reset_index(drop=True)
    A[["old", "may21"]] = t1[["old", "may21"]].values
    m1 = LogModel(LINK_COLS).fit(A, t1.y.values, w)
    pred = pd.Series(np.nan, index=e.index)
    small = e.highway.isin(SMALL + ["service"])
    pred[small & has] = m1.predict(f[small & has])
    miss_link, miss_route = p1[new] - t1.y.values[new], None
    if "l_load" in f:
        p2 = crossval(f, t, ROUTE_COLS)
        n2 = (t.old == 0).values
        tests += [score(t.y.values[n2], p2[n2], "fallback (no City estimate), 2021 and 2023 counts")]
        A = f.loc[t.i].reset_index(drop=True)
        A[["old", "may21"]] = t[["old", "may21"]].values
        m2 = LogModel(ROUTE_COLS).fit(A, t.y.values, np.where(t.old == 1, 0.35, 1.0))
        k = small & ~has & f.l_load.notna()
        pred[k] = m2.predict(f[k])
        miss_route = p2[n2] - t.y.values[n2]
    # carry counts along the same street
    adj = carry_over(e, t1, t1.y.values - m1.predict(f.loc[t1.i].reset_index(drop=True).assign(old=t1.old.values, may21=t1.may21.values)))
    pred = pred + adj

    adt = np.exp(pred)
    # big streets: TxDOT number where it is real, else the City estimate scaled the same way
    big = e.highway.isin(BIG)
    scale = np.exp(np.median(t1.y[new] - np.log(np.clip(np.exp(f.l_link.loc[t1.i].values[new]), 10, None))))
    adt[big] = e.txdot_adt_cur[big].fillna(e.link2023[big] * scale).fillna(e.link2022[big] * scale)

    lo = np.full(len(e), np.nan)
    hi = lo.copy()
    ql, qh = np.quantile(miss_link, [0.1, 0.9])
    s = (small & has).values
    lo[s], hi[s] = np.exp(pred[s] - qh), np.exp(pred[s] - ql)
    sd = np.where(s, np.std(miss_link), np.nan)
    if miss_route is not None:
        r = (small & ~has).values
        ql2, qh2 = np.quantile(miss_route, [0.1, 0.9])
        lo[r], hi[r] = np.exp(pred[r] - qh2), np.exp(pred[r] - ql2)
        sd = np.where(r, np.std(miss_route), sd)
    lo[big], hi[big] = adt[big] * 0.75, adt[big] * 1.35

    # measured: same street, within 250 m of a 2021 and 2023 count; the count is stretched by the model's own ratio along the street
    src = np.where(small & has, "modeled", np.where(small, "modeled_weak", np.where(big & e.txdot_adt_cur.notna(), "txdot", "modeled")))
    note = pd.Series("", index=e.index)
    mid = shapely.line_interpolate_point(e.geometry.values, 0.5, normalized=True)
    cc = c[c.source.str.startswith("speed_study") & (c.edge_id >= 0)]
    ipos = pd.Series(e.index, index=e.edge_id)
    by_street = {k: v.values for k, v in e.groupby("street_id").groups.items()}
    v85m = np.full(len(e), np.nan)
    bestd = np.full(len(e), np.inf)
    for _, r in cc.iterrows():
        i0 = ipos[r.edge_id]
        ix = by_street[e.street_id[i0]]
        d = np.minimum(shapely.distance(mid[ix], r.geometry), shapely.distance(e.geometry.values[ix], r.geometry))
        k = ix[(d < 250) & (d < bestd[ix])]
        dk = d[(d < 250) & (d < bestd[ix])]
        ratio = np.clip(np.exp(pred[k] - pred[i0]), 0.6, 1.67).fillna(1.0).values
        ratio = np.where(dk < 60, 1, ratio)
        half = 2 if e.is_dual_carriageway[i0] else 1
        adt[k] = r["count"] / half * ratio
        lo[k], hi[k] = adt[k] / np.where(dk < 60, 1.15, 1.3), adt[k] * np.where(dk < 60, 1.15, 1.3)
        sd[k] = np.where(dk < 60, 0.12, 0.2)
        v85m[k] = r.v85
        src[k] = "measured"
        note[k] = f"counted {int(r['count'])}/day in {int(r.year)}, 85th pct {r.v85:.0f} mph"
        bestd[k] = dk
    from scipy.stats import norm as gauss
    e["adt_est"], e["adt_low"], e["adt_high"], e["adt_source"] = adt.round(-1), np.round(lo, -1), np.round(hi, -1), src
    e["p_over_1500"] = np.where(small, gauss.sf((np.log(1500) - np.log(np.clip(adt, 1, None))) / sd), (adt > 1500).astype(float))
    e.loc[adt.isna(), "p_over_1500"] = np.nan
    e["quiet_class"] = np.where(adt.notna(), quiet_class(adt.values), "unknown")

    sf = speed_features(e, adt.fillna(300))
    t["i"] = ipos.reindex(t.edge_id).values
    v, vsd, speed_info = fit_speed(sf, t)
    e["v85_est"] = np.where(e.highway.isin(SMALL), np.where(np.isfinite(v85m), v85m, v), np.nan).round(1)
    e["v85_source"] = np.where(np.isfinite(v85m), "measured", np.where(e.highway.isin(SMALL), "modeled", "none"))
    e["p_v85_over_25"] = np.where(np.isfinite(v85m), (v85m > 25).astype(float), gauss.sf((25 - v) / vsd))
    e["p_v85_over_30"] = np.where(np.isfinite(v85m), (v85m > 30).astype(float), gauss.sf((30 - v) / vsd))
    e.loc[~e.highway.isin(SMALL), ["p_v85_over_25", "p_v85_over_30"]] = np.nan

    typ = e.groupby("ctn_slope").slope_pct.median()
    e["slope_pct_or_class"] = e.slope_pct.fillna(e.ctn_slope.map(typ)).round(1)
    e["slope_source"] = np.where(e.slope_pct.notna(), "measured_2003_heights", np.where(e.ctn_slope.notna(), "city_class", "none"))
    e["hump_rate"] = sf.hump_rate.round(2)
    add = lambda mask, txt: note.where(~mask, note + np.where(note.eq(""), "", "; ") + txt)
    for mask, txt in [(e.school, "school zone or school within 90 m"), (e.gate, "gate on the street"), (e.gated_private & ~e.gate, "private or no public access"),
                      (e.highway == "service", "service road or alley: rough estimate"), (e.is_dual_carriageway, "divided: one direction only"),
                      (e.slope_pct >= 6, "steep: over 6%"), (e.oneway_no_bike, "one-way, no bike exception")]:
        note = add(mask.fillna(False), txt)
    e["notes"] = note
    keep = ["edge_id", "adt_est", "adt_low", "adt_high", "adt_source", "quiet_class", "p_over_1500", "v85_est", "v85_source", "p_v85_over_25", "p_v85_over_30", "calming_count",
            "hump_rate", "slope_pct_or_class", "slope_source", "width_ft", "oneway_no_bike", "gated_private", "gate", "school", "street_id", "notes"]
    allv = pd.read_parquet(MASTER, columns=["edge_id", "highway"])
    o = allv.merge(e[keep], on="edge_id", how="left")
    path = o.highway.isin(PATHS)
    o.loc[path, ["adt_est", "adt_low", "adt_high", "p_over_1500", "calming_count"]] = 0
    o.loc[path, "adt_source"], o.loc[path, "quiet_class"] = "path", "car_free"
    o["notes"] = o.notes.fillna("")
    for b in ["oneway_no_bike", "gated_private", "gate", "school"]:
        o[b] = o[b].fillna(False).astype(bool)
    o["calming_count"] = o.calming_count.fillna(0).astype(int)
    o = o.drop(columns="highway")
    assert o.edge_id.is_unique and len(o) == len(allv)
    o.to_parquet(OUT / "quiet_edges.parquet")
    step = lambda col: round(float(np.exp(m1.predict(A.assign(**{"old": 0.0, "may21": 0.0, col: 1.0})).mean() - m1.predict(A.assign(old=0.0, may21=0.0)).mean())), 2)
    A = f.loc[t1.i].reset_index(drop=True)
    info = dict(level_vs_2023=dict(may_2021=step("may21"), y2010_15=step("old")), tests=tests, scale=round(float(scale), 2), range80=[round(float(np.exp(-qh)), 2), round(float(np.exp(-ql)), 2)], speed=speed_info,
                counts_used=t.groupby("old").size().to_dict(), slope_class_pct=typ.round(1).to_dict())
    (CACHE / "build_info.json").write_text(json.dumps(info, indent=1, default=float))
    print(pd.DataFrame(tests).to_string())
    print(json.dumps({k: v for k, v in info.items() if k != "tests"}, default=float))
    return info


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"download": download, "routes": routes, "build": build}[step]()
