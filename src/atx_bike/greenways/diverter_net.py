"""Local car network and trip ends for testing diverters around South 5th Street.

Streets come from OpenStreetMap, split at junctions. Each driving direction of each block is one
state, and turns between blocks carry their own delay, so diagonal diverters, one-way blocks and
turn bans can all be tested as forbidden turns or forbidden directions.
"""
from pathlib import Path
import warnings
import geopandas as gpd
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
RAW = Path("data/raw")
S5 = RAW / "s5"
FT = 2277  # Texas Central, US survey feet
M = 0.3048006
SPEED = {"primary": 12.5, "secondary": 12.0, "tertiary": 10.3, "residential": 9.2, "unclassified": 9.2, "living_street": 6.0, "motorway": 15.0}
RANK = {"motorway": 5, "primary": 4, "secondary": 4, "tertiary": 2, "residential": 1, "unclassified": 1, "living_street": 0}


def base(h):
    return h.replace("_link", "")


def heading(line, end):
    c = np.asarray(line.coords)[:, :2]
    if end == "a":  # leaving a
        p, q = c[0], c[min(len(c) - 1, 2)]
    else:  # leaving b
        p, q = c[-1], c[max(0, len(c) - 3)]
    return np.degrees(np.arctan2(q[1] - p[1], q[0] - p[0]))


def segments():
    """Blocks inside Lamar, Menchaca, Ben White, Congress and Riverside, plus one stub for every street that leaves."""
    from shapely.geometry import LineString, Point
    import networkx as nx

    full = gpd.read_parquet(S5 / "seg0.parquet").to_crs(FT).reset_index(drop=True)
    core = gpd.read_file(S5 / "core.geojson").to_crs(FT).geometry.iloc[0]
    zone = core.buffer(110)
    ends = {}
    for r in full.itertuples():
        ends[r.a], ends[r.b] = Point(r.geometry.coords[0]), Point(r.geometry.coords[-1])
    inside = {k: zone.contains(p) for k, p in ends.items()}
    alldeg = pd.concat([full.a, full.b]).value_counts()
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
            from shapely.ops import substring

            cut = substring(line, 0, keep)
            d["geometry"] = cut if ia else LineString(list(cut.coords)[::-1])
            d["m"] = keep * M
            d["b" if ia else "a"] = f"gate{r.Index}"
            d["gate"] = "b" if ia else "a"
            if alldeg[r.b if ia else r.a] == 1:
                d["gate"] = ""  # a real dead end just past the edge
        rows.append(d)
    s = gpd.GeoDataFrame(rows, crs=FT)
    g = nx.Graph()
    g.add_edges_from(zip(s.a, s.b))
    big = max(nx.connected_components(g), key=len)
    s = s[s.a.isin(big)].reset_index(drop=True)
    s["cls"] = s.hw.map(base)
    s = halve(s)
    pts = {}
    for r in s.itertuples():
        pts[r.a], pts[r.b] = r.geometry.coords[0], r.geometry.coords[-1]
    return s, core, pts


def halve(s):
    """Split local blocks west of South 1st in the middle, so a diverter can sit mid-block."""
    from shapely.ops import substring

    first = s[(s.name == "South 1st Street")].geometry.union_all()
    rail = s[s.name.isin(["South Lamar Boulevard", "Clawson Road", "Del Curto Road", "Lightsey Road", "Thornton Road", "Southridge Drive"])].geometry.union_all()
    c = np.vstack([np.asarray(g.coords)[:, :2] for g in first.geoms])
    rows = []
    for i, r in s.iterrows():
        p = r.geometry.interpolate(0.5, normalized=True)
        near = c[np.argmin(np.abs(c[:, 1] - p.y))]
        west = 40 < near[0] - p.x < 4200 and rail.distance(p) > 350
        d = r.to_dict()
        d["block"] = i
        if west and r.gate == "" and r.cls in ("residential", "tertiary", "unclassified") and r.m > 36 and r.ow == 0:
            L = r.geometry.length
            m = f"mid{i}"
            rows.append(dict(d, b=m, geometry=substring(r.geometry, 0, L / 2), m=r.m / 2, half=1))
            rows.append(dict(d, a=m, geometry=substring(r.geometry, L / 2, L), m=r.m / 2, half=2))
        else:
            rows.append(dict(d, half=0))
    return gpd.GeoDataFrame(rows, crs=s.crs).reset_index(drop=True)


