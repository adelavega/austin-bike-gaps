"""Do Austin MetroBike riders behave the way the site assumes? Revealed-preference tests on 786,651 trips.

Every number in ``research/val_metrobike.md`` comes from this file. Steps, in order:

    .venv/bin/python -m atx_bike.packages.val_metrobike <step> [<step> ...]

    stations    kiosk coordinates and elevation contours (City open data)
    exposure    direct and calm routes for every kiosk pair
    panel       trips per ordered kiosk pair per month
    main        gravity models and the ladder of controls
    placebo0/1  200 networks with calm status shuffled within road class (two halves, can run side by side)
    qap         kiosk labels shuffled
    groups      subgroups
    race, shape cut-off, decay curve, held-out horse race
    openings, events   projects finished inside the trip window
    duration, lodes, sens, reach   trip times, negative control, sensitivity, how far results travel
    stress4, stress4check, placebo4   exploratory: LTS 3 vs LTS 4

The tests were written down in research/val_metrobike.md before any pair-level trip count was looked at.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from numba import njit
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

import atx_bike.packages.problem as pp
from atx_bike.config import load_config

pp.N_THREADS = 2
CFG = load_config()
OUT = CFG.outputs_dir / "packages" / "val_metrobike"
RAW = CFG.raw_dir
ARCGIS = "https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services"
MI = 1609.344
SEED = 20261225

# Trip-table kiosk name -> one physical place. Matching is by NAME, not id: the kiosk table and the trip table
# disagree on ids (2498 is "4th/Sabine" in the kiosk table but "Dean Keeton/Speedway" in the trips; 3794 is the
# reverse), and id 10049 moved from E 5th/Broadway to E 2nd/Pedernales in March 2026.
# source: T = City "CapMetro_Bikeshare_Stations_Temporary" layer (2025-26), K = kiosk table, O = OpenStreetMap,
#         X = street-intersection node in the project network.
STATIONS: dict[str, tuple[list[str], float, float, str]] = {
    "2nd/Congress": (["E 2nd/Congress", "2nd/Congress"], 30.26410, -97.74354, "T"),
    "4th/Congress": (["W 4th/Congress", "4th/Congress"], 30.26637, -97.74382, "T"),
    "8th/Congress": (["W 8th/Congress", "8th/Congress"], 30.26980, -97.74229, "T"),
    "11th/Congress": (["W 11th/Congress @ The Texas Capitol", "11th/Congress @ The Texas Capitol"], 30.27257, -97.74129, "T"),
    "Dean Keeton/Speedway": (["Dean Keeton/Speedway"], 30.28952, -97.73658, "T"),
    "2nd/Lavaca": (["W 2nd/Lavaca @ City Hall", "2nd/Lavaca @ City Hall"], 30.26481, -97.74669, "T"),
    "5th/Bowie": (["W 5th/Bowie", "5th/Bowie"], 30.26922, -97.75351, "T"),
    "S Congress/James": (["South Congress/James"], 30.25107, -97.74926, "T"),
    "S Congress/Elizabeth": (["South Congress/Elizabeth"], 30.24893, -97.75025, "T"),
    "6th/West": (["W 6th/West", "6th/West"], 30.27046, -97.75044, "T"),
    "3rd/Trinity": (["E 3rd/Trinity", "3rd/Trinity @ The Convention Center"], 30.26426, -97.74023, "K"),
    "Plaza Saltillo": (["Plaza Saltillo"], 30.26214, -97.72747, "T"),
    "E 6th/Pedernales": (["E 6th/Pedernales", "East 6th/Pedernales"], 30.25902, -97.71482, "T"),
    "21st/Guadalupe": (["W 21st/Guadalupe", "21st/Guadalupe"], 30.28399, -97.74199, "T"),
    "Guadalupe/West Mall": (["Guadalupe/West Mall @ University Co-op"], 30.28566, -97.74183, "T"),
    "S 1st/Riverside": (["S 1st/Riverside @ Long Center", "South 1st/Riverside @ Long Center"], 30.25942, -97.74971, "T"),
    "3rd/West": (["W 3rd/West", "3rd/West"], 30.26782, -97.75191, "T"),
    "12th/San Jacinto": (["E 12th/San Jacinto @ State Capitol Visitors G", "12th/San Jacinto @ State Capitol Visitors Garage"], 30.27346, -97.73800, "T"),
    "8th/San Jacinto": (["8th/San Jacinto", "E 8th/San Jacinto"], 30.26902, -97.73987, "T"),
    "Rainey/Driskill": (["Rainey/Driskill"], 30.26082, -97.73808, "T"),
    "6th/Trinity": (["6th/Trinity"], 30.26731, -97.73933, "T"),
    "8th/Trinity": (["E 8th/Trinity"], np.nan, np.nan, "X:East 8th Street|Trinity Street"),
    "Electric Dr/Pfluger Bridge": (["Electric Drive @ Pfluger Ped Bridge", "Electric Drive/Sandra Muraida Way @ Pfluger Ped Bridge"], 30.26703, -97.75474, "T"),
    "Barton Springs/Bouldin": (["Barton Springs/Bouldin@ Palmer Auditorium", "Barton Springs/Bouldin @ Palmer Auditorium"], 30.25967, -97.75348, "T"),
    "E 11th/Waller": (["E 11th/Waller", "East 11th/Victory Grill"], 30.26897, -97.72843, "T"),
    "E 11th/San Marcos": (["E 11th/San Marcos", "East 11th/San Marcos"], 30.26957, -97.73066, "T"),
    "S Congress/Academy": (["South Congress/Academy"], 30.25221, -97.74883, "T"),
    "8th/Red River": (["E 8th/Red River", "8th/Red River"], 30.26855, -97.73651, "T"),
    "Barton Springs Pool": (["Barton Springs Pool"], 30.26452, -97.77136, "T"),
    "Zilker Park": (["Zilker Park"], 30.26588, -97.76821, "T"),
    "Riverside/S Lamar": (["Riverside/South Lamar"], 30.26432, -97.75608, "T"),
    "Rainey/Cummings": (["Rainey/Cummings"], 30.25596, -97.73993, "T"),
    "Barton Springs/Kinney": (["Barton Springs/Kinney"], 30.26184, -97.76148, "T"),
    "E 6th/Chicon": (["E 6th/Chicon", "E 6th/Robert T. Martinez", "East 6th/Robert T. Martinez"], 30.26118, -97.72102, "T"),
    "E 5th/Broadway": (["E 5th/Broadway", "East 5th/Broadway @ Capital Metro HQ"], 30.25631, -97.71011, "T"),
    "E 4th/Chicon": (["E 4th/Chicon", "East 4th/Chicon"], 30.25967, -97.72317, "T"),
    "E 2nd/Pedernales": (["E 2nd/Pedernales", "E. 2nd/Pedernales", "2nd/Pedernales", "East 2nd/Pedernales"], 30.25542, -97.71669, "T"),
    "6th/Lavaca": (["W 6th/Lavaca", "6th/Lavaca"], 30.26894, -97.74524, "T"),
    "Veterans/Atlanta": (["Veterans/Atlanta @ MoPac Ped Bridge"], 30.27450, -97.76982, "T"),
    "4th/Guadalupe": (["W 4th/Guadalupe @ Republic Square", "4th/Guadalupe @ Republic Square"], 30.26726, -97.74714, "K"),
    "S Congress/Barton Springs": (["South Congress/Barton Springs", "South Congress/Barton Springs @ The Austin American-Statesman"], 30.25868, -97.74614, "T"),
    "6th/Congress": (["W 6th/Congress", "6th/Congress"], 30.26854, -97.74278, "T"),
    "7th/Congress": (["W 7th/Congress", "E 7th/Congress", "E. 7th/Congress"], np.nan, np.nan, "X:East 7th Street|Congress Avenue"),
    "3rd/Nueces": (["W 3rd/Nueces", "3rd/Nueces"], 30.26706, -97.74947, "T"),
    "E 6th/Medina": (["E 6th/Medina", "East 6th/Medina"], 30.26453, -97.73167, "T"),
    "Cesar Chavez/Congress": (["Cesar Chavez/Congress"], 30.26332, -97.74506, "T"),
    "9th/Henderson": (["W 9th/Henderson", "9th/Henderson"], 30.27218, -97.75247, "T"),
    "Barton Springs/Azie Morton": (["Barton Springs/Azie Morton", "Sterzing/Barton Springs"], 30.26411, -97.76380, "T"),
    "Boardwalk West": (["Boardwalk West"], 30.25457, -97.74258, "K"),
    "Lake Austin/Deep Eddy": (["Lake Austin Blvd/Deep Eddy"], 30.27808, -97.77274, "T"),
    "Lake Austin/Enfield": (["Lake Austin/Enfield"], 30.29444, -97.78383, "T"),
    "4th/Sabine": (["4th/Sabine"], 30.26433, -97.73645, "K"),
    "Dean Keeton/Whitis": (["Dean Keeton/Whitis"], 30.28976, -97.74039, "T"),
    "21st/University": (["W 21st/University", "21st/University"], 30.28356, -97.73952, "T"),
    "21st/Speedway": (["E 21st/Speedway @ PCL", "21st/Speedway @ PCL"], 30.28299, -97.73733, "T"),
    "23rd/San Jacinto": (["E 23rd/San Jacinto @ DKR Stadium", "23rd/San Jacinto @ DKR Stadium"], 30.28554, -97.73338, "T"),
    "26th/Nueces": (["W 26th/Nueces", "26th/Nueces"], 30.29067, -97.74294, "T"),
    "8th/Lavaca": (["E 8th/Lavaca", "8th/Lavaca"], 30.27053, -97.74467, "T"),
    "S Congress/Bouldin Creek": (["South Congress @ Bouldin Creek"], 30.25494, -97.74758, "T"),
    "5th/Campbell": (["W 5th/Campbell", "5th/Campbell"], 30.27474, -97.76482, "T"),
    "10th/Red River": (["E 10th/Red River", "10th/Red River"], 30.27015, -97.73532, "T"),
    "Rosewood/Angelina": (["Rosewood/Angelina"], 30.26908, -97.72428, "T"),
    "11th/Salina": (["E 11th/Salina", "11th/Salina"], 30.26640, -97.72158, "T"),
    "E 6th/Chalmers": (["E 6th/Chalmers", "6th/Chalmers"], 30.26270, -97.72428, "T"),
    "Hollow Creek/Barton Hills": (["Hollow Creek/Barton Hills"], 30.26143, -97.77245, "T"),
    "Nash Hernandez/East": (["Nash Hernandez/East @ RBJ South"], 30.25204, -97.73462, "T"),
    "Red River/Cesar Chavez": (["Red River/Cesar Chavez @ The Fairmont"], 30.26214, -97.73870, "K"),
    "Lakeshore/Lady Bird Ln": (["Lakeshore/Lady Bird Ln.", "Lakeshore/Austin Hostel"], 30.24467, -97.72314, "T"),
    "Lakeshore/Pleasant Valley": (["Lakeshore/Pleasant Valley"], 30.24270, -97.71763, "T"),
    "E 5th/Shady": (["E 5th/Shady @ Eastside Bus Plaza", "East 5th/Shady @ Eastside Bus Plaza"], 30.25217, -97.69810, "T"),
    "16th/San Antonio": (["W 16th/San Antonio", "16th/San Antonio"], 30.27933, -97.74372, "T"),
    "22.5/Rio Grande": (["W 22.5/Rio Grande", "22.5/Rio Grande"], 30.28619, -97.74516, "T"),
    "23rd/Pearl": (["W 23rd/San Gabriel", "23rd/Pearl"], 30.28733, -97.74647, "T"),
    "13th/Trinity": (["E 13th/Trinity @ Waterloo Greenway", "13th/Trinity @ Waterloo Greenway"], 30.27396, -97.73674, "T"),
    "One Texas Center": (["One Texas Center"], 30.25767, -97.74900, "T"),
    "S Congress/Mary": (["South Congress/Mary"], 30.24492, -97.75127, "T"),
    "22nd/Pearl": (["W 22nd/Pearl", "W. 22nd/Pearl", "W 22nd and Pearl", "22nd/Pearl"], 30.28539, -97.74669, "T"),
    "28th/Rio Grande": (["W 28th/Rio Grande", "28th/Rio Grande"], 30.29314, -97.74411, "T"),
    "12th/Rio Grande": (["Rio Grande/12th"], 30.27589, -97.74750, "T"),
    "Barton Springs/Riverside": (["Barton Springs/Riverside"], 30.25870, -97.74872, "K"),
    "Dean Keeton/Park Place": (["Dean Keeton/Park Place"], 30.28931, -97.73317, "T"),
    "11th/San Jacinto": (["E 11th/San Jacinto"], 30.27192, -97.73830, "T"),
    "4th/Neches": (["E 4th/Neches @ Downtown Station"], 30.26584, -97.73893, "T"),
    "5th/Neches": (["E 5th/Neches @ Downtown Station"], 30.26584, -97.73893, "T"),
    "Dean Keeton/Dedman": (["Dean Keeton/Robert Dedman Dr", "Dean Keeton/Robert Dedman Dr."], 30.28773, -97.72857, "T"),
    "30th/Whitis": (["30th/Whitis"], 30.29542, -97.73930, "T"),
    "Cesar Chavez/Pleasant Valley": (["E Cesar Chavez/Pleasant Valley"], 30.25309, -97.71271, "T"),
    "Webberville/Northwestern": (["Webberville/Northwestern", "Northwestern/Webberville"], 30.26303, -97.71348, "T"),
    "E 7th/Pleasant Valley": (["E 7th/Pleasant Valley"], 30.26009, -97.70976, "T"),
    "Webberville/Neal": (["Webberville/Neal"], 30.26768, -97.70780, "T"),
    "MLK Station": (["MLK Station"], 30.27979, -97.70937, "T"),
    "Rosewood/Hargrave": (["Rosewood/Hargrave"], np.nan, np.nan, "X:Rosewood Avenue|Hargrave Street"),
    "Woodward/St Edwards": (["Woodward at St. Edward's"], 30.22617, -97.75218, "O"),
    "West Lynn/Palma": (["West Lynn/Palma"], np.nan, np.nan, "X:West Lynn Street|Palma Plaza"),
    "Manor/Cherrywood": (["Manor/Cherrywood"], 30.28441, -97.71793, "T"),
}
# left out on purpose: Festival Valet Station, 4811 - 85/86, TEST-LucJ, Warehouse Station, BRG/Jester Circle (13 days).
MERGE = {"4th/Neches": "4th-5th/Neches", "5th/Neches": "4th-5th/Neches"}


def _master():
    """Edge attributes in the same order as the Problem arrays."""
    import geopandas as gpd

    prob = pp.load_problem(CFG)
    e = gpd.read_parquet(CFG.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet").to_crs(CFG.metric_crs)
    e = e.drop_duplicates("edge_id").set_index("edge_id").loc[prob.edge_id].reset_index()
    return prob, e


# ---------------------------------------------------------------- stations
def step_stations() -> None:
    import geopandas as gpd
    import httpx

    prob, e = _master()
    lut = {}
    for a, b in zip(e["name"].fillna(""), zip(e["u"], e["v"])):
        if a:
            lut.setdefault(a, set()).update(b)
    n2i = {int(n): i for i, n in enumerate(prob.node_ids)}
    rows = []
    for key, (names, lat, lon, src) in STATIONS.items():
        if src.startswith("X:"):
            a, b = src[2:].split("|")
            hit = [n2i[int(n)] for n in lut.get(a, set()) & lut.get(b, set()) if int(n) in n2i]
            assert hit, f"no intersection for {src}"
            x, y = prob.node_xy[hit].mean(axis=0)
        else:
            p = gpd.GeoSeries(gpd.points_from_xy([lon], [lat]), crs=4326).to_crs(CFG.metric_crs).iloc[0]
            x, y = p.x, p.y
        rows.append({"station": MERGE.get(key, key), "x": x, "y": y, "source": src[0], "names": names})
    s = pd.DataFrame(rows).groupby("station", as_index=False, sort=False).agg(
        x=("x", "first"), y=("y", "first"), source=("source", "first"), names=("names", lambda v: sum(v, [])))
    ll = gpd.GeoSeries(gpd.points_from_xy(s["x"], s["y"]), crs=CFG.metric_crs).to_crs(4326)
    s["lon"], s["lat"] = ll.x, ll.y

    # elevation: City 10-ft contours (2012), linear interpolation between contour vertices
    cache = OUT / "contours_10ft_vertices.parquet"
    if not cache.exists():
        pts, off = [], 0
        with httpx.Client(timeout=120) as c:
            while True:
                r = c.get(f"{ARCGIS}/ELEVATION_contours_Year_2012_10ft/FeatureServer/0/query", params={
                    "where": "1=1", "geometry": "-97.80,30.215,-97.685,30.31", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
                    "spatialRel": "esriSpatialRelIntersects", "outFields": "ELEVATION", "outSR": 32614, "geometryPrecision": 0,
                    "maxAllowableOffset": 3, "resultOffset": off, "resultRecordCount": 1000, "f": "json"})
                r.raise_for_status()
                fs = r.json().get("features", [])
                for f in fs:
                    for path in f["geometry"]["paths"]:
                        a = np.asarray(path, float)
                        pts.append(np.column_stack([a[:, 0], a[:, 1], np.full(len(a), f["attributes"]["ELEVATION"])]))
                off += len(fs)
                if len(fs) < 1000:
                    break
        a = np.vstack(pts)
        pd.DataFrame(a, columns=["x", "y", "ft"]).drop_duplicates(["x", "y"]).to_parquet(cache)
    s.to_parquet(OUT / "stations.parquet")
    print(s[["station", "source", "lon", "lat"]].to_string())


def node_elevation(prob, nodes: np.ndarray) -> np.ndarray:
    from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator

    c = pd.read_parquet(OUT / "contours_10ft_vertices.parquet")
    xy, z = c[["x", "y"]].to_numpy(), c["ft"].to_numpy()
    q = prob.node_xy[nodes]
    out = LinearNDInterpolator(xy, z)(q)
    bad = ~np.isfinite(out)
    if bad.any():
        out[bad] = NearestNDInterpolator(xy, z)(q[bad])
    return out


# ---------------------------------------------------------------- routes
@njit(cache=True)
def _sssp(indptr, nbr, arc_edge, cost, open_, roots, rcost, dmax):
    n = len(indptr) - 1
    dist = np.full(n, np.inf)
    pred = np.full(n, -1, np.int64)      # arc used to reach the node; -1 at access nodes
    cap = 4 * n + 64
    hd = np.empty(cap); hn = np.empty(cap, np.int64)
    size = 0
    for k in range(len(roots)):
        r = roots[k]
        if rcost[k] < dist[r]:
            dist[r] = rcost[k]
            size = _hpush(hd, hn, size, rcost[k], r)
    while size > 0:
        d = hd[0]; u = hn[0]
        size = _hpop(hd, hn, size)
        if d > dist[u]:
            continue
        for q in range(indptr[u], indptr[u + 1]):
            e = arc_edge[q]
            if not open_[e]:
                continue
            v = nbr[q]
            nd = d + cost[e]
            if nd < dist[v] and nd <= dmax:
                dist[v] = nd
                pred[v] = q
                size = _hpush(hd, hn, size, nd, v)
    return dist, pred


@njit(cache=True)
def _hpush(hd, hn, size, d, n):
    i = size
    while i > 0:
        p = (i - 1) >> 1
        if hd[p] <= d:
            break
        hd[i] = hd[p]; hn[i] = hn[p]
        i = p
    hd[i] = d; hn[i] = n
    return size + 1


@njit(cache=True)
def _hpop(hd, hn, size):
    size -= 1
    d, n = hd[size], hn[size]
    i = 0
    while True:
        c = 2 * i + 1
        if c >= size:
            break
        if c + 1 < size and hd[c + 1] < hd[c]:
            c += 1
        if hd[c] >= d:
            break
        hd[i] = hd[c]; hn[i] = hn[c]
        i = c
    hd[i] = d; hn[i] = n
    return size


@njit(cache=True)
def _all_pairs(indptr, nbr, arc_edge, arc_src, length, cost, open_, F, z, acc_ptr, acc_node, acc_cost, dmax):
    """Cheapest route (by ``cost``) between all stations. Returns route length, cost, feature sums, and climb (origin -> destination)."""
    S = len(acc_ptr) - 1
    K = F.shape[1]
    L = np.full((S, S), np.inf); C = np.full((S, S), np.inf)
    X = np.zeros((S, S, K)); climb = np.zeros((S, S))
    for s in range(S):
        a, b = acc_ptr[s], acc_ptr[s + 1]
        dist, pred = _sssp(indptr, nbr, arc_edge, cost, open_, acc_node[a:b], acc_cost[a:b], dmax)
        for t in range(S):
            if t == s:
                continue
            best = np.inf; bn = -1; ba = 0.0
            for k in range(acc_ptr[t], acc_ptr[t + 1]):
                d = dist[acc_node[k]] + acc_cost[k]
                if d < best:
                    best = d; bn = acc_node[k]; ba = acc_cost[k]
            if bn < 0:
                continue
            C[s, t] = best
            v = bn; ln = ba; zlast = z[v]; up = 0.0
            while pred[v] >= 0:
                q = pred[v]; e = arc_edge[q]; u = arc_src[q]
                ln += length[e]
                for k in range(K):
                    X[s, t, k] += F[e, k]
                if not np.isnan(z[u]):
                    if not np.isnan(zlast) and zlast > z[u]:
                        up += zlast - z[u]
                    zlast = z[u]
                v = u
            L[s, t] = ln + dist[v]
            climb[s, t] = up
    return L, C, X, climb


class Net:
    """The project network cut to the kiosk area (4 km margin), with walk-up access from each kiosk to nodes within 75 m."""

    def __init__(self, access_m: float = 75.0, margin: float = 4000.0):
        prob, e = _master()
        st = pd.read_parquet(OUT / "stations.parquet")
        xy = prob.node_xy
        lo, hi = st[["x", "y"]].min().to_numpy() - margin, st[["x", "y"]].max().to_numpy() + margin
        keep = np.flatnonzero(((xy >= lo) & (xy <= hi)).all(axis=1))
        new = np.full(len(xy), -1); new[keep] = np.arange(len(keep))
        n2i = pd.Series(np.arange(len(prob.node_ids)), index=prob.node_ids)
        u, v = new[n2i.loc[e["u"]].to_numpy()], new[n2i.loc[e["v"]].to_numpy()]
        ok = (u >= 0) & (v >= 0)
        self.rows = np.flatnonzero(ok)            # Problem edge index of each local edge
        self.e = e.loc[ok].reset_index(drop=True)
        self.calm = prob.edge_calm[ok]
        assert (self.calm == (self.e["lts_built_today"] <= 2).to_numpy()).all()
        self.length = prob.edge_len[ok]
        self.u, self.v = u[ok].astype(np.int64), v[ok].astype(np.int64)
        m, n = len(self.u), len(keep)
        a = np.concatenate([self.u, self.v]); b = np.concatenate([self.v, self.u]); ee = np.concatenate([np.arange(m)] * 2)
        o = np.argsort(a, kind="stable")
        self.indptr = np.concatenate([[0], np.cumsum(np.bincount(a, minlength=n))]).astype(np.int64)
        self.nbr, self.arc_edge, self.arc_src = b[o].astype(np.int64), ee[o].astype(np.int64), a[o].astype(np.int64)
        self.nodes = keep
        self.xy = xy[keep]
        self.st = st
        z = node_elevation(prob, keep)
        br = self.e["bridge"].notna().to_numpy()
        nb, na = np.bincount(np.concatenate([self.u[br], self.v[br]]), minlength=n), np.bincount(a, minlength=n)
        z[(nb > 0) & (nb == na)] = np.nan         # mid-bridge: contours describe the ground below, not the deck
        self.z = z
        # walk-up access: every node on the main network within access_m (at least the nearest one)
        lab = self._giant()
        idx = np.flatnonzero(lab)
        tree = cKDTree(self.xy[idx])
        self.acc = self._access(tree, idx, access_m)
        self.acc_near = self._access(tree, idx, 0.0)

    def _giant(self):
        from scipy.sparse.csgraph import connected_components
        n = len(self.xy)
        _, lab = connected_components(csr_matrix((np.ones(len(self.u)), (self.u, self.v)), shape=(n, n)), directed=False)
        return lab == np.bincount(lab).argmax()

    def _access(self, tree, idx, r):
        ptr, node, cost = [0], [], []
        for p in self.st[["x", "y"]].to_numpy():
            hit = tree.query_ball_point(p, r) if r > 0 else []
            hit = sorted(set(hit) | {int(tree.query(p)[1])})
            node += [idx[h] for h in hit]
            cost += [float(np.hypot(*(self.xy[idx[h]] - p))) for h in hit]
            ptr.append(len(node))
        return np.array(ptr, np.int64), np.array(node, np.int64), np.array(cost, float)

    def routes(self, open_, cost=None, F=None, acc=None, dmax=60000.0):
        F = np.zeros((len(self.length), 0)) if F is None else np.asarray(F, float)
        cost = self.length if cost is None else cost
        return _all_pairs(self.indptr, self.nbr, self.arc_edge, self.arc_src, self.length, cost.astype(float),
                          np.asarray(open_, bool), F, self.z, *(acc or self.acc), dmax)


AREAS = ["UT and West Campus", "Downtown", "East", "South and Zilker", "Lakeshore", "West"]


def area_of(lon, lat) -> np.ndarray:
    """Six areas split by the river, I-35, MLK / 19th St, and Lamar. Set from geography before outcomes were seen."""
    lon, lat = np.asarray(lon), np.asarray(lat)
    # I-35 centre line, read off the map: (lat, lon)
    i35 = np.interp(lat, [30.22, 30.245, 30.255, 30.265, 30.275, 30.285, 30.295], [-97.7520, -97.7365, -97.7345, -97.7342, -97.7312, -97.7252, -97.7205])
    # north shore of Lady Bird Lake: (lon, lat)
    shore = np.interp(lon, [-97.79, -97.775, -97.768, -97.757, -97.750, -97.745, -97.7426, -97.7399, -97.7346, -97.730, -97.720, -97.7125, -97.70],
                      [30.285, 30.272, 30.2700, 30.2662, 30.2628, 30.2605, 30.2565, 30.2553, 30.2505, 30.2480, 30.2470, 30.2475, 30.2475])
    out = np.full(len(lon), "Downtown", dtype=object)
    south = lat < shore
    out[south & (lon < i35)] = "South and Zilker"
    out[south & (lon >= i35)] = "Lakeshore"
    out[~south & (lon >= i35)] = "East"
    nw = ~south & (lon < i35)
    out[nw & (lat >= 30.2805) & (lon > -97.752)] = "UT and West Campus"
    out[nw & (lon <= -97.7545)] = "West"
    return out


def step_exposure() -> None:
    net = Net()
    st = net.st
    e = net.e
    calm = net.calm
    hs = ~calm
    lts = e["lts_built_today"].to_numpy()
    trail = e["highway"].isin(["cycleway", "path", "footway", "pedestrian", "track", "bridleway"]).to_numpy()
    L = net.length
    F = np.column_stack([L * hs, L * (lts == 4), L * trail])
    every = np.ones(len(L), bool)
    D, _, X, climb = net.routes(every, F=F)
    A, _, XA, _ = net.routes(every, cost=L * (1 + 0.10 * hs), F=F)     # near-ties go to the calmer street
    C, _, XC, _ = net.routes(calm, F=F)
    Ds, *_ = net.routes(every, acc=net.acc_near)
    Cs, *_ = net.routes(calm, acc=net.acc_near)
    S = len(st)
    i, j = np.meshgrid(np.arange(S), np.arange(S), indexing="ij")
    m = i != j
    xy = st[["x", "y"]].to_numpy()
    p = pd.DataFrame({
        "o": i[m], "d": j[m], "origin": st["station"].to_numpy()[i[m]], "dest": st["station"].to_numpy()[j[m]],
        "euclid_m": np.hypot(*(xy[i[m]] - xy[j[m]]).T), "direct_m": D[m], "hs_m": X[..., 0][m], "lts4_m": X[..., 1][m],
        "trail_m": X[..., 2][m], "climb_ft": climb[m], "hs_tie_m": XA[..., 0][m], "tie_len_m": A[m],
        "calm_m": C[m], "calm_trail_m": XC[..., 2][m], "direct_site_m": Ds[m], "calm_site_m": Cs[m],
    })
    # generalized cost: a high-stress mile counts as (1 + lam) calm miles, riders take the cheapest mix
    for lam in LAMBDAS:
        _, G, *_ = net.routes(every, cost=L * (1 + lam * hs))
        p[f"gc_{lam:g}"] = G[m]
    p["ratio"] = p["calm_m"] / p["direct_m"]
    p["ratio_site"] = p["calm_site_m"] / p["direct_site_m"]
    ar = area_of(st["lon"], st["lat"])
    st["area"] = ar
    st.to_parquet(OUT / "stations.parquet")
    ao, ad = ar[p["o"]], ar[p["d"]]
    south = np.isin(ar, ["South and Zilker", "Lakeshore"]); east = np.isin(ar, ["East", "Lakeshore"])
    p["river"] = (south[p["o"]] != south[p["d"]]).astype(float)
    p["i35"] = (east[p["o"]] != east[p["d"]]).astype(float)
    p["area_o"], p["area_d"] = ao, ad
    p["area_pair"] = [" | ".join(sorted(t)) for t in zip(ao, ad)]
    p.to_parquet(OUT / "pairs.parquet")
    print(st.groupby("area")["station"].agg(["size", lambda s: ", ".join(s)]).to_string())
    print(p.describe().T.to_string())


LAMBDAS = [0.0, 0.1, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0, 30.0]


# ---------------------------------------------------------------- trips
STUDENT = {"Annual", "Student Membership", "U.T. Student Membership"}
CASUAL = {"1 Day Pass", "Explorer", "Pay-as-you-ride", "3-Day Weekender", "Single Trip Ride", "Fare-free Day -40 Years of CapMetro", "I VOTED!"}


def load_trips() -> pd.DataFrame:
    t = pd.read_parquet(RAW / "coa" / "metrobike_trips.parquet")
    name = {n: MERGE.get(k, k) for k, v in STATIONS.items() for n in v[0]}
    st = pd.read_parquet(OUT / "stations.parquet")
    idx = pd.Series(np.arange(len(st)), index=st["station"])
    t["o"] = t["checkout_kiosk"].str.strip().map(name).map(idx)
    t["d"] = t["return_kiosk"].str.strip().map(name).map(idx)
    t["date"] = pd.to_datetime(t["checkout_date"].str[:10])
    t["min"] = pd.to_numeric(t["trip_duration_minutes"])
    t["group"] = np.where(t["membership_type"].isin(STUDENT), "annual_student", np.where(t["membership_type"].isin(CASUAL), "casual", "other_pass"))
    t["m"] = (t["date"].dt.year - 2024) * 12 + t["date"].dt.month - 1
    return t


def step_panel() -> None:
    t = load_trips()
    n0 = len(t)
    log = {"trips_in_file": n0, "unmapped_kiosk": int(t[["o", "d"]].isna().any(axis=1).sum())}
    t = t.dropna(subset=["o", "d"]).astype({"o": int, "d": int})
    # a kiosk's open days (either end), from all mapped trips
    use = pd.concat([t[["o", "date"]].set_axis(["s", "date"], axis=1), t[["d", "date"]].set_axis(["s", "date"], axis=1)]).drop_duplicates()
    # days the file covers at all (June and July 2026 are absent)
    day0 = pd.Timestamp("2024-01-01")
    nday = (t["date"].max() - day0).days + 1
    S = len(pd.read_parquet(OUT / "stations.parquet"))
    open_ = np.zeros((S, nday), bool)
    for s, g in use.groupby("s"):
        k = np.sort((g["date"] - day0).dt.days.to_numpy())
        for a, b in zip(k[:-1], k[1:]):
            if b - a <= 15:
                open_[s, a : b + 1] = True
        open_[s, k] = True
    covered = np.zeros(nday, bool); covered[(t["date"] - day0).dt.days.unique()] = True
    open_ &= covered
    cal = day0 + pd.to_timedelta(np.arange(nday), unit="D")
    mon = ((cal.year - 2024) * 12 + cal.month - 1).to_numpy()
    log["same_kiosk"] = int((t["o"] == t["d"]).sum())
    t = t[t["o"] != t["d"]]
    log["over_24h"] = int((t["min"] > 1440).sum())
    t = t[t["min"] <= 1440]
    log["july_2024"] = int((t["m"] == 6).sum())
    t = t[t["m"] != 6]
    p = pd.read_parquet(OUT / "pairs.parquet")
    dm = np.full((S, S), np.nan); dm[p["o"], p["d"]] = p["direct_m"]
    t["direct_m"] = dm[t["o"], t["d"]]
    t["transport"] = (t["direct_m"] / 1609.344) / (t["min"] / 60) >= 5.0
    rows = []
    for m in sorted(set(mon) - {6}):
        q = mon == m
        O = open_[:, q].astype(np.int32)
        both = O @ O.T
        i, j = np.nonzero(both >= 10)
        k = i != j
        if k.any():
            rows.append(pd.DataFrame({"m": m, "o": i[k], "d": j[k], "days": both[i[k], j[k]]}))
    a = pd.concat(rows, ignore_index=True)
    key = ["m", "o", "d"]
    g = t.groupby(key)
    cnt = pd.DataFrame({"n": g.size(), "n_transport": g["transport"].sum()})
    for lab, mask in {"n_student": t["group"] == "annual_student", "n_casual": t["group"] == "casual", "n_other": t["group"] == "other_pass",
                      "n_classic": t["bike_type"] == "classic", "n_electric": t["bike_type"] != "classic"}.items():
        cnt[lab] = t[mask].groupby(key).size()
    a = a.merge(cnt.fillna(0).reset_index(), on=key, how="left").fillna(0)
    log["kept_in_open_pair_months"] = int(a["n"].sum()); log["trips_after_rules"] = len(t)
    d = dm[a["o"], a["d"]]
    a = a[(d >= 300)].reset_index(drop=True)
    d = dm[a["o"], a["d"]]
    log["trips_300m_to_3mi"] = int(a.loc[d <= 3 * MI, "n"].sum()); log["trips_300m_plus"] = int(a["n"].sum())
    b = a[d <= 3 * MI]
    log["pair_months"] = len(b); log["pairs"] = int(b.groupby(["o", "d"]).ngroups); log["stations"] = int(b["o"].nunique()); log["months"] = int(b["m"].nunique())
    a.to_parquet(OUT / "panel.parquet")
    (OUT / "panel_log.json").write_text(json.dumps(log, indent=1))
    print(json.dumps(log, indent=1))


# ---------------------------------------------------------------- estimator
@njit(cache=True)
def _demean(Z, w, f1, f2, n1, n2, tol, maxit):
    n, K = Z.shape
    s1 = np.zeros(n1); s2 = np.zeros(n2)
    for i in range(n):
        s1[f1[i]] += w[i]; s2[f2[i]] += w[i]
    for k in range(K):
        z = Z[:, k].copy()
        a1 = np.empty(n1); a2 = np.empty(n2)
        sd = 0.0
        for i in range(n):
            sd += w[i] * z[i] * z[i]
        sd = np.sqrt(sd / w.sum()) + 1e-12
        for it in range(maxit):
            a1[:] = 0.0
            for i in range(n):
                a1[f1[i]] += w[i] * z[i]
            for g in range(n1):
                a1[g] = a1[g] / s1[g] if s1[g] > 0 else 0.0
            for i in range(n):
                z[i] -= a1[f1[i]]
            a2[:] = 0.0
            for i in range(n):
                a2[f2[i]] += w[i] * z[i]
            mx = 0.0
            for g in range(n2):
                a2[g] = a2[g] / s2[g] if s2[g] > 0 else 0.0
                if abs(a2[g]) > mx:
                    mx = abs(a2[g])
            for i in range(n):
                z[i] -= a2[f2[i]]
            if mx < tol * sd:
                break
        Z[:, k] = z
    return Z


def _ginv(H):
    """Inverse that tolerates columns the fixed effects have absorbed (their coefficient becomes 0)."""
    dg = np.sqrt(np.maximum(np.diag(H), 0))
    ok = dg > 1e-7 * max(dg.max(), 1e-300)
    out = np.zeros_like(H)
    s = dg[ok]
    out[np.ix_(ok, ok)] = np.linalg.pinv(H[np.ix_(ok, ok)] / np.outer(s, s), rcond=1e-10, hermitian=True) / np.outer(s, s)
    return out


class Fit:
    """PPML with two high-dimensional fixed effects. ``alpha`` > 0 switches the weights from variance = mu (PPML) to
    variance = mu + alpha mu^2, so that a few very busy pairs do not decide the answer."""

    def __init__(self, y, X, f1, f2, off, o, d, names, eta0=None, tol=1e-8, hdtol=1e-7, alpha=0.0, wt=None):
        wt = np.ones(len(y)) if wt is None else np.asarray(wt, float)
        # groups with no trips carry no information (their effect is minus infinity)
        keep = wt > 0
        while True:
            s1 = np.bincount(f1[keep], y[keep], minlength=f1.max() + 1); s2 = np.bincount(f2[keep], y[keep], minlength=f2.max() + 1)
            k2 = keep & (s1[f1] > 0) & (s2[f2] > 0)
            if k2.sum() == keep.sum():
                break
            keep = k2
        self.keep = keep
        wt = wt[keep]
        y, X, off, o, d = y[keep].astype(float), X[keep].astype(float), off[keep], o[keep], d[keep]
        _, f1 = np.unique(f1[keep], return_inverse=True); _, f2 = np.unique(f2[keep], return_inverse=True)
        n1, n2 = f1.max() + 1, f2.max() + 1
        self.names = list(names)
        eta = np.log((y + y.mean()) / 2) if eta0 is None else eta0[keep].copy()
        dev = np.inf
        K = X.shape[1]
        for it in range(60):
            mu = np.exp(eta)
            z = eta - off + (y - mu) / mu
            w = wt * mu / (1 + alpha * mu)
            T = _demean(np.column_stack([z, X]), w, f1, f2, n1, n2, hdtol, 2000)
            Xt = T[:, 1:]
            H = (Xt * w[:, None]).T @ Xt
            b = _ginv(H) @ ((Xt * w[:, None]).T @ T[:, 0]) if K else np.zeros(0)
            r = T[:, 0] - Xt @ b
            eta = np.clip(off + z - r, -40, 25)
            mu = np.exp(eta)
            with np.errstate(divide="ignore", invalid="ignore"):
                nd = 2 * np.sum(wt * (np.where(y > 0, y * np.log(np.where(y > 0, y, 1) / mu), 0) - (y - mu)))
                if alpha > 0:
                    nd = 2 * np.sum(wt * (np.where(y > 0, y * np.log(np.where(y > 0, y, 1) / mu), 0) - (y + 1 / alpha) * np.log((1 + alpha * y) / (1 + alpha * mu))))
            if abs(dev - nd) < tol * (0.1 + abs(nd)):
                dev = nd
                break
            dev = nd
        self.b, self.dev, self.n, self.it, self.alpha = b, dev, len(y), it, alpha
        self.mu, self.y, self.eta = mu, y, eta
        self.trips = y.sum()
        self._parts = (Xt, H, o, d)
        self.full_eta = np.full(len(keep), np.nan); self.full_eta[keep] = eta

    def se(self) -> dict[str, np.ndarray]:
        Xt, H, o, d = self._parts
        S = max(o.max(), d.max()) + 1
        s = Xt * ((self.y - self.mu) / (1 + self.alpha * self.mu))[:, None]
        Hi = _ginv(H)

        def meat(g):
            G = np.zeros((g.max() + 1, s.shape[1])); np.add.at(G, g, s); return G

        Go, Gd = meat(o), meat(d)
        dy = np.minimum(o, d) * S + np.maximum(o, d)
        Gp = meat(np.unique(o * S + d, return_inverse=True)[1])
        Gu = meat(np.unique(dy, return_inverse=True)[1])
        Gs = np.zeros((S, s.shape[1])); Gs[: len(Go)] += Go; Gs[: len(Gd)] += Gd
        c = S / (S - 1)
        two = Go.T @ Go + Gd.T @ Gd - Gp.T @ Gp
        dyad = Gs.T @ Gs - Gu.T @ Gu
        f = lambda M: np.sqrt(np.maximum(np.diag(Hi @ M @ Hi) * c, 0))
        return {"twoway": f(two), "dyadic": f(dyad), "pair": f(Gu.T @ Gu)}


def ns_basis(x, df=6, knots=None):
    """Natural cubic spline basis (no intercept); returns basis and knots."""
    if knots is None:
        knots = np.quantile(x, np.linspace(0.02, 0.98, df + 1))
    K = len(knots)
    f = lambda k: (np.clip(x - knots[k], 0, None) ** 3 - np.clip(x - knots[-1], 0, None) ** 3) / (knots[-1] - knots[k])
    last = f(K - 2)
    B = np.column_stack([x] + [f(k) - last for k in range(K - 2)])
    return (B - B.mean(0)) / B.std(0), knots


def load_model_data(max_mi=3.0, months=None):
    a = pd.read_parquet(OUT / "panel.parquet")
    p = pd.read_parquet(OUT / "pairs.parquet").drop(columns=["origin", "dest"])
    a = a.merge(p, on=["o", "d"], how="left", validate="m:1")
    a = a[a["direct_m"] <= max_mi * MI]
    if months is not None:
        a = a[a["m"].isin(months)]
    a = a.reset_index(drop=True)
    a["mi"] = a["direct_m"] / MI
    return add_calm(a)


def add_calm(a):
    a["P1"] = (a["ratio"] >= 1.30).astype(float)
    a["P2"] = np.log(np.minimum(a["ratio"], 3.0))
    a["P3"] = a["hs_m"] / MI
    return a


def design(a, level: str, extra: list[str]):
    B, _ = ns_basis(np.log(a["direct_m"].to_numpy()))
    cols, names = [B], [f"s{k}" for k in range(B.shape[1])]
    if level in ("M2", "M3"):
        c = np.column_stack([np.log(a["direct_m"] / a["euclid_m"]), a["river"], a["i35"], a["climb_ft"] / 100])
        cols.append(c); names += ["log_circuity", "river", "i35", "climb_100ft"]
    if level == "M3":
        g = pd.get_dummies(a["area_pair"]).astype(float)
        # river and I-35 are fixed within most area pairs; same-area pairs are absorbed by dropping collinear columns
        cols.append(g.to_numpy()); names += [f"A:{c}" for c in g.columns]
    if extra:
        cols.append(a[extra].to_numpy(float)); names += extra
    return np.column_stack(cols), names


def fit(a, level, extra, y="n", eta0=None, drop=None, **kw):
    X, names = design(a, level, extra)
    if drop is not None:
        k = ~drop
    else:
        k = np.ones(len(a), bool)
    S = 100
    o, d, m = (a[c].to_numpy(np.int64) for c in ("o", "d", "m"))
    X, names = _independent(X, names, extra)
    return Fit(a[y].to_numpy(float)[k], X[k], (m * S + o)[k], (m * S + d)[k], np.log(a["days"].to_numpy(float))[k], o[k], d[k], names,
               eta0=None if eta0 is None else eta0[k], **kw)


def _independent(X, names, extra):
    """M3: river and I-35 are functions of the area pair, and same-area dummies overlap the kiosk effects; keep a full-rank set."""
    if not any(n.startswith("A:") for n in names):
        return X, names
    keep = [k for k, n in enumerate(names) if n not in ("river", "i35")]
    X, names = X[:, keep], [names[k] for k in keep]
    areas = sorted({q for n in names if n.startswith("A:") for q in n[2:].split(" | ")} | set(AREAS))
    # additive part of a symmetric 6x6 table has 6 dimensions: drop the dummies for same-area pairs
    drop = {f"A:{q} | {q}" for q in areas}
    keep = [k for k, n in enumerate(names) if n not in drop]
    return X[:, keep], [names[k] for k in keep]


def jackknife(a, level, extra, y="n", base=None):
    """Leave out one kiosk at a time, as origin and as destination."""
    base = base or fit(a, level, extra, y)
    idx = [base.names.index(c) for c in extra]
    eta0 = np.where(np.isfinite(base.full_eta), base.full_eta, -5.0)
    o, d = a["o"].to_numpy(), a["d"].to_numpy()
    B, who = [], np.unique(np.concatenate([o, d]))
    for s in who:
        f = fit(a, level, extra, y, eta0=eta0, drop=(o == s) | (d == s), tol=1e-7, hdtol=1e-6)
        B.append(f.b[idx])
    B = np.array(B)
    n = len(B)
    se = np.sqrt((n - 1) / n * ((B - B.mean(0)) ** 2).sum(0))
    # A pair's score belongs to two kiosks, so deleting nodes counts within-pair noise twice; this keeps it (conservative).
    return se, B, who


def pct(b):
    return 100 * (np.exp(b) - 1)


# ---------------------------------------------------------------- fast pair-level version
def collapse(a, y="n", level="M2"):
    """One row per ordered pair. Month-by-kiosk activity from the full monthly fit becomes each pair's exposure, so
    coefficients match the monthly model to about the third decimal while each refit takes milliseconds."""
    X, names = design(a, level, [])
    f = fit(a, level, [], y=y)
    X, names = _independent(X, names, [])
    k = f.keep
    fe = f.eta - X[k] @ f.b - np.log(a["days"].to_numpy(float)[k])
    b = a[k].copy()
    b["_e"] = np.exp(fe) * b["days"]
    static = [c for c in b.columns if c not in ("m", "days", "_e") and not c.startswith("n_") and c != "n"]
    g = b.groupby(["o", "d"], sort=True)
    q = g[[c for c in static if c not in ("o", "d")]].first()
    q["n"] = g[y].sum(); q["E"] = g["_e"].sum(); q["months"] = g.size()
    q = q[q["E"] > 0].reset_index()
    q["E"] /= q["E"].mean()
    return q


def pfit(q, level, extra, drop=None, eta0=None, **kw):
    X, names = design(q, level, [])
    X, names = _independent(X, names, [])
    if drop is not None and level != "M1":            # e.g. river crossing never varies inside one area
        v = [i for i, n in enumerate(names) if X[~drop, i].std() > 0]
        X, names = X[:, v], [names[i] for i in v]
    if extra:
        X = np.column_stack([X, q[extra].to_numpy(float)]); names = names + list(extra)
    k = np.ones(len(q), bool) if drop is None else ~drop
    o, d = q["o"].to_numpy(np.int64), q["d"].to_numpy(np.int64)
    if kw.get("wt") is not None:
        kw["wt"] = kw["wt"][k]
    off = np.log(q["E"].to_numpy(float))
    f = Fit(q["n"].to_numpy(float)[k], X[k], o[k], d[k], off[k], o[k], d[k], names, eta0=None if eta0 is None else eta0[k], **kw)

    def predict(te):
        """Expected trips for held-out rows, using kiosk effects recovered from the fitted rows."""
        kk = np.flatnonzero(k)[f.keep]
        r = f.eta - off[kk] - X[kk] @ f.b
        A = np.zeros(100); B = np.zeros(100)
        for _ in range(500):
            A2 = np.bincount(o[kk], r - B[d[kk]], 100) / np.maximum(np.bincount(o[kk], minlength=100), 1)
            B2 = np.bincount(d[kk], r - A2[o[kk]], 100) / np.maximum(np.bincount(d[kk], minlength=100), 1)
            done = max(abs(A2 - A).max(), abs(B2 - B).max()) < 1e-9
            A, B = A2, B2
            if done:
                break
        so, sd = np.bincount(o[kk], minlength=100) > 0, np.bincount(d[kk], minlength=100) > 0
        t = np.flatnonzero(te); ok = so[o[t]] & sd[d[t]]
        t = t[ok]
        return ok, np.exp(X[t] @ f.b + A[o[t]] + B[d[t]] + off[t])

    f.predict = predict
    return f


def pjack(q, level, extra, base=None, mask=None, **kw):
    """Leave-one-kiosk-out jackknife. ``mask``: rows in the sample."""
    mask = np.ones(len(q), bool) if mask is None else mask
    base = base or pfit(q, level, extra, drop=~mask, **kw)
    idx = np.arange(-len(extra), 0)                   # calm terms are always last
    eta0 = np.full(len(q), -5.0); eta0[mask] = np.where(np.isfinite(base.full_eta), base.full_eta, -5.0)
    o, d = q["o"].to_numpy(), q["d"].to_numpy()
    who = np.unique(np.concatenate([o[mask], d[mask]]))
    B = np.array([pfit(q, level, extra, drop=~mask | (o == s) | (d == s), eta0=eta0, **kw).b[idx] for s in who])
    n = len(B)
    return np.sqrt((n - 1) / n * ((B - B.mean(0)) ** 2).sum(0)), B, who


# ---------------------------------------------------------------- main models
def _row(f, extra, label, level, a, jk=None):
    se = f.se()
    out = []
    for c in extra:
        k = f.names.index(c)
        r = {"sample": label, "model": level, "term": c, "beta": f.b[k], "se_dyadic": se["dyadic"][k], "se_twoway": se["twoway"][k], "se_pair": se["pair"][k],
             "deviance": f.dev, "trips": f.trips, "cells": f.n}
        if jk is not None:
            r["se_jack"] = jk[0][extra.index(c)]
        s = max(r.get("se_jack", 0), 0) or r["se_dyadic"]
        r["pct"], r["pct_lo"], r["pct_hi"] = pct(r["beta"]), pct(r["beta"] - 1.96 * s), pct(r["beta"] + 1.96 * s)
        out.append(r)
    return out


def both_ut(a):
    return ((a["area_o"] == "UT and West Campus") & (a["area_d"] == "UT and West Campus")).to_numpy()


def est_alpha(q, level="M2", mask=None):
    """Overdispersion so that the Pearson statistic equals its degrees of freedom, for the model without calm measures."""
    mask = np.ones(len(q), bool) if mask is None else mask
    al = 1.0
    for _ in range(8):
        f = pfit(q, level, [], drop=~mask, alpha=al)
        df = f.n - len(f.b) - 2 * 94
        lo, hi = 1e-3, 100.0
        for _ in range(60):
            mid = np.sqrt(lo * hi)
            v = np.sum((f.y - f.mu) ** 2 / (f.mu + mid * f.mu ** 2))
            lo, hi = (mid, hi) if v > df else (lo, mid)
        if abs(np.log(mid / al)) < 1e-3:
            break
        al = mid
    return float(al)


def step_main() -> None:
    a = load_model_data()
    q = collapse(a)
    q.to_parquet(OUT / "pair_totals.parquet")
    ut = both_ut(q)
    rows, jack = [], {}
    # month-level fits, to show the pair-level shortcut gives the same answer
    for x in ("P1", "P2", "P3"):
        rows += _row(fit(a, "M2", [x]), [x], "all, monthly model (check)", "M2", a)
    al = est_alpha(q)
    for lab, mask, alpha in (("all", np.ones(len(q), bool), 0.0), ("drop UT-internal pairs", ~ut, 0.0), ("only UT-internal pairs", ut, 0.0),
                             ("all, equal-weight", np.ones(len(q), bool), al), ("drop UT-internal pairs, equal-weight", ~ut, al)):
        for level in ("M1", "M2", "M3"):
            if lab.startswith("only UT") and level == "M3":
                continue
            for x in (["P1"], ["P2"], ["P3"], ["P1", "P3"]):
                try:
                    f = pfit(q, level, x, drop=~mask, alpha=alpha)
                    jk = pjack(q, level, x, base=f, mask=mask, alpha=alpha)
                except np.linalg.LinAlgError:
                    # river / I-35 do not vary inside UT
                    continue
                jack["; ".join([lab, level, "+".join(x)])] = {int(s): [float(v) for v in b] for s, b in zip(jk[2], jk[1])}
                r = _row(f, x, lab if len(x) == 1 else lab + ", P1 and P3 together", level, q, jk)
                rows += r
        print(pd.DataFrame(rows).tail(12)[["sample", "model", "term", "beta", "se_dyadic", "se_jack", "pct", "pct_lo", "pct_hi"]].round(3).to_string(), flush=True)
    d = pd.DataFrame(rows); d["alpha"] = np.where(d["sample"].str.contains("equal"), al, 0)
    d.to_csv(OUT / "main.csv", index=False)
    (OUT / "main_jackknife.json").write_text(json.dumps(jack))


# ---------------------------------------------------------------- placebos
def shuffle_groups(net: Net):
    """Street pieces of about 300 m with one calm status each, inside the kiosk area (kiosk extent + 1 mile)."""
    e = net.e
    c = e.geometry.centroid
    df = pd.DataFrame({"u": net.u, "v": net.v, "mx": c.x.to_numpy(), "my": c.y.to_numpy(), "corridor_miles": net.length / MI})
    st = net.st
    inside = ((df["mx"] >= st["x"].min() - MI) & (df["mx"] <= st["x"].max() + MI) & (df["my"] >= st["y"].min() - MI) & (df["my"] <= st["y"].max() + MI)).to_numpy()
    cls = e["highway"].fillna("").astype(str).to_numpy()
    name = e["name"].fillna("").astype(str).to_numpy()
    named = name != ""
    piece = np.full(len(e), -1, dtype=np.int64)
    nxt = 0
    old, pp.UNIT_M = pp.UNIT_M, 300.0
    for mask, link in ((inside & named, False), (inside & ~named, True)):
        k = np.flatnonzero(mask)
        key = np.array([f"{cls[i]}|{name[i]}|{int(net.calm[i])}" for i in k])
        q = pp._chunk(df.iloc[k].reset_index(drop=True), key, link_nodes=link)
        piece[k] = nxt + q
        nxt += q.max() + 1
    pp.UNIT_M = old
    P = pd.DataFrame({"piece": piece, "cls": cls, "calm": net.calm, "len": net.length})[piece >= 0].groupby("piece").agg(cls=("cls", "first"), calm=("calm", "first"), len=("len", "sum"))
    return piece, P


def shuffled_calm(net, piece, P, rng):
    calm = net.calm.copy()
    new = P["calm"].to_numpy().copy()
    for _, k in P.groupby("cls").indices.items():
        c = P["calm"].to_numpy()[k]
        if c.all() or not c.any():
            continue
        L = P["len"].to_numpy()[k]
        o = rng.permutation(len(k))
        new[k[o]] = np.cumsum(L[o]) - 0.5 * L[o] <= L[c].sum()     # keeps the calm share of the class by length
    m = piece >= 0
    calm[m] = new[piece[m]]
    return calm


SPECS = [("all", 0), ("noUT", 0), ("all_eq", 1), ("noUT_eq", 1)]


def _placebo_fit(q, X_cols, alpha, eta, levels=("M2", "M3")):
    ut = both_ut(q)
    row = {}
    for lab, eq in SPECS:
        drop = ut if lab.startswith("noUT") else None
        for level in levels:
            for x in X_cols:
                f = pfit(q, level, [x], drop=drop, eta0=eta[level], alpha=alpha if eq else 0.0)
                row[f"{lab}_{level}_{x}"] = f.b[-1]; row[f"{lab}_{level}_{x}_t"] = f.b[-1] / f.se()["dyadic"][-1]; row[f"{lab}_{level}_{x}_dev"] = f.dev
    return row


def _eta(q):
    out = {}
    for level in ("M2", "M3"):
        e = pfit(q, level, []).full_eta
        out[level] = np.where(np.isfinite(e), e, -5.0)
    return out


def _placebo(part: int, parts: int, draws: int = 200):
    net = Net()
    piece, P = shuffle_groups(net)
    q = pd.read_parquet(OUT / "pair_totals.parquet")
    o, d = q["o"].to_numpy(), q["d"].to_numpy()
    S = len(net.st)
    D = np.full((S, S), np.nan); pr = pd.read_parquet(OUT / "pairs.parquet"); D[pr["o"], pr["d"]] = pr["direct_m"]
    every = np.ones(len(net.length), bool)
    al, eta = est_alpha(q), _eta(q)
    if part == 0:
        cs = P.assign(calm_len=P["len"] * P["calm"]).groupby("cls")[["len", "calm_len"]].sum() / MI
        cs["pieces"] = P.groupby("cls").size()
        cs.round(2).to_csv(OUT / "placebo_classes.csv")
    rows = []
    for r in range(part, draws + 1, parts):
        calm = net.calm if r == 0 else shuffled_calm(net, piece, P, np.random.default_rng(SEED + r))
        C, *_ = net.routes(calm)
        _, _, X, _ = net.routes(every, F=(net.length * ~calm)[:, None])
        q["ratio"] = (C / D)[o, d]; q["hs_m"] = X[o, d, 0]
        q = add_calm(q)
        rows.append({"draw": r, "share_P1": q["P1"].mean(), "hs_mi": q["P3"].mean(), **_placebo_fit(q, ["P1", "P2", "P3"], al, eta)})
        if r % 10 < parts:
            pd.DataFrame(rows).to_csv(OUT / f"placebo_part{part}.csv", index=False)
            print(r, flush=True)
    pd.DataFrame(rows).to_csv(OUT / f"placebo_part{part}.csv", index=False)


def step_placebo0():
    _placebo(0, 2)


def step_placebo1():
    _placebo(1, 2)


def step_qap(draws: int = 500):
    """Permute kiosk labels of the residualized calm matrix (double semi-partialling)."""
    q = pd.read_parquet(OUT / "pair_totals.parquet")
    X, _ = design(q, "M2", [])
    S = 100
    o, d = q["o"].to_numpy(), q["d"].to_numpy()
    FE = np.zeros((len(q), 2 * S)); FE[np.arange(len(q)), o] = 1; FE[np.arange(len(q)), S + d] = 1
    Z = np.column_stack([FE, X])
    al, eta = est_alpha(q), _eta(q)
    used = np.unique(np.concatenate([o, d]))
    R = {}
    for x in ("P1", "P3"):
        res = q[x].to_numpy() - Z @ np.linalg.lstsq(Z, q[x].to_numpy(), rcond=None)[0]
        M = np.zeros((S, S)); M[o, d] = res
        R[x] = M
    rows = []
    for r in range(draws + 1):
        perm = np.arange(S)
        if r:
            perm[used] = np.random.default_rng(SEED + 7000 + r).permutation(used)
        for x in R:
            q["R" + x] = R[x][perm[o], perm[d]]
        rows.append({"draw": r, **_placebo_fit(q, ["RP1", "RP3"], al, eta, levels=("M2",))})
        if r % 25 == 0:
            pd.DataFrame(rows).to_csv(OUT / "qap.csv", index=False)
    pd.DataFrame(rows).to_csv(OUT / "qap.csv", index=False)


# ---------------------------------------------------------------- subgroups
def step_groups() -> None:
    """Pre-stated subgroups. Each outcome gets its own month-by-kiosk activity terms."""
    a = load_model_data()
    q0 = pd.read_parquet(OUT / "pair_totals.parquet")
    rows, keepB = [], {}
    first = a["m"] <= 5                                                # BCycle system: January to June 2024
    aa = {
        "annual or student members": (a, "n_student"), "casual (day, pay-as-you-ride)": (a, "n_casual"), "other pass holders": (a, "n_other"),
        "classic bikes, Jan-Jun 2024": (a[first].reset_index(drop=True), "n_classic"), "electric bikes, Jan-Jun 2024": (a[first].reset_index(drop=True), "n_electric"),
        "transport-like trips (5+ mph)": (a, "n_transport"),
        "BCycle system (Jan-Jun 2024)": (a[first].reset_index(drop=True), "n"), "new system (Aug 2024 on)": (a[~first].reset_index(drop=True), "n"),
    }
    a["n_slow"] = a["n"] - a["n_transport"]
    aa["slow, wandering trips (under 5 mph)"] = (a, "n_slow")
    qs = {k: collapse(v[0], y=v[1]) for k, v in aa.items()}
    qs["all trips"] = q0
    qs["short pairs (under 1 mile)"] = q0[q0["mi"] < 1].reset_index(drop=True)
    qs["long pairs (1 to 3 miles)"] = q0[q0["mi"] >= 1].reset_index(drop=True)
    for lab, q in qs.items():
        ut = both_ut(q)
        for sam, mask in (("all pairs", np.ones(len(q), bool)), ("drop UT-internal", ~ut)):
            if lab.startswith("long") and sam != "all pairs":
                pass
            al = est_alpha(q, mask=mask)
            for w, alpha in (("trip-weighted", 0.0), ("equal-weight", al)):
                for x in ("P1", "P3"):
                    f = pfit(q, "M2", [x], drop=~mask, alpha=alpha)
                    jk = pjack(q, "M2", [x], base=f, mask=mask, alpha=alpha)
                    r = _row(f, [x], f"{lab}; {sam}; {w}", "M2", q, jk)[0]
                    r.update(group=lab, pairs=sam, weighting=w)
                    rows.append(r)
                    keepB[(lab, sam, w, x)] = (f.b[-1], dict(zip(jk[2].tolist(), jk[1][:, 0])))
        pd.DataFrame(rows).to_csv(OUT / "groups.csv", index=False)
        print(lab, flush=True)
    cmp = []
    for A, B in (("electric bikes, Jan-Jun 2024", "classic bikes, Jan-Jun 2024"), ("casual (day, pay-as-you-ride)", "annual or student members"),
                 ("long pairs (1 to 3 miles)", "short pairs (under 1 mile)"), ("transport-like trips (5+ mph)", "slow, wandering trips (under 5 mph)")):
        for sam in ("all pairs", "drop UT-internal"):
            for w in ("trip-weighted", "equal-weight"):
                for x in ("P1", "P3"):
                    (ba, ja), (bb, jb) = keepB[(A, sam, w, x)], keepB[(B, sam, w, x)]
                    ks = sorted(set(ja) & set(jb)); dd = np.array([ja[k] - jb[k] for k in ks]); n = len(dd)
                    se = np.sqrt((n - 1) / n * ((dd - dd.mean()) ** 2).sum())
                    cmp.append({"A": A, "B": B, "pairs": sam, "weighting": w, "term": x, "diff": ba - bb, "se_jack": se, "z": (ba - bb) / se})
    pd.DataFrame(cmp).to_csv(OUT / "group_differences.csv", index=False)


# ---------------------------------------------------------------- cut-off, decay, blended cost
BINS = [1.0, 1.05, 1.10, 1.20, 1.30, 1.50, 2.0, 1e9]


def gc_fit(q, lam, drop=None, alpha=0.0, wt=None):
    """Replace distance by the blended route cost: a high-stress mile counts as (1 + lam) calm miles."""
    z = q.copy()
    c = z["calm_m"] if lam == np.inf else z[f"gc_{lam:g}"]
    keep = z["direct_m"].to_numpy()
    z["direct_m_true"] = keep
    circ = np.log(keep / z["euclid_m"].to_numpy())
    z["direct_m"] = c.to_numpy()
    z["euclid_m"] = z["direct_m"] / np.exp(circ)                       # circuity control stays that of the direct route
    return pfit(z, "M2", [], drop=drop, alpha=alpha, wt=wt)


def step_shape() -> None:
    q = pd.read_parquet(OUT / "pair_totals.parquet")
    ut = both_ut(q)
    al = est_alpha(q)
    allp = np.ones(len(q), bool)
    samples = {"all pairs; trip-weighted": (allp, 0.0), "drop UT-internal; trip-weighted": (~ut, 0.0),
               "all pairs; equal-weight": (allp, al), "drop UT-internal; equal-weight": (~ut, al)}
    # 1. bins
    rows = []
    b = pd.cut(q["ratio"], BINS, right=False, labels=False).to_numpy()
    cols = []
    for k in range(1, len(BINS) - 1):
        q[f"B{k}"] = (b == k).astype(float); cols.append(f"B{k}")
    for lab, (mask, alpha) in samples.items():
        f = pfit(q, "M2", cols, drop=~mask, alpha=alpha)
        jk = pjack(q, "M2", cols, base=f, mask=mask, alpha=alpha)
        for k, r in enumerate(_row(f, cols, lab, "M2", q, jk), start=1):
            r.update(lo=BINS[k], hi=BINS[k + 1], pairs=int((mask & (b == k)).sum()), trips_in_bin=float(q["n"][mask & (b == k)].sum()))
            rows.append(r)
        rows.append({"sample": lab, "term": "B0", "lo": 1.0, "hi": 1.05, "pct": 0.0, "pairs": int((mask & (b == 0)).sum()), "trips_in_bin": float(q["n"][mask & (b == 0)].sum())})
    pd.DataFrame(rows).to_csv(OUT / "ratio_bins.csv", index=False)
    print("bins", flush=True)
    # 2. best single cut-off and best k, with a kiosk bootstrap
    cuts = np.round(np.arange(1.05, 2.01, 0.05), 2)
    lams = LAMBDAS + [np.inf]
    rng = np.random.default_rng(SEED)
    S = 100
    used = np.unique(np.concatenate([q["o"], q["d"]]))
    out = []
    for lab, (mask, alpha) in samples.items():
        base = pfit(q, "M2", [], drop=~mask, alpha=alpha)
        for rep in range(0, 101):
            wt = None
            if rep:
                c = np.bincount(rng.choice(used, len(used)), minlength=S).astype(float)
                wt = c[q["o"]] * c[q["d"]]
            db = base.dev if rep == 0 else pfit(q, "M2", [], drop=~mask, alpha=alpha, wt=wt).dev
            for c in cuts:
                q["_c"] = (q["ratio"] >= c).astype(float)
                f = pfit(q, "M2", ["_c"], drop=~mask, alpha=alpha, wt=wt)
                out.append({"sample": lab, "rep": rep, "kind": "cut", "value": c, "gain": db - f.dev, "beta": f.b[-1]})
            for l in lams:
                f = gc_fit(q, l, drop=~mask, alpha=alpha, wt=wt)
                out.append({"sample": lab, "rep": rep, "kind": "k", "value": l, "gain": db - f.dev, "beta": np.nan})
            if rep % 20 == 0:
                pd.DataFrame(out).to_csv(OUT / "profile.csv", index=False); print(lab, rep, flush=True)
    pd.DataFrame(out).to_csv(OUT / "profile.csv", index=False)


def step_race(reps: int = 5) -> None:
    """Held-out pairs: which measure predicts trips best?"""
    q = pd.read_parquet(OUT / "pair_totals.parquet")
    q["mi_extra"] = (q["calm_m"] - q["direct_m"]) / MI
    q["cut130"] = q["P1"]; q["logratio"] = q["P2"]; q["hs_mi"] = q["P3"]; q["hs_share"] = q["hs_m"] / q["direct_m"]; q["lts4_mi"] = q["lts4_m"] / MI
    for h in (0.1, 0.25, 0.5):
        q[f"decay_{h:g}"] = 1 - np.exp(-q["mi_extra"] / h)
    for c in (1.05, 1.1, 1.2, 1.5):
        q[f"cut{int(c * 100)}"] = (q["ratio"] >= c).astype(float)
    ut = both_ut(q); al = est_alpha(q)
    S = 100
    o, d = q["o"].to_numpy(np.int64), q["d"].to_numpy(np.int64)
    dy = np.unique(np.minimum(o, d) * S + np.maximum(o, d), return_inverse=True)[1]
    ones = ["cut105", "cut110", "cut120", "cut130", "cut150", "logratio", "decay_0.1", "decay_0.25", "decay_0.5", "hs_mi", "hs_share", "lts4_mi"]
    models = {"distance only": ("x", [])} | {m: ("x", [m]) for m in ones} | {f"blend k={l:g}": ("g", l) for l in [0.1, 0.25, 0.5, 1.0, 2.0, 5.0, np.inf]}

    def dev(y, mu, alpha):
        t = np.where(y > 0, y * np.log(np.where(y > 0, y, 1) / mu), 0)
        return 2 * (t - (y - mu)).sum() if alpha == 0 else 2 * (t - (y + 1 / alpha) * np.log((1 + alpha * y) / (1 + alpha * mu))).sum()

    rows = []
    for lab, mask, alpha in (("all pairs; trip-weighted", np.ones(len(q), bool), 0.0), ("drop UT-internal; trip-weighted", ~ut, 0.0),
                             ("all pairs; equal-weight", np.ones(len(q), bool), al), ("drop UT-internal; equal-weight", ~ut, al)):
        for rep in range(reps):
            fold = np.random.default_rng(SEED + rep).integers(0, 10, dy.max() + 1)[dy]
            for k in range(10):
                tr = mask & (fold != k); te = mask & (fold == k)
                for name, (kind, v) in models.items():
                    f = pfit(q, "M2", v, drop=~tr, alpha=alpha) if kind == "x" else gc_fit(q, v, drop=~tr, alpha=alpha)
                    ok, mu = f.predict(te)
                    rows.append({"sample": lab, "rep": rep, "fold": k, "model": name, "dev": dev(q["n"].to_numpy(float)[te][ok], mu, alpha), "n": int(ok.sum())})
        r = pd.DataFrame(rows); r.to_csv(OUT / "race.csv", index=False); print(lab, flush=True)


# ---------------------------------------------------------------- openings
@njit(cache=True)
def _demean3(Z, w, f, ng, tol, maxit):
    n, K = Z.shape
    G = f.shape[0]
    top = ng.max()
    s = np.zeros((G, top))
    for g in range(G):
        for i in range(n):
            s[g, f[g, i]] += w[i]
    W = w.sum()
    for k in range(K):
        z = Z[:, k].copy()
        sd = 0.0
        for i in range(n):
            sd += w[i] * z[i] * z[i]
        sd = np.sqrt(sd / W) + 1e-12
        for it in range(maxit):
            mx = 0.0
            for g in range(G):
                a = np.zeros(ng[g])
                for i in range(n):
                    a[f[g, i]] += w[i] * z[i]
                for h in range(ng[g]):
                    a[h] = a[h] / s[g, h] if s[g, h] > 0 else 0.0
                    if g > 0 and abs(a[h]) > mx:
                        mx = abs(a[h])
                for i in range(n):
                    z[i] -= a[f[g, i]]
            if mx < tol * sd:
                break
        Z[:, k] = z
    return Z


def ppml_fe(y, X, fes, off, o, d, eta0=None, tol=1e-8, hdtol=1e-6):
    """PPML with any number of fixed effects. Returns coefficients and dyadic and pair-clustered errors."""
    keep = np.ones(len(y), bool)
    while True:
        k2 = keep.copy()
        for f in fes:
            k2 &= np.bincount(f[keep], y[keep], minlength=f.max() + 1)[f] > 0
        if k2.sum() == keep.sum():
            break
        keep = k2
    y, X, off, o, d = y[keep].astype(float), X[keep].astype(float), off[keep], o[keep], d[keep]
    F = np.vstack([np.unique(f[keep], return_inverse=True)[1] for f in fes]).astype(np.int64)
    ng = F.max(axis=1) + 1
    eta = np.log((y + y.mean()) / 2) if eta0 is None else eta0[keep]
    dev = np.inf
    for _ in range(80):
        mu = np.exp(eta); z = eta - off + (y - mu) / mu
        T = _demean3(np.column_stack([z, X]), mu, F, ng, hdtol, 5000)
        Xt = T[:, 1:]; H = (Xt * mu[:, None]).T @ Xt
        b = _ginv(H) @ ((Xt * mu[:, None]).T @ T[:, 0])
        eta = np.clip(off + z - (T[:, 0] - Xt @ b), -40, 25); mu = np.exp(eta)
        nd = 2 * np.sum(np.where(y > 0, y * np.log(np.where(y > 0, y, 1) / mu), 0) - (y - mu))
        if abs(dev - nd) < tol * (0.1 + abs(nd)):
            break
        dev = nd
    s = Xt * (y - mu)[:, None]; Hi = _ginv(H); S = 100
    Gs = np.zeros((S, X.shape[1])); np.add.at(Gs, o, s); np.add.at(Gs, d, s)
    u = np.unique(np.minimum(o, d) * S + np.maximum(o, d), return_inverse=True)[1]
    Gu = np.zeros((u.max() + 1, X.shape[1])); np.add.at(Gu, u, s)
    f = lambda M: np.sqrt(np.maximum(np.diag(Hi @ M @ Hi), 0))
    fe = np.full(len(keep), np.nan); fe[keep] = eta
    return {"b": b, "dyadic": f(Gs.T @ Gs - Gu.T @ Gu), "pair": f(Gu.T @ Gu), "dev": nd, "eta": fe, "n": len(y)}


def _recent_edges(net, before: str):
    """Edges changed by projects finished January 2024 to July 2026, with what they were like before.

    ``before``: 'none' = the street had no bike facility; 'paint' = protected-lane projects replaced a painted lane.
    New off-street trail did not exist before (closed to everyone in earlier months)."""
    import geopandas as gpd

    from atx_bike.network.builder import normalize_coa_facility_tier
    from atx_bike.network.lts import score_segment_lts
    from atx_bike.spatial import conflate_lines_by_buffer_and_bearing

    m = gpd.read_parquet(RAW / "coa" / "aaa_moped_lines.parquet").to_crs(CFG.metric_crs)
    m["done"] = pd.to_datetime(m["substantial_completion_date"], unit="ms")
    m = m[(m["current_phase_name_simple"] == "Complete") & (m["done"] >= "2024-01-01") & (m["done"] < "2026-08-01")].sort_values("done").reset_index(drop=True)
    m["rid"] = m.index
    r = conflate_lines_by_buffer_and_bearing(net.e, m, ["rid"], buffer_m=20.0)["rid"]
    k = np.flatnonzero(r.notna().to_numpy())
    rid = r.to_numpy()[k].astype(int)
    e = net.e.iloc[k]
    trail = e["highway"].isin(["cycleway", "path", "footway", "pedestrian", "track"]).to_numpy()
    comp = m["component_name_full"].to_numpy()[rid]
    pre_calm = np.zeros(len(k), bool); absent = np.zeros(len(k), bool)
    for i, (_, x) in enumerate(e.iterrows()):
        c = str(comp[i])
        if trail[i]:
            absent[i] = c.startswith("Trail")       # an on-street project next to an existing path leaves the path as it was
            pre_calm[i] = not absent[i]
            continue
        fac = "bike_lane" if (before == "paint" and c.startswith("Bike Lane")) else "none"
        pre_calm[i] = score_segment_lts(highway=x["highway"], speed_mph=x["effective_speed_mph"], lanes=x["effective_lanes"], aadt=x["aadt"], facility_class=fac) <= 2
    now = net.calm[k]
    ch = (absent | (~pre_calm & now))
    done = m["done"].to_numpy()[rid]
    mon = (pd.DatetimeIndex(done).year - 2024) * 12 + pd.DatetimeIndex(done).month - 1
    return pd.DataFrame({"edge": k, "rid": rid, "project": m["project_name"].to_numpy()[rid], "done": done, "month": mon, "absent": absent, "len": net.length[k]})[ch]


def step_openings() -> None:
    net = Net()
    a0 = pd.read_parquet(OUT / "panel.parquet")
    pr = pd.read_parquet(OUT / "pairs.parquet")
    a0 = a0.merge(pr[["o", "d", "direct_m", "area_o", "area_d"]], on=["o", "d"])
    a0 = a0[a0["direct_m"] <= 3 * MI].sort_values(["m", "o", "d"]).reset_index(drop=True)
    months = np.sort(a0["m"].unique())
    st = pd.read_parquet(OUT / "stations.parquet")["station"].to_numpy()
    res, treat_rows = [], []
    for before in ("none", "paint"):
        ch = _recent_edges(net, before)
        print(before, ch.groupby(["month", "project"])["len"].sum().round().to_string(), flush=True)
        state = {}
        ratio, direct, hs = (np.full(len(a0), np.nan) for _ in range(3))
        for m in months:
            fut = ch[ch["month"] >= m]                       # opens during month m or later: not yet there
            key = tuple(sorted(fut["edge"]))
            if key not in state:
                op = np.ones(len(net.length), bool); op[fut.loc[fut["absent"], "edge"]] = False
                calm = net.calm.copy(); calm[fut["edge"]] = False
                D, _, X, _ = net.routes(op, F=(net.length * ~calm)[:, None])
                C, *_ = net.routes(calm & op)
                state[key] = (D, C, X[..., 0])
            D, C, H = state[key]
            k = (a0["m"] == m).to_numpy()
            o, d = a0["o"].to_numpy()[k], a0["d"].to_numpy()[k]
            ratio[k] = (C / D)[o, d]; direct[k] = D[o, d]; hs[k] = H[o, d] / MI
        a = a0.copy()
        a["ratio"], a["dir_t"], a["hs_t"] = ratio, direct, hs
        a["era"] = (a["m"] > 6).astype(int)
        a["P1"] = (a["ratio"] >= 1.30).astype(float); a["P2"] = np.log(np.minimum(a["ratio"], 3)); a["P3"] = a["hs_t"]
        a["ldir"] = np.log(a["dir_t"])
        g = a.groupby(["o", "d", "era"])
        s = g.agg(r0=("ratio", "first"), r1=("ratio", "last"), rmax=("ratio", "max"), n=("n", "sum"), months=("m", "size"), P1a=("P1", "first"), P1b=("P1", "last"), h0=("P3", "first"), h1=("P3", "last"),
                  d0=("dir_t", "first"), d1=("dir_t", "last")).reset_index()
        s["treated"] = ((s["r0"].clip(upper=5) - s["r1"].clip(upper=5)) >= 0.10) | ((s["P1a"] == 1) & (s["P1b"] == 0))
        s["flip"] = (s["P1a"] == 1) & (s["P1b"] == 0)
        # first month in the improved state
        a = a.merge(s[["o", "d", "era", "treated", "flip", "r0", "r1"]], on=["o", "d", "era"])
        a["better"] = a["treated"] & (a["ratio"].clip(upper=5) <= a["r1"].clip(upper=5) + 0.02)
        first = a[a["better"]].groupby(["o", "d", "era"])["m"].min().rename("m0")
        a = a.merge(first.reset_index(), on=["o", "d", "era"], how="left")
        a["post"] = (a["treated"] & (a["m"] >= a["m0"])).astype(float)
        pre = a[a["treated"] & (a["m"] < a["m0"])].groupby(["o", "d", "era"]).size()
        a["lead"] = (a["treated"] & (a["m"] < a["m0"]) & (a["m"] >= a["m0"] - 4)).astype(float)
        a.to_parquet(OUT / f"openings_panel_{before}.parquet")
        T = s[s["treated"]].merge(pre.rename("pre_months").reset_index(), on=["o", "d", "era"], how="left").merge(first.reset_index(), on=["o", "d", "era"], how="left")
        T["origin"], T["dest"], T["before"] = st[T["o"]], st[T["d"]], before
        treat_rows.append(T)
        kiosks = len(set(T["o"]) | set(T["d"]))
        X = lambda c: a[c].to_numpy(float).reshape(len(a), -1)
        o, d, m = (a[c].to_numpy(np.int64) for c in ("o", "d", "m"))
        fes = [(o * 100 + d) * 2 + a["era"].to_numpy(np.int64), m * 100 + o, m * 100 + d]
        ut = ((a["area_o"] == "UT and West Campus") & (a["area_d"] == "UT and West Campus")).to_numpy()
        for sam, k in (("all pairs", np.ones(len(a), bool)), ("drop UT-internal", ~ut), ("new system only (Aug 2024 on)", a["era"].to_numpy() == 1)):
            for lab, cols in (("treated x after", ["post"]), ("treated x after, with 4-month lead", ["post", "lead"]), ("no calm route <1.30 (time-varying)", ["P1", "ldir"]),
                              ("log calm ratio (time-varying)", ["P2", "ldir"]), ("high-stress miles (time-varying)", ["P3", "ldir"])):
                r = ppml_fe(a["n"].to_numpy(float)[k], X(cols)[k], [f[k] for f in fes], np.log(a["days"].to_numpy(float))[k], o[k], d[k])
                idx = 0
                # leave-one-kiosk-out jackknife over the kiosks that touch a treated pair, scaled to all kiosks is not defined; use dyadic errors
                row = {"before": before, "sample": sam, "model": lab, "beta": r["b"][idx], "se_dyadic": r["dyadic"][idx], "se_pair": r["pair"][idx],
                       "treated_pairs": int(s["treated"].sum()), "treated_flip_130": int(s["flip"].sum()), "treated_kiosks": kiosks, "cells": r["n"]}
                if len(cols) > 1 and cols[1] == "lead":
                    row["lead_beta"], row["lead_se"] = r["b"][1], r["dyadic"][1]
                row["pct"] = pct(row["beta"]); row["pct_lo"] = pct(row["beta"] - 1.96 * row["se_dyadic"]); row["pct_hi"] = pct(row["beta"] + 1.96 * row["se_dyadic"])
                row["mde_pct"] = pct(2.8 * row["se_dyadic"])
                res.append(row); print({k2: (round(v, 3) if isinstance(v, float) else v) for k2, v in row.items()}, flush=True)
            pd.DataFrame(res).to_csv(OUT / "openings.csv", index=False)
    pd.concat(treat_rows).to_csv(OUT / "openings_treated_pairs.csv", index=False)


def step_events() -> None:
    """The openings test one event at a time (post hoc: added because 140 'treated' pairs hang on a single after-month, August 2026)."""
    a = pd.read_parquet(OUT / "openings_panel_none.parquet")
    ut = ((a["area_o"] == "UT and West Campus") & (a["area_d"] == "UT and West Campus")).to_numpy()
    tr = a["treated"].to_numpy()
    m0 = a["m0"].fillna(-1).to_numpy()
    era = a["era"].to_numpy()
    ev = {"Barton Springs Rd path, Feb-Mar 2024": ((m0 <= 3) & (era == 0), 0), "Trinity, San Jacinto, Red River lanes, Jan-Feb 2025": ((m0 == 14), 1),
          "all events except Waller Creek trail (May 2026)": (m0 != 31, None)}
    rows = []
    for lab, (t, only) in ev.items():
        k0 = (~tr | t) if only is None else ((~tr | (tr & t)) & (era == only))
        for sam, extra in (("all pairs", np.ones(len(a), bool)), ("drop UT-internal", ~ut)):
            k = k0 & extra
            o, d, m = (a[c].to_numpy(np.int64)[k] for c in ("o", "d", "m"))
            fes = [(o * 100 + d) * 2 + era[k], m * 100 + o, m * 100 + d]
            for mod, cols in (("treated x after", ["post"]), ("with 4-month lead", ["post", "lead"])):
                r = ppml_fe(a["n"].to_numpy(float)[k], a[cols].to_numpy(float)[k], fes, np.log(a["days"].to_numpy(float))[k], o, d)
                b, se = r["b"][0], r["dyadic"][0]
                tt = a[k & tr & t]
                rows.append({"event": lab, "pairs": sam, "model": mod, "beta": b, "se_dyadic": se, "se_pair": r["pair"][0], "pct": pct(b), "pct_lo": pct(b - 1.96 * se), "pct_hi": pct(b + 1.96 * se), "mde_pct": pct(2.8 * se),
                             "treated_pairs": int(tt.groupby(["o", "d"]).ngroups), "treated_trips": float(tt["n"].sum()), "treated_kiosks": len(set(tt["o"]) | set(tt["d"])),
                             "lead_pct": pct(r["b"][1]) if len(cols) > 1 else np.nan, "lead_se": r["dyadic"][1] if len(cols) > 1 else np.nan})
    d = pd.DataFrame(rows); d.to_csv(OUT / "openings_events.csv", index=False); print(d.round(3).to_string())


# ---------------------------------------------------------------- extra checks
def _ols_fe(y, X, o, d, wt=None):
    """OLS with origin and destination effects."""
    wt = np.ones(len(y)) if wt is None else wt
    T = _demean(np.column_stack([y, X]).astype(float), wt.astype(float), o.astype(np.int64), d.astype(np.int64), 100, 100, 1e-10, 5000)
    Xt = T[:, 1:]
    b = _ginv((Xt * wt[:, None]).T @ Xt) @ ((Xt * wt[:, None]).T @ T[:, 0])
    r = T[:, 0] - Xt @ b
    return b, 1 - (wt * r ** 2).sum() / (wt * T[:, 0] ** 2).sum()


def _jack(fun, o, d):
    full = np.atleast_1d(fun(np.ones(len(o), bool)))
    who = np.unique(np.concatenate([o, d]))
    B = np.array([np.atleast_1d(fun((o != s) & (d != s))) for s in who]); n = len(B)
    return full, np.sqrt((n - 1) / n * ((B - B.mean(0)) ** 2).sum(0))


def step_duration() -> None:
    """Do trips on pairs with a longer calm route take longer? Electric fleet only (August 2024 on), fast quartile of trip time."""
    net = Net()
    every = np.ones(len(net.length), bool)
    hs = ~net.calm
    p = pd.read_parquet(OUT / "pairs.parquet")
    for lam in LAMBDAS[1:]:
        L, *_ = net.routes(every, cost=net.length * (1 + lam * hs))
        p[f"len_{lam:g}"] = L[p["o"], p["d"]]
    t = load_trips().dropna(subset=["o", "d"]).astype({"o": int, "d": int})
    t = t[(t["o"] != t["d"]) & (t["m"] > 6) & (t["min"] <= 180)]
    rows = []
    for qtl in (0.10, 0.25, 0.50):
        for nmin in (20, 50):
            g = t.groupby(["o", "d"])["min"].agg(n="size", q=lambda v: v.quantile(qtl)).reset_index()
            z = g[g["n"] >= nmin].merge(p, on=["o", "d"])
            z = z[(z["direct_m"] >= 300) & (z["direct_m"] <= 3 * MI) & (z["ratio"] <= 3)].reset_index(drop=True)
            o, d = z["o"].to_numpy(), z["d"].to_numpy()
            mi, ex = z["direct_m"].to_numpy() / MI, (z["calm_m"] - z["direct_m"]).to_numpy() / MI
            ctl = np.column_stack([z["climb_ft"] / 100])
            for sam, m in (("all pairs", np.ones(len(z), bool)), ("drop UT-internal", ~both_ut(z)), ("calm route 10%+ longer", (z["ratio"] >= 1.10).to_numpy())):
                f = lambda k: (lambda b: [b[1] / b[0], b[0], b[1]])(_ols_fe(z["q"].to_numpy()[k & m], np.column_stack([mi, ex, ctl])[k & m], o[k & m], d[k & m])[0])
                full, se = _jack(f, o, d)
                B, _ = ns_basis(np.log(z["direct_m"].to_numpy()))
                g2 = lambda k: _ols_fe(np.log(z["q"].to_numpy()[k & m]), np.column_stack([B, np.log(z["ratio"]), ctl])[k & m], o[k & m], d[k & m])[0][B.shape[1]]
                e, ese = _jack(g2, o, d)
                rows.append({"quantile": qtl, "min_trips": nmin, "sample": sam, "pairs": int(m.sum()), "share_on_calm": full[0], "share_se": se[0], "min_per_direct_mile": full[1], "min_per_extra_calm_mile": full[2],
                             "loglog_slope": e[0], "loglog_se": ese[0]})
                print({a: (round(b, 3) if isinstance(b, float) else b) for a, b in rows[-1].items()}, flush=True)
            if qtl == 0.25 and nmin == 20:
                r2 = []
                for sam, m in (("all pairs", np.ones(len(z), bool)), ("calm route 10%+ longer", (z["ratio"] >= 1.10).to_numpy())):
                    for lam in LAMBDAS + [np.inf]:
                        L = z["direct_m"] if lam == 0 else z["calm_m"] if lam == np.inf else z[f"len_{lam:g}"]
                        b, r = _ols_fe(z["q"].to_numpy()[m], np.column_stack([L / MI, ctl])[m], o[m], d[m])
                        r2.append({"sample": sam, "k": lam, "within_r2": r, "pairs": int(m.sum())})
                pd.DataFrame(r2).to_csv(OUT / "duration_route_fit.csv", index=False); print(pd.DataFrame(r2).round(4).to_string())
    pd.DataFrame(rows).to_csv(OUT / "duration.csv", index=False)


def step_lodes() -> None:
    """Negative control: all-mode commutes between kiosk catchments (nearest kiosk within 600 m of each block)."""
    import geopandas as gpd

    blk = gpd.read_parquet(RAW / "census" / "census_blocks_2020_austin.parquet").to_crs(CFG.metric_crs)
    c = blk.geometry.centroid
    st = pd.read_parquet(OUT / "stations.parquet")
    dist, j = cKDTree(st[["x", "y"]].to_numpy()).query(np.column_stack([c.x, c.y]))
    near = pd.Series(np.where(dist <= 600, j, -1), index=blk["GEOID20"].astype(str))
    od = pd.read_parquet(RAW / "census" / "lodes_od_2024_austin.parquet")
    od["o"] = od["h_geocode"].astype(str).map(near); od["d"] = od["w_geocode"].astype(str).map(near)
    od = od[(od["o"] >= 0) & (od["d"] >= 0) & (od["o"] != od["d"])]
    y = od.groupby(["o", "d"])["total_jobs"].sum()
    p = pd.read_parquet(OUT / "pairs.parquet")
    p = p[(p["direct_m"] >= 300) & (p["direct_m"] <= 3 * MI)].reset_index(drop=True)
    p["n"] = y.reindex(pd.MultiIndex.from_frame(p[["o", "d"]])).fillna(0).to_numpy()
    p["E"] = 1.0
    p = add_calm(p)
    print("jobs", p["n"].sum(), "pairs with jobs", (p["n"] > 0).sum())
    qb = pd.read_parquet(OUT / "pair_totals.parquet")
    ut, utb = both_ut(p), both_ut(qb)
    rows = []
    for sam, m, mb in (("all pairs", np.ones(len(p), bool), np.ones(len(qb), bool)), ("drop UT-internal", ~ut, ~utb)):
        for w in ("trip-weighted", "equal-weight"):
            al, alb = (0.0, 0.0) if w == "trip-weighted" else (est_alpha(p, mask=m), est_alpha(qb))
            for x in ("P1", "P2", "P3"):
                f = pfit(p, "M2", [x], drop=~m, alpha=al); jk = pjack(p, "M2", [x], base=f, mask=m, alpha=al)
                fb = pfit(qb, "M2", [x], drop=~mb, alpha=alb); jb = pjack(qb, "M2", [x], base=fb, mask=mb, alpha=alb)
                r = _row(f, [x], "all-mode commutes", "M2", p, jk)[0]
                ja, jj = dict(zip(jk[2].tolist(), jk[1][:, 0])), dict(zip(jb[2].tolist(), jb[1][:, 0]))
                ks = sorted(set(ja) & set(jj)); dd = np.array([jj[k] - ja[k] for k in ks]); n = len(dd)
                r.update(pairs=sam, weighting=w, bike_beta=fb.b[-1], bike_se=jb[0][0], bike_minus_all=fb.b[-1] - f.b[-1], diff_se=float(np.sqrt((n - 1) / n * ((dd - dd.mean()) ** 2).sum())))
                rows.append(r)
    d = pd.DataFrame(rows); d.to_csv(OUT / "lodes_control.csv", index=False)
    print(d[["pairs", "weighting", "term", "beta", "se_jack", "pct", "pct_lo", "pct_hi", "bike_beta", "bike_se", "bike_minus_all", "diff_se"]].round(3).to_string())


def step_sens() -> None:
    """Snapping, distance range, lakefront, and a looser definition of stress."""
    net = Net()
    lts = net.e["lts_built_today"].to_numpy()
    C3, *_ = net.routes(lts <= 3)
    q = pd.read_parquet(OUT / "pair_totals.parquet")
    q["ratio3"] = C3[q["o"], q["d"]] / q["direct_m"]
    butler = net.e["name"].fillna("").str.contains("Butler", case=False).to_numpy()
    print("Butler trail km", net.length[butler].sum() / 1000)
    bn = np.unique(np.concatenate([net.u[butler], net.v[butler]]))
    dl, _ = cKDTree(net.xy[bn]).query(net.st[["x", "y"]].to_numpy())
    lake = dl <= 250
    print("lakefront kiosks:", ", ".join(net.st["station"][lake]))
    a6 = load_model_data(max_mi=20.0); q6 = collapse(a6)
    q["trail_share"] = q["calm_trail_m"] / q["calm_m"]
    sets = {
        "main": (q, {}), "site snapping (nearest node)": (q.assign(ratio=q["ratio_site"].fillna(np.inf)), {}),
        "all distances over 300 m": (q6, {}), "drop pairs with both kiosks on the lake trail": (q[~(lake[q["o"]] & lake[q["d"]])].reset_index(drop=True), {}),
        "stress = LTS 4 only": (q.assign(ratio=q["ratio3"], hs_m=q["lts4_m"]), {}),
        "high-stress miles, near-ties to calmer street": (q.assign(hs_m=q["hs_tie_m"]), {}),
    }
    st = net.st["station"].to_numpy()
    k = (st[q["o"]] != "26th/Nueces") & (st[q["d"]] != "26th/Nueces")
    sets["drop the 26th/Nueces kiosk"] = (q[k].reset_index(drop=True), {})
    rows = []
    for lab, (z, _) in sets.items():
        z = add_calm(z.copy())
        ut = both_ut(z)
        for sam, m in (("all pairs", np.ones(len(z), bool)), ("drop UT-internal", ~ut)):
            al = est_alpha(z, mask=m)
            for w, alpha in (("trip-weighted", 0.0), ("equal-weight", al)):
                for x in ("P1", "P2", "P3"):
                    f = pfit(z, "M2", [x], drop=~m, alpha=alpha); jk = pjack(z, "M2", [x], base=f, mask=m, alpha=alpha)
                    r = _row(f, [x], lab, "M2", z, jk)[0]; r.update(pairs=sam, weighting=w, share_P1=z["P1"][m].mean()); rows.append(r)
        pd.DataFrame(rows).to_csv(OUT / "sensitivity.csv", index=False); print(lab, flush=True)


def step_reach() -> None:
    """How far can this travel? Compare the kiosk area with the rest of the city."""
    prob, e = _master()
    st = pd.read_parquet(OUT / "stations.parquet"); pa = pd.read_parquet(OUT / "panel.parquet")
    act = np.unique(pa.loc[pa["m"] >= 12, "o"])
    tree = cKDTree(st.iloc[act][["x", "y"]].to_numpy())
    dn, _ = tree.query(prob.node_xy)
    out = {}
    op = prob.edge_calm
    for nm in ("commute", "everyday"):
        t = prob.trips[nm]
        ok = prob.unlocked(nm, op)
        for r in (400, 800):
            k = (dn[t.src] <= r) & (dn[t.dst] <= r)
            out[f"{nm}: share of trips with both ends within {r} m of a kiosk"] = float(t.w[k].sum() / t.w.sum())
            out[f"{nm}: share with a calm route today, both ends within {r} m"] = float(t.w[k & ok].sum() / t.w[k].sum())
        out[f"{nm}: share with a calm route today, citywide"] = float(t.w[ok].sum() / t.w.sum())
    cx = e.geometry.centroid
    de, _ = tree.query(np.column_stack([cx.x, cx.y]))
    hs = ~prob.edge_calm & e["in_austin_fp"].to_numpy(bool) & ~e["highway"].isin(["motorway", "motorway_link", "trunk", "trunk_link"]).to_numpy()
    for lab, k in (("within 1 mile of a kiosk", hs & (de <= MI)), ("rest of Austin", hs & (de > MI))):
        w = prob.edge_miles[k]; s = e["effective_speed_mph"].to_numpy()[k]; ln = e["effective_lanes"].to_numpy()[k]
        out[f"high-stress street miles, {lab}"] = float(w.sum())
        out[f"share posted 40 mph or more, {lab}"] = float(w[s >= 40].sum() / w.sum())
        out[f"share posted 35 mph or less, {lab}"] = float(w[s <= 35].sum() / w.sum())
        out[f"length-weighted mean speed, {lab}"] = float((w * s).sum() / w.sum())
        out[f"share with 4 or more lanes, {lab}"] = float(w[ln >= 4].sum() / w.sum())
    (OUT / "reach.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))


def step_stress4() -> None:
    """Post hoc (not in the plan): is it only the worst streets that matter? LTS 3 is mostly painted lanes or two-lane streets at
    30-35 mph; LTS 4 is wider and faster. Splits 'no calm route' by which kind of street blocks it."""
    net = Net()
    lts = net.e["lts_built_today"].to_numpy()
    C3, *_ = net.routes(lts <= 3)
    q = pd.read_parquet(OUT / "pair_totals.parquet")
    q["ratio3"] = C3[q["o"], q["d"]] / q["direct_m"]
    q["worst"] = (q["ratio3"] >= 1.30).astype(float)                                    # even using LTS 3 streets, no route under 1.3
    q["mild"] = ((q["ratio"] >= 1.30) & (q["ratio3"] < 1.30)).astype(float)              # only LTS 3 streets stand in the way
    q["lts3_mi"] = (q["hs_m"] - q["lts4_m"]) / MI; q["lts4_mi"] = q["lts4_m"] / MI
    ut = both_ut(q); rows = []
    al = est_alpha(q)
    for level in ("M2", "M3"):
        for sam, m in (("all pairs", np.ones(len(q), bool)), ("drop UT-internal", ~ut)):
            for w, alpha in (("trip-weighted", 0.0), ("equal-weight", al)):
                for x in (["worst", "mild"], ["lts4_mi", "lts3_mi"]):
                    f = pfit(q, level, x, drop=~m, alpha=alpha); jk = pjack(q, level, x, base=f, mask=m, alpha=alpha)
                    for r in _row(f, x, "split", level, q, jk):
                        r.update(pairs=sam, weighting=w, n_pairs=int(q[r["term"]][m].gt(0).sum())); rows.append(r)
    d = pd.DataFrame(rows); d.to_csv(OUT / "stress4_split.csv", index=False)
    print(d[["model", "pairs", "weighting", "term", "beta", "se_jack", "pct", "pct_lo", "pct_hi", "n_pairs"]].round(3).to_string(), flush=True)
    # separate weights for LTS 3 and LTS 4 miles
    every = np.ones(len(lts), bool); rows = []
    for k3 in (0.0, 0.25, 0.5, 1.0, 2.0):
        for k4 in (0.0, 0.25, 0.5, 1.0, 2.0, 4.0):
            _, G, *_ = net.routes(every, cost=net.length * (1 + k3 * (lts == 3) + k4 * (lts == 4)))
            q["gc_99"] = G[q["o"], q["d"]]
            for sam, m in (("all pairs", None), ("drop UT-internal", ut)):
                for w, alpha in (("trip-weighted", 0.0), ("equal-weight", al)):
                    rows.append({"k3": k3, "k4": k4, "pairs": sam, "weighting": w, "dev": gc_fit(q, 99, drop=m, alpha=alpha).dev})
    d = pd.DataFrame(rows); d.to_csv(OUT / "blend_two_weights.csv", index=False)
    for (s, w), g in d.groupby(["pairs", "weighting"]):
        t = g.pivot(index="k3", columns="k4", values="dev"); base = t.loc[0.0, 0.0]
        print(s, w); print((100 * (1 - t / base)).round(2).to_string(), flush=True)


def step_placebo4(draws: int = 200) -> None:
    """Same shuffled-network placebo, with LTS 4 as the only stressful class."""
    net = Net()
    lts = net.e["lts_built_today"].to_numpy()
    net.calm = lts <= 3
    piece, P = shuffle_groups(net)
    q = pd.read_parquet(OUT / "pair_totals.parquet")
    o, d = q["o"].to_numpy(), q["d"].to_numpy(); S = len(net.st)
    D = np.full((S, S), np.nan); pr = pd.read_parquet(OUT / "pairs.parquet"); D[pr["o"], pr["d"]] = pr["direct_m"]
    al, eta = est_alpha(q), _eta(q); rows = []
    for r in range(draws + 1):
        calm = net.calm if r == 0 else shuffled_calm(net, piece, P, np.random.default_rng(SEED + 90000 + r))
        C, *_ = net.routes(calm)
        q["ratio"] = (C / D)[o, d]
        q = add_calm(q)
        rows.append({"draw": r, "share_P1": q["P1"].mean(), **_placebo_fit(q, ["P1", "P2"], al, eta)})
        if r % 20 == 0:
            pd.DataFrame(rows).to_csv(OUT / "placebo_lts4.csv", index=False); print(r, flush=True)
    pd.DataFrame(rows).to_csv(OUT / "placebo_lts4.csv", index=False)



def step_stress4check() -> None:
    """Does the LTS 4 result hang on South Congress?"""
    net = Net()
    C3, *_ = net.routes(net.e["lts_built_today"].to_numpy() <= 3)
    st = net.st["station"].to_numpy()
    q = pd.read_parquet(OUT / "pair_totals.parquet")
    q["ratio3"] = C3[q["o"], q["d"]] / q["direct_m"]
    q["worst"] = (q["ratio3"] >= 1.30).astype(float)
    q["mild"] = ((q["ratio"] >= 1.30) & (q["ratio3"] < 1.30)).astype(float)
    sc = np.isin(st, ["S Congress/James", "S Congress/Elizabeth", "S Congress/Academy", "S Congress/Mary"])
    k, al, rows = ~(sc[q["o"]] | sc[q["d"]]), est_alpha(q), []
    for lab, m in (("no S Congress", k), ("no S Congress, no UT-internal", k & ~both_ut(q))):
        for w, alpha in (("trip-weighted", 0.0), ("equal-weight", al)):
            f = pfit(q, "M2", ["worst", "mild"], drop=~m, alpha=alpha)
            jk = pjack(q, "M2", ["worst", "mild"], base=f, mask=m, alpha=alpha)
            for r in _row(f, ["worst", "mild"], lab, "M2", q, jk):
                rows.append({**r, "weighting": w})
    pd.DataFrame(rows).to_csv(OUT / "stress4_no_south_congress.csv", index=False)


if __name__ == "__main__":
    for _s in sys.argv[1:]:
        globals()[f"step_{_s}"]()