def controls(s, pts, folder=S5):
    """Signals, all-way stops and side-street stops, from City signal and sign records."""
    nodes = gpd.GeoDataFrame({"n": list(pts)}, geometry=gpd.points_from_xy(*zip(*pts.values())), crs=FT)
    deg = pd.concat([s.a, s.b]).value_counts()
    nodes["deg"] = nodes.n.map(deg)
    j = nodes[nodes.deg >= 3]
    sig = gpd.read_parquet(RAW / "coa/signals.parquet").to_crs(FT)
    sig = sig[(sig.SIGNAL_STATUS == "TURNED_ON") & (sig.SIGNAL_TYPE == "TRAFFIC")] if "TURNED_ON" in set(sig.SIGNAL_STATUS) else sig
    signal = set()
    for p in sig.geometry:
        near = j[j.distance(p) < 95]
        signal |= set(near.n)
    sg = gpd.read_parquet(folder / "Sign_Assets_Maint_Public_View_0.parquet").to_crs(FT)
    stop = sg[sg.MUTCD_CODE.fillna("").str.startswith("R1-1")]
    allw = sg[sg.MUTCD_CODE.fillna("").isin(["R1-3P", "R1-3", "R1-4"])]
    allway = set()
    for p in allw.geometry:
        d = j.distance(p)
        if d.min() < 75:
            allway.add(j.n[d.idxmin()])
    # which approach does each stop sign face
    stops = set()
    inc = {}
    for i, r in enumerate(s.itertuples()):
        inc.setdefault(r.a, []).append(i)
        inc.setdefault(r.b, []).append(i)
    for p in stop.geometry:
        d = j.distance(p)
        if d.min() > 80:
            continue
        n = j.n[d.idxmin()]
        k = min(inc[n], key=lambda i: s.geometry.iloc[i].distance(p) - 1e-3 * s.geometry.iloc[i].length * 0)
        stops.add((k, n))
    return signal, allway - signal, stops, inc


def turns(s, pts, folder=S5):
    """Directed states 2i (a to b) and 2i+1 (b to a), and the delay for every allowed turn."""
    signal, allway, stops, inc = controls(s, pts, folder)
    n = len(s)
    ok = np.ones(2 * n, bool)
    ok[1::2] = s.ow.values != 1
    ok[0::2] = s.ow.values != -1
    v = s.cls.map(SPEED).values.astype(float)
    cush = gpd.read_parquet(folder / "Traffic_Calming_Devices_0.parquet").to_crs(FT)
    cush = cush[(cush.STATUS.fillna("") != "FUTURE") & (cush.BUILT_STATUS.fillna("") != "PROPOSED") & cush.DEVICE_TYPE.fillna("").str.contains("CUSHION|HUMP|TABLE")]
    ncush = np.array([int((cush.distance(g) < 25).sum()) for g in s.geometry])
    t = s.m.values / v + 2.5 * ncush
    head = {}
    for i, r in enumerate(s.itertuples()):
        head[(i, r.a)] = heading(r.geometry, "a")
        head[(i, r.b)] = heading(r.geometry, "b")
    rank = s.cls.map(RANK).values
    E, F, C, K, S = [], [], [], [], []
    for i, r in enumerate(s.itertuples()):
        for d, node in ((0, r.b), (1, r.a)):
            e = 2 * i + d
            if not ok[e]:
                continue
            legs = inc[node]
            top = max(rank[k] for k in legs)
            cross = max([rank[k] for k in legs if k != i and s.name[k] != s.name[i]] or [0])
            for k in legs:
                if k == i:
                    if len(legs) == 1 and not r.gate:
                        E.append(e), F.append(e ^ 1), C.append(25.0), K.append("U"), S.append(False)
                    continue
                f = 2 * k + (0 if s.a[k] == node else 1)
                if not ok[f]:
                    continue
                a = (head[(k, node)] - (head[(i, node)] + 180) + 540) % 360 - 180  # + is left
                kind = "T" if abs(a) < 45 else ("L" if a > 0 else "R")
                if len(legs) == 2:
                    c = 0.0
                elif node in signal:
                    c = (14 if rank[i] >= 4 else 24) + {"T": 0, "L": 12, "R": -6}[kind]
                    if r.m < 30:
                        c = 0
                elif node in allway:
                    c = 8.0
                elif (i, node) in stops or (rank[i] < top and rank[i] <= 1 and top >= 2):
                    c = {4: {"R": 14, "L": 38, "T": 40}, 5: {"R": 14, "L": 38, "T": 40}, 2: {"R": 7, "L": 11, "T": 11}}.get(max(cross, 0), {"R": 6, "L": 6, "T": 6})[kind]
                elif rank[i] >= 4:
                    c = {"T": 0, "L": 11, "R": 3}[kind]
                else:
                    c = {"T": 0, "L": 4, "R": 3}[kind]
                E.append(e), F.append(f), C.append(float(max(c, 0))), K.append(kind), S.append(node in signal)
    return dict(ok=ok, t=np.repeat(t, 2), E=np.array(E), F=np.array(F), C=np.array(C), K=np.array(K), sigturn=np.array(S), signal=signal, allway=allway, stops=stops, inc=inc, ncush=ncush)


def trip_ends(s, core, folder=S5):
    """Daily car trips that start or end on each block: homes (2020 census) and shops and jobs (2022)."""
    b = gpd.read_parquet(RAW / "census/census_blocks_2020_austin.parquet").to_crs(FT)
    b = b[b.intersects(core)].copy()
    b["g"] = b.GEOID20
    lu = gpd.read_parquet(RAW / "greenways/land_use.parquet").to_crs(FT)
    lu["pt"] = lu.geometry.representative_point()
    lu = lu[lu.pt.within(core)].reset_index(drop=True)
    lu["sqft"] = lu.geometry.area
    pt = gpd.GeoDataFrame(lu[["LAND_USE", "sqft"]], geometry=lu.pt, crs=FT)
    pt["g"] = gpd.sjoin(pt, b[["g", "geometry"]], predicate="within", how="left").groupby(level=0).g.first()
    # front street of each parcel: the street in its address, else the nearest street
    ad = gpd.read_parquet(folder / "LOCATION_address_points_0.parquet").to_crs(FT)
    ad["street"] = (ad.PREFIX_DIRECTION.fillna("").str.strip() + " " + ad.STREET_NAME.fillna("") + " " + ad.STREET_TYPE.fillna("")).str.strip()
    j = gpd.sjoin(ad[["street", "geometry"]], lu[["geometry"]], predicate="within")
    front = j.groupby("index_right").street.agg(lambda x: x.value_counts().index[0])
    pt["street"] = front.reindex(pt.index)
    ab = {"Street": "ST", "Avenue": "AVE", "Road": "RD", "Drive": "DR", "Lane": "LN", "Boulevard": "BLVD", "Circle": "CIR", "Court": "CT", "Cove": "CV", "Skyway": "SKWY", "South": "S", "North": "N", "West": "W", "East": "E", "Place": "PL"}
    s = s.copy()
    s["key"] = [" ".join(ab.get(w, w.upper()) for w in n.split()) for n in s["name"]]
    seg = []
    usable = ~s.hw.str.contains("link|motorway")
    for r in pt.itertuples():
        q = s[(s.key == r.street) & usable] if isinstance(r.street, str) else s[:0]
        d = q.distance(r.geometry) if len(q) else None
        if d is None or d.min() > 700:
            q = s[usable]
            d = q.distance(r.geometry)
        seg.append(d.idxmin())
    pt["seg"] = seg
    w = np.where(pt.LAND_USE.isin([100, 113, 160]), 1.0, np.where(pt.LAND_USE == 150, 2.0, np.where(pt.LAND_USE == 210, 4.0, np.where(pt.LAND_USE.isin([220, 230, 240]), pt.sqft / 1300, 0.0))))
    pt["w"] = w
    hu = b.set_index("g").HOUSING20.astype(float)
    tot = pt.groupby("g").w.sum()
    pt["units"] = pt.w * pt.g.map(hu / tot.replace(0, np.nan)).clip(upper=6).fillna(1.0)
    wac = pd.read_parquet(RAW / "census/lodes_wac_2022_austin.parquet").assign(geoid20=lambda d: d.geoid20.astype(str)).set_index("geoid20")
    wac = wac.reindex(b.g.astype(str)).fillna(0).astype(float)
    busy = wac.retail_jobs + wac.food_hosp_jobs
    trips = 18 * busy + 5 * (wac.education_jobs + wac.healthcare_jobs) + 3 * (wac.workplace_jobs - busy - wac.education_jobs - wac.healthcare_jobs).clip(lower=0)
    pt["cw"] = np.where(pt.LAND_USE.between(300, 699), pt.sqft, 0.0)
    ct = pt.groupby("g").cw.sum()
    pt["jobs_trips"] = (pt.cw * pt.g.map(trips / ct.replace(0, np.nan))).fillna(0)
    out = pd.DataFrame({"units": pt.groupby("seg").units.sum(), "shop": pt.groupby("seg").jobs_trips.sum()}).reindex(range(len(s))).fillna(0)
    return out, pt


if __name__ == "__main__":
    s, core, pts = segments()
    T = turns(s, pts)
    print("blocks", len(s), "gateways", (s.gate != "").sum(), "signals", len(T["signal"]), "all-way", len(T["allway"]), "turns", len(T["E"]))
    print(s[s.gate != ""][["name", "hw", "m"]].to_string())
    z, pt = trip_ends(s, core)
    print("homes", z.units.sum().round(), "shop trips", z["shop"].sum().round())
    s5 = s[s.name.isin(["Dawson Road", "South 5th Street", "Bouldin Avenue"])]
    print(s5.assign(units=z.units[s5.index], cush=T["ncush"][s5.index])[["name", "hw", "m", "units", "cush"]].to_string())
