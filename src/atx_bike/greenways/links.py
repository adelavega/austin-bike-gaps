"""Short new links that would join Austin's quiet streets into long, direct routes.

Austin has few through streets that are calm to ride. This module looks for the short missing pieces: a path from a dead end
to the next street, a way through public land, a small creek bridge, a railway crossing. For each it traces the least-bad line,
says whose land it crosses, and gives a rough cost.

Steps (each saves its result, so a step can be rerun alone):

1. ``quiet``     which edges are calm to ride (``quiet_edges``), after closing gated and private residential streets
2. ``search``    grow outward from every quiet street over a 2.5 m land-cost grid until two streets meet; keep a meeting if the
                 quiet route between the two points is far longer today; keep the easiest few around each barrier
3. ``land``      overlay land use, right-of-way, City land, parks, schools, creeks, rail and buildings; class A-D or X; cost
4. ``slope``     fetch City 2021 contours near each link
5. ``finish``    apply slope and creek width, drop links that lead nowhere (``loose_paths``), count who gains, match City plans,
                 name the streets, write ``data/outputs/greenways/links.parquet``

Run: ``PYTHONPATH=src .venv/bin/python -m atx_bike.greenways.links [all|quiet|search|land|slope|finish]``

The City and OpenStreetMap layers it reads are in ``data/raw/greenways`` and ``data/raw/coa``; only the contours are fetched here.

Link ids last: ``keep_ids`` stores them by shape, so a rerun never renumbers a link.

What is measured: land polygons, creek and rail lines, building outlines, slopes, network distances. What is modeled: the line a
link takes, creek bridge lengths. What is a guess: most dollar figures, and whether an owner would agree.
"""

from __future__ import annotations

import heapq
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from numba import njit
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

from atx_bike.packages.baseline import underway_edges

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "data/raw/greenways"
COA = ROOT / "data/raw/coa"
OUT = ROOT / "data/outputs/greenways"
EDGES = ROOT / "data/outputs/prioritization/austin_master_edges_with_moped.parquet"
NODES = ROOT / "data/processed/austin_network_nodes.parquet"
CLOSED = OUT / "closed_streets.parquet"
CRS = "EPSG:32614"

PATHS = ["cycleway", "path", "footway", "pedestrian", "track", "bridleway"]
LOCAL = ["residential", "unclassified", "living_street"]
FREEWAY = ["motorway", "motorway_link", "trunk", "trunk_link"]
DIRT = ["dirt", "ground", "earth", "grass", "mud", "sand", "rock", "rocks", "woodchips", "mulch", "unpaved", "wood_chips", "gravel", "pebblestone"]
HOUSING = [100, 113, 150, 160, 210, 220, 230, 240, 740]

# --------------------------------------------------------------------------------------------------------------------------
# 1. The quiet network
# --------------------------------------------------------------------------------------------------------------------------


def quiet_edges(edges: pd.DataFrame, closed: pd.DataFrame | None = None) -> np.ndarray:
    """True for edges that are calm to ride and open to the public.

    * local streets (residential, unclassified, living street) and collectors (tertiary): 30 mph or less, 3 lanes or fewer.
      Traffic volume is not tested: about 20 km of local streets and 25 km of collectors that pass carry enough cars to need
      calming first (``lts_underway`` above 2)
    * any street with a protected bikeway finished or under construction (freeway mainlanes excepted)
    * paths, unless they are dirt, loose gravel or have no known surface; the City's existing urban trails always count
    * alleys; no other service road (driveways, parking lots, apartment drives)

    Closed: ``access`` private, no or customers; streets behind a gate; private residential streets (``closed_streets``).
    ``closed`` defaults to the saved table. Pass an empty frame to ignore it.
    """
    e = edges
    hw, spd, lanes = e["highway"], e["effective_speed_mph"], e["effective_lanes"]
    calm = e["lts_underway"] <= 2
    slow = (spd <= 30) & (lanes <= 3)
    street = hw.isin([*LOCAL, "tertiary", "tertiary_link"]) & slow
    protected = calm & (e["facility_underway"] == "separated") & ~hw.isin(["motorway", "motorway_link", "service", *PATHS])
    surface = e["surface"].fillna("")
    city_trail = e["trail_build_status"].eq("EXISTING")
    paved = ~surface.isin(DIRT) & ~(hw.isin(["path", "track", "bridleway"]) & surface.eq(""))
    path = hw.isin(PATHS) & (paved | city_trail)
    alley = hw.eq("service") & e["service"].eq("alley")
    ok = street | protected | path | alley
    ok &= ~e["access"].isin(["private", "no", "customers", "permit", "delivery", "emergency"]) | e["bicycle"].isin(["yes", "designated", "permissive"])
    if closed is None:
        closed = pd.read_parquet(CLOSED) if CLOSED.exists() else pd.DataFrame({"edge_id": []})
        if closed.empty:
            print("quiet_edges: no closed_streets table; run `python -m atx_bike.greenways.links quiet` first", file=sys.stderr)
    return (ok & ~e["edge_id"].isin(closed["edge_id"])).to_numpy()


def busy_edges(edges: pd.DataFrame, quiet: np.ndarray) -> np.ndarray:
    """Streets a link may not cross on the surface: every public street that is not quiet. Not driveways, not paths, not closed streets."""
    big = edges["highway"].isin(["primary", "primary_link", "secondary", "secondary_link", "tertiary", "tertiary_link", "unclassified", "residential", *FREEWAY])
    fast = (edges["effective_speed_mph"] > 30) | (edges["effective_lanes"] > 3) | edges["highway"].isin(["primary", "secondary", *FREEWAY])
    return (big & fast).to_numpy()


def _load_edges() -> gpd.GeoDataFrame:
    cols = ["edge_id", "osm_id", "u", "v", "highway", "name", "bicycle", "foot", "access", "service", "surface", "bridge", "tunnel",
            "geometry", "length_m", "ctn_maintenance_agency", "ctn_slope", "trail_build_status", "effective_speed_mph", "effective_lanes",
            "aadt", "is_corner_gap", "is_traversable_ideal", "in_austin_fp", "lts_built_today",
            "council_district", "asmp_street_level"]
    return gpd.read_parquet(EDGES, columns=cols).join(underway_edges()[["facility_underway", "lts_underway"]], on="edge_id")


def find_closed_streets(edges: gpd.GeoDataFrame) -> pd.DataFrame:
    """Streets the public cannot count on: a gate across them, everything behind a gate, and private residential streets.

    Gates come from OpenStreetMap barrier nodes with no sign that bikes or walkers may pass. The City's three "limited access"
    layers are not used: they list neighborhoods with one road in and out (a fire-evacuation list), not gated ones.
    """
    n = gpd.read_parquet(RAW / "osm_barrier_nodes.parquet")
    gate = n[n["barrier"].isin(["gate", "lift_gate", "swing_gate", "sliding_gate", "chain"])]
    may = gate[["access", "bicycle", "foot"]].isin(["yes", "permissive", "designated", "public"]).any(axis=1)
    gate = gate[~may]
    street = edges[edges["highway"].isin([*LOCAL, "tertiary", "tertiary_link"])]
    ei, gi = shapely.STRtree(gate.geometry.to_numpy()).query(street.geometry.to_numpy(), predicate="dwithin", distance=0.3)
    pt = gate.geometry.to_numpy()[gi]
    line = street.geometry.to_numpy()[ei]
    at = shapely.line_locate_point(line, pt)
    # A gate at the very end of a street stands where a private drive (not in the network) begins. The street itself is open.
    inside = (at > 0.5) & (at < shapely.length(line) - 0.5)
    gated = set(street["edge_id"].to_numpy()[ei[inside]])

    ids, code = np.unique(edges[["u", "v"]].to_numpy(), return_inverse=True)
    code = code.reshape(-1, 2)
    use = (edges["is_traversable_ideal"] & ~edges["edge_id"].isin(gated)).to_numpy()
    comp = connected_components(csr_matrix((np.ones(use.sum()), (code[use, 0], code[use, 1])), shape=(len(ids),) * 2), directed=False)[1]
    main = np.bincount(comp).argmax()
    g = edges["edge_id"].isin(gated).to_numpy()
    behind = np.setdiff1d(np.unique(comp[code[g]]), [main])
    is_behind = np.isin(comp[code[:, 0]], behind) & use

    # Private residential streets: no public right-of-way under them, inside a housing parcel
    s = edges[edges["highway"].isin([*LOCAL, "tertiary"])]
    row = gpd.read_parquet(RAW / "right_of_way.parquet")
    st, ow = row["RIGHT_OF_WAY_STATUS"].fillna("").str.strip().str.upper(), row["RIGHT_OF_WAY_OWNER"].fillna("").str.strip().str.upper()
    private_row = ow.eq("PRIVATE")
    public = row[~private_row & ~st.isin(["VACATED", "PROPOSED"])]
    lu = gpd.read_parquet(RAW / "land_use.parquet")
    lu = lu[lu["LAND_USE"].isin(HOUSING)]
    f = np.array([0.1, 0.3, 0.5, 0.7, 0.9])
    pts = shapely.line_interpolate_point(s.geometry.to_numpy()[:, None], f[None, :], normalized=True).ravel()
    def hit(polys):
        out = np.zeros(len(pts), bool)
        out[shapely.STRtree(polys).query(pts, predicate="intersects")[0]] = True
        return out.reshape(-1, len(f)).mean(axis=1)
    in_public, in_private_row, in_lot = hit(public.geometry.to_numpy()), hit(row[private_row].geometry.to_numpy()), hit(lu.geometry.to_numpy())
    # The City's own centerlines say which roads are private. Where they are silent, go by the land.
    cl = gpd.read_parquet(RAW / "street_centerlines.parquet")
    pi, d = shapely.STRtree(cl.geometry.to_numpy()).query_nearest(pts, max_distance=12.0, all_matches=False, return_distance=True)
    klass = np.full(len(pts), -1)
    klass[pi[0]] = cl["ROAD_CLASS"].fillna(0).to_numpy(int)[pi[1]]
    klass = klass.reshape(-1, len(f))
    says_private, says_public = (klass == 15).mean(axis=1) >= 0.6, np.isin(klass, [1, 2, 4, 5, 6, 8, 9, 10, 11, 14]).mean(axis=1) >= 0.6
    by_land = ((in_public <= 0.2) & (in_lot >= 0.6)) | ((in_private_row >= 0.6) & (in_public <= 0.2))
    near_homes = (in_lot >= 0.4) | (in_private_row >= 0.6)
    collector = (s["asmp_street_level"].fillna(0) >= 2).to_numpy()  # the City's own mobility plan counts it as a through street
    private = ((says_private & near_homes & (in_public <= 0.4)) | (by_land & ~says_public)) & ~collector

    why = pd.Series("", index=edges["edge_id"])
    why.loc[s["edge_id"][private]] = "private residential street"
    why.loc[edges["edge_id"][is_behind]] = "behind a gate"
    why.loc[list(gated)] = "gate across it"
    out = why[why != ""].rename("reason").reset_index()
    return out


# --------------------------------------------------------------------------------------------------------------------------
# 2. Search: grow outward from every quiet street over a land-cost grid
# --------------------------------------------------------------------------------------------------------------------------

CELL = 2.5  # metres
TILE, MARGIN = 3000.0, 420.0
MAX_STRAIGHT, MAX_HALF, MAX_LINK = 300.0, 260.0, 450.0  # metres: straight line, each side's reach, whole link
MIN_EXTRA, MIN_RATIO = 600.0, 3.0  # the quiet route today must be this much longer than the link, and this many times the straight line
FAR = 10_000.0  # search limit for the quiet route today

# Land codes, in burn order (a later one overwrites an earlier one)
LAND = {0: "unparceled", 1: "house lot", 2: "large private tract", 3: "empty private lot", 4: "business", 5: "apartments", 6: "church",
        7: "other institution", 8: "common area or private park", 9: "golf", 10: "utility", 11: "rail land", 12: "airport", 13: "right-of-way",
        14: "city land", 15: "park", 16: "school", 17: "preserve", 18: "private street"}
PUBLIC = {0, 13, 14, 15}
LU_TO_LAND = {100: 1, 113: 1, 150: 1, 210: 1, 160: 1, 910: 2, 900: 3, 999: 3, 560: 3, 940: 3, 300: 4, 330: 4, 400: 4, 510: 4, 520: 4, 530: 4, 570: 4,
              840: 4, 850: 4, 820: 4, 220: 5, 230: 5, 240: 5, 610: 5, 650: 6, 620: 7, 630: 7, 670: 7, 680: 7, 640: 16, 740: 8, 720: 9, 870: 10,
              810: 11, 830: 12, 710: 8, 730: 8, 750: 17, 860: 13}  # open space counts as public only where a City or parks layer says so
# How hard a metre of each kind of land is, next to a metre of open public land. A guess, used only to choose where the line runs.
HARD = {0: 1.0, 1: 14.0, 2: 4.0, 3: 3.0, 4: 3.5, 5: 3.0, 6: 2.5, 7: 3.0, 8: 1.8, 9: 5.0, 10: 3.5, 11: 6.0, 12: 12.0, 13: 1.0, 14: 1.1, 15: 1.0,
        16: 2.0, 17: 5.0, 18: 1.6}
BUILDING = 60.0
# Land that follows a line: (layer, metres each side, land codes it replaces, new code)
STRIPS = [("rail", 20.0, [0], 11), ("private_street", 5.0, [1, 2, 5, 8], 18)]  # a railway's own strip has no parcel record
WALL = 255.0  # cannot pass: freeway, river, a busy street's roadway


@njit(cache=True)
def _fill_polygons(grid, x0, y0, cell, xy, ring_ptr, poly_ptr, val):
    """Scanline fill at cell centres. ``poly_ptr`` groups rings into polygons (holes by even-odd)."""
    ny, nx = grid.shape
    cap = 4096
    xs = np.empty(cap)
    for p in range(len(poly_ptr) - 1):
        r0, r1 = poly_ptr[p], poly_ptr[p + 1]
        lo, hi = np.inf, -np.inf
        for k in range(ring_ptr[r0], ring_ptr[r1]):
            y = xy[k, 1]
            lo, hi = min(lo, y), max(hi, y)
        a, b = max(0, int(np.ceil((lo - y0) / cell - 0.5))), min(ny - 1, int(np.floor((hi - y0) / cell - 0.5)))
        for i in range(a, b + 1):
            yc = y0 + (i + 0.5) * cell
            n = 0
            for r in range(r0, r1):
                for k in range(ring_ptr[r], ring_ptr[r + 1] - 1):
                    y1, y2 = xy[k, 1], xy[k + 1, 1]
                    if (y1 <= yc) != (y2 <= yc) and n < cap:
                        xs[n] = xy[k, 0] + (yc - y1) / (y2 - y1) * (xy[k + 1, 0] - xy[k, 0])
                        n += 1
            xs[:n].sort()
            for m in range(0, n - 1, 2):
                c0, c1 = max(0, int(np.ceil((xs[m] - x0) / cell - 0.5))), min(nx - 1, int(np.floor((xs[m + 1] - x0) / cell - 0.5)))
                for j in range(c0, c1 + 1):
                    grid[i, j] = val[p]


@njit(cache=True)
def _burn_lines(grid, x0, y0, cell, xy, ptr, radius, val, mode):
    """Set (mode 0), take the larger (1), or take the smaller (2) of every cell whose centre lies within ``radius`` of a line."""
    ny, nx = grid.shape
    for p in range(len(ptr) - 1):
        r = radius[p]
        for k in range(ptr[p], ptr[p + 1] - 1):
            ax, ay, bx, by = xy[k, 0], xy[k, 1], xy[k + 1, 0], xy[k + 1, 1]
            i0, i1 = max(0, int((min(ay, by) - r - y0) / cell)), min(ny - 1, int((max(ay, by) + r - y0) / cell))
            j0, j1 = max(0, int((min(ax, bx) - r - x0) / cell)), min(nx - 1, int((max(ax, bx) + r - x0) / cell))
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            for i in range(i0, i1 + 1):
                py = y0 + (i + 0.5) * cell
                for j in range(j0, j1 + 1):
                    px = x0 + (j + 0.5) * cell
                    t = 0.0 if l2 == 0 else min(1.0, max(0.0, ((px - ax) * dx + (py - ay) * dy) / l2))
                    if (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2 <= r * r:
                        if mode == 0 or (mode == 1 and val[p] > grid[i, j]) or (mode == 2 and val[p] < grid[i, j]):
                            grid[i, j] = val[p]


@njit(cache=True)
def _burn_labels(lab, x0, y0, cell, xy, ptr, first, step):
    """Write the anchor number on every cell a quiet street passes. Anchors sit every ``step`` metres along each edge."""
    ny, nx = lab.shape
    for p in range(len(ptr) - 1):
        run = 0.0
        for k in range(ptr[p], ptr[p + 1] - 1):
            ax, ay, bx, by = xy[k, 0], xy[k, 1], xy[k + 1, 0], xy[k + 1, 1]
            seg = np.hypot(bx - ax, by - ay)
            n = max(1, int(np.ceil(seg / (0.4 * cell))))
            for m in range(n + 1):
                t = m / n
                i, j = int(np.floor((ay + t * (by - ay) - y0) / cell)), int(np.floor((ax + t * (bx - ax) - x0) / cell))
                if 0 <= i < ny and 0 <= j < nx:
                    lab[i, j] = first[p] + int((run + t * seg) / step)
            run += seg


@njit(cache=True)
def _grow(cost, lab, max_len, cell):
    """Cheapest-way growth from all labelled cells at once. Returns difficulty, length and parent cell for every cell reached."""
    ny, nx = cost.shape
    N = ny * nx
    dist = np.full(N, np.inf, np.float32)
    length = np.zeros(N, np.float32)
    parent = np.full(N, -1, np.int32)
    cap = N * 2
    hd = np.empty(cap, np.float32)
    hn = np.empty(cap, np.int32)
    size = 0
    f = cost.ravel()
    L = lab.ravel()

    def push(hd, hn, size, d, n):
        i = size
        while i > 0:
            q = (i - 1) >> 1
            if hd[q] <= d:
                break
            hd[i] = hd[q]
            hn[i] = hn[q]
            i = q
        hd[i] = d
        hn[i] = n
        return size + 1

    for c in range(N):
        if L[c] >= 0 and f[c] < 255:
            dist[c] = 0
            i, j = c // nx, c % nx
            edge = False
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    a, b = i + di, j + dj
                    if 0 <= a < ny and 0 <= b < nx and L[a * nx + b] < 0:
                        edge = True
            if edge:
                size = push(hd, hn, size, np.float32(0), c)
    while size > 0:
        d, c = hd[0], hn[0]
        size -= 1
        dd, nn = hd[size], hn[size]
        i = 0
        while True:
            q = 2 * i + 1
            if q >= size:
                break
            if q + 1 < size and hd[q + 1] < hd[q]:
                q += 1
            if hd[q] >= dd:
                break
            hd[i] = hd[q]
            hn[i] = hn[q]
            i = q
        hd[i] = dd
        hn[i] = nn
        if d > dist[c]:
            continue
        i, j = c // nx, c % nx
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                a, b = i + di, j + dj
                if (di == 0 and dj == 0) or not (0 <= a < ny and 0 <= b < nx):
                    continue
                m = a * nx + b
                if f[m] >= 255 or (L[m] >= 0 and dist[m] == 0):
                    continue
                if di != 0 and dj != 0:  # no slipping diagonally through a street or a wall
                    p, r = i * nx + b, a * nx + j
                    if (f[p] >= 255 or (L[p] >= 0 and dist[p] == 0)) and (f[r] >= 255 or (L[r] >= 0 and dist[r] == 0)):
                        continue
                w = cell * (1.41421356 if di != 0 and dj != 0 else 1.0)
                nd = d + np.float32(w * 0.5 * (f[c] + f[m]))
                nl = length[c] + w
                if nd < dist[m] and nl <= max_len and size < cap:
                    dist[m] = nd
                    length[m] = nl
                    parent[m] = c
                    L[m] = L[c]
                    size = push(hd, hn, size, nd, m)
    return dist, length, parent


@njit(cache=True)
def _meetings(L, dist, length, nx, ny, core, max_link):
    """Neighbouring cells reached from different anchors, with the meeting cell inside the tile's core."""
    a_ = []
    b_ = []
    ca = []
    cb = []
    d_ = []
    i0, i1, j0, j1 = core
    for i in range(i0, i1):
        for j in range(j0, j1):
            c = i * nx + j
            if L[c] < 0 or not np.isfinite(dist[c]):
                continue
            for di, dj in ((0, 1), (1, 0), (1, 1), (1, -1)):
                a, b = i + di, j + dj
                if not (0 <= a < ny and 0 <= b < nx):
                    continue
                m = a * nx + b
                if L[m] < 0 or L[m] == L[c] or not np.isfinite(dist[m]):
                    continue
                if dist[c] + dist[m] == 0 or length[c] + length[m] > max_link:
                    continue
                s = L[c] < L[m]
                a_.append(L[c] if s else L[m])
                b_.append(L[m] if s else L[c])
                ca.append(c if s else m)
                cb.append(m if s else c)
                d_.append(dist[c] + dist[m])
    return np.array(a_), np.array(b_), np.array(ca), np.array(cb), np.array(d_)


@njit(cache=True)
def _trip(indptr, nbr, wt, starts, sdist, ends, edist, limit, dist, touched, hd, hn):
    """Shortest distance from a point (given as start nodes with head starts) to another point, or inf past ``limit``."""
    size, nt = 0, 0
    best = np.inf

    def push(size, d, n):
        i = size
        while i > 0:
            q = (i - 1) >> 1
            if hd[q] <= d:
                break
            hd[i] = hd[q]
            hn[i] = hn[q]
            i = q
        hd[i] = d
        hn[i] = n
        return size + 1

    for k in range(len(starts)):
        if sdist[k] < dist[starts[k]]:
            if dist[starts[k]] == np.inf:
                touched[nt] = starts[k]
                nt += 1
            dist[starts[k]] = sdist[k]
            size = push(size, sdist[k], starts[k])
    while size > 0:
        d, u = hd[0], hn[0]
        size -= 1
        dd, nn = hd[size], hn[size]
        i = 0
        while True:
            q = 2 * i + 1
            if q >= size:
                break
            if q + 1 < size and hd[q + 1] < hd[q]:
                q += 1
            if hd[q] >= dd:
                break
            hd[i] = hd[q]
            hn[i] = hn[q]
            i = q
        hd[i] = dd
        hn[i] = nn
        if d > dist[u]:
            continue
        if d >= best or d > limit:
            break
        for k in range(len(ends)):
            if ends[k] == u and d + edist[k] < best:
                best = d + edist[k]
        for q in range(indptr[u], indptr[u + 1]):
            v, nd = nbr[q], d + wt[q]
            if nbr[q] >= 0 and nd < dist[v] and nd <= limit:
                if dist[v] == np.inf:
                    touched[nt] = v
                    nt += 1
                dist[v] = nd
                size = push(size, nd, v)
    for k in range(nt):
        dist[touched[k]] = np.inf
    return best if best <= limit else np.inf


@njit(cache=True)
def _pair_distances(indptr, nbr, wt, eu, ev, elen, ea, sa, eb, sb, limit):
    """Distance along the network between points given as (edge, metres from its start). ``limit`` is per pair."""
    n = len(indptr) - 1
    dist = np.full(n, np.inf)
    touched, hd, hn = np.empty(n, np.int64), np.empty(4 * n), np.empty(4 * n, np.int64)
    out = np.full(len(ea), np.inf)
    s, sd, t, td = np.empty(2, np.int64), np.empty(2), np.empty(2, np.int64), np.empty(2)
    for k in range(len(ea)):
        a, b = ea[k], eb[k]
        s[0], s[1], sd[0], sd[1] = eu[a], ev[a], sa[k], max(0.0, elen[a] - sa[k])
        t[0], t[1], td[0], td[1] = eu[b], ev[b], sb[k], max(0.0, elen[b] - sb[k])
        d = _trip(indptr, nbr, wt, s, sd, t, td, limit[k], dist, touched, hd, hn)
        if a == b:
            d = min(d, abs(sa[k] - sb[k]))
        out[k] = d
    return out


def _csr(n, u, v, w):
    """Undirected graph as arrays: row starts, neighbours, lengths."""
    a, b, c = np.concatenate([u, v]), np.concatenate([v, u]), np.concatenate([w, w])
    o = np.argsort(a, kind="stable")
    return np.concatenate([[0], np.cumsum(np.bincount(a, minlength=n))]), b[o].astype(np.int64), c[o].astype(float)


def _lines(geoms):
    """Ragged arrays (xy, ptr, part owner) of all line parts."""
    parts, owner = shapely.get_parts(np.asarray(geoms, object), return_index=True)
    xy, i = shapely.get_coordinates(parts, return_index=True)
    return xy, np.concatenate([[0], np.cumsum(np.bincount(i, minlength=len(parts)))]), owner


def _polys(geoms):
    parts, owner = shapely.get_parts(np.asarray(geoms, object), return_index=True)
    rings, ri = shapely.get_rings(parts, return_index=True)
    xy, i = shapely.get_coordinates(rings, return_index=True)
    return xy, np.concatenate([[0], np.cumsum(np.bincount(i, minlength=len(rings)))]), np.concatenate([[0], np.cumsum(np.bincount(ri, minlength=len(parts)))]), owner


class Layers:
    """Everything the grid is built from, each with a spatial index."""

    def __init__(self, edges: gpd.GeoDataFrame, quiet: np.ndarray, busy: np.ndarray):
        def g(p, **k):
            return gpd.read_parquet(p, **k).to_crs(CRS)
        self.t: dict[str, tuple[shapely.STRtree, np.ndarray, np.ndarray]] = {}

        lu = g(RAW / "land_use.parquet")
        kind = lu["LAND_USE"].map(LU_TO_LAND).fillna(3).to_numpy(np.uint8)
        # A "house" parcel over a hectare is a condo community, mobile home park or estate: a strip can cross it without taking a home
        kind[(kind == 1) & (lu.area.to_numpy() > 10_000)] = 2
        # A "house" parcel with no house on it, among houses, is a leftover strip or an empty lot
        bl = g(RAW / "osm_buildings.parquet")
        homes = bl.geometry[bl.area > 40].representative_point().to_numpy()
        lot = np.flatnonzero(kind == 1)
        built = np.zeros(len(lot), bool)
        built[np.unique(shapely.STRtree(lu.geometry.to_numpy()[lot]).query(homes, predicate="intersects")[1])] = True
        from scipy.spatial import cKDTree
        c = lu.geometry.iloc[lot].representative_point()
        near = cKDTree(shapely.get_coordinates(homes)).query_ball_point(np.column_stack([c.x, c.y]), 80.0, return_length=True)
        kind[lot[~built & (near >= 5)]] = 3
        self.add("land_use", lu.geometry, kind)
        # Tax parcels the land use map leaves out (other cities, outside the City's reach): use unknown, so go by size
        op = g(RAW / "other_parcels.parquet")
        self.add("other_parcel", op.geometry, np.where(op.area > 10_000, 2, 1).astype(np.uint8))
        self.parcels = pd.concat([lu[["PROPERTY_ID", "geometry"]].rename(columns={"PROPERTY_ID": "PARCEL_ID"}), op[["PARCEL_ID", "geometry"]]], ignore_index=True)
        row = g(RAW / "right_of_way.parquet")
        st, ow = row["RIGHT_OF_WAY_STATUS"].fillna("").str.strip().str.upper(), row["RIGHT_OF_WAY_OWNER"].fillna("").str.strip().str.upper()
        self.add("row", row.geometry, np.where(ow.eq("PRIVATE"), 18, 13).astype(np.uint8), (~st.isin(["VACATED", "PROPOSED"])).to_numpy())
        cp = g(RAW / "city_parcels.parquet")
        self.add("city", cp.geometry, np.full(len(cp), 14, np.uint8))
        pk = pd.concat([g(COA / "parks.parquet")[["LOCATION_NAME", "PARK_TYPE", "geometry"]], g(RAW / "other_parkland.parquet")[["LOCATION_NAME", "PARK_TYPE", "OWNER_TYPE", "geometry"]],
                        g(RAW / "county_parks.parquet").rename(columns={"NAME": "LOCATION_NAME"})[["LOCATION_NAME", "geometry"]]], ignore_index=True)
        pk = pk[~pk["OWNER_TYPE"].fillna("").str.contains("Private|Unknown")]
        self.parks = gpd.GeoDataFrame(pk, geometry="geometry", crs=CRS)
        # Bikes are generally barred from the City's nature preserves
        wild = pk["PARK_TYPE"].eq("Nature Preserve") | pk["LOCATION_NAME"].fillna("").str.contains("Preserve|Sanctuary|Mayfield", case=False)
        kind = np.where(wild, 17, 15).astype(np.uint8)
        n_pard = len(gpd.read_parquet(COA / "parks.parquet", columns=["geometry"]))
        self.add("other_park", pk.geometry[n_pard:], kind[n_pard:])
        self.add("park", pk.geometry[:n_pard], kind[:n_pard])
        sc = g(RAW / "aisd_parcels.parquet")
        self.add("school", sc.geometry, np.full(len(sc), 16, np.uint8))
        self.add("building", bl.geometry, np.full(len(bl), 1, np.uint8), (~bl["building"].isin(["roof", "carport"])).to_numpy())

        lanes = edges["effective_lanes"].clip(1, 8).to_numpy()
        half = np.maximum(5.0, lanes * 3.5 / 2 + 1.5)
        up = edges["bridge"].notna().to_numpy() & ~edges["bridge"].eq("low_water_crossing").to_numpy()
        fw = edges["highway"].isin(FREEWAY).to_numpy()
        self.add("busy", edges.geometry, np.where(fw, np.maximum(half, 9.0), half), busy & ~up & ~quiet)
        self.add("busy_line", edges.geometry, np.ones(len(edges)), busy & ~quiet)
        self.add("quiet", edges.geometry, np.arange(len(edges)), quiet)
        shut = pd.read_parquet(CLOSED)
        shut = edges["edge_id"].isin(shut.loc[shut["reason"].eq("private residential street"), "edge_id"]).to_numpy()
        self.add("private_street", edges.geometry, np.full(len(edges), 18, np.uint8), shut)
        self.add("under", edges.geometry, np.ones(len(edges)), busy & up & ~fw & ~quiet)
        ow_ = g(RAW / "osm_all_ways.parquet", columns=["osm_id", "highway", "surface", "access", "foot", "bicycle", "footway", "service", "name", "geometry"])
        paved = ow_["highway"].isin(["service", "residential", "unclassified", "living_street"])
        self.add("pavement", ow_.geometry, np.full(len(ow_), 0.75), (paved & ~ow_["access"].eq("no")).to_numpy())
        foot = ow_["highway"].isin(["footway", "path", "cycleway", "pedestrian", "steps", "track", "bridleway"]) & ~ow_["footway"].isin(["crossing"])
        self.add("footpath", ow_.geometry, np.full(len(ow_), 0.5), (foot & ~ow_["access"].isin(["private", "no"])).to_numpy())
        self.osm = ow_
        pt = g(RAW / "pard_trails.parquet")
        self.add("pard_trail", pt.geometry, np.full(len(pt), 0.5), pt["ASSET_STATUS"].fillna("Open").str.contains("Open", case=False).to_numpy())
        self.pard = pt

        cr = g(COA / "creeks.parquet")
        wet = ~cr["CREEK_TYPE"].fillna("").str.contains("UNDERGROUND|ARTIFICIAL|CONCENTRATED|ROADSIDE")
        area = cr["DRAINAGE_AREA_THRESHOLD"].fillna(0)
        self.creeks = cr.assign(acres=area)[wet]
        self.add("creek", cr.geometry, area.map({0: 10.0, 64: 60.0, 320: 110.0, 640: 180.0}).fillna(10).to_numpy(), wet.to_numpy())
        rl = g(RAW / "osm_rail.parquet")
        live = rl["railway"].isin(["rail", "light_rail"]) & rl["bridge"].isna() & rl["tunnel"].isna()
        self.rail = rl[live]
        self.add("rail", rl.geometry, np.full(len(rl), 350.0), live.to_numpy())
        lk = g(COA / "lakes.parquet")
        self.add("lake", lk.geometry, np.ones(len(lk)))
        fn = g(RAW / "osm_barrier_lines.parquet")
        self.fence = fn[fn["barrier"].isin(["fence", "wall", "retaining_wall", "city_wall", "guard_rail"])]

    def add(self, name, geom, val, keep=None):
        geom, val = np.asarray(geom), np.asarray(val)
        ok = ~shapely.is_missing(geom) & ~shapely.is_empty(geom)
        ok = ok if keep is None else ok & np.asarray(keep)
        self.t[name] = (shapely.STRtree(geom[ok]), geom[ok], val[ok])

    def near(self, name, box):
        tree, geom, val = self.t[name]
        i = np.sort(tree.query(box))
        return geom[i], val[i]

    def grids(self, box):
        """Land code, building flag and difficulty grids over a box."""
        x0, y0, x1, y1 = box.bounds
        ny, nx = int(round((y1 - y0) / CELL)), int(round((x1 - x0) / CELL))
        land = np.zeros((ny, nx), np.uint8)
        for name in ("other_parcel", "land_use", "row", "city", "other_park", "park", "school"):
            g, v = self.near(name, box)
            if len(g) == 0:
                continue
            xy, rp, pp, own = _polys(g)
            if name in ("city", "other_park"):
                before = land.copy()
            _fill_polygons(land, x0, y0, CELL, xy, rp, pp, v[own])
            if name in ("city", "other_park"):
                # a preserve, golf course, airport or school stays what it is, whoever owns it
                keep = np.isin(before, [9, 12, 16, 17]) & (land != before)
                land[keep] = before[keep]
        for name, r, over, to in STRIPS:
            g, v = self.near(name, box)
            if len(g):
                strip = np.zeros((ny, nx), np.uint8)
                xy, p, own = _lines(g)
                _burn_lines(strip, x0, y0, CELL, xy, p, np.full(len(p) - 1, r), np.ones(len(p) - 1, np.uint8), 0)
                land[(strip > 0) & np.isin(land, over)] = to
        cost = np.array([HARD[k] for k in range(len(LAND))], np.float32)[land]
        bld = np.zeros((ny, nx), np.uint8)
        g, v = self.near("building", box)
        if len(g):
            xy, rp, pp, own = _polys(g)
            _fill_polygons(bld, x0, y0, CELL, xy, rp, pp, v[own])
        add = np.zeros((ny, nx), np.float32)
        ease = np.ones((ny, nx), np.float32)
        for name, r in (("pavement", 3.0), ("footpath", 2.5), ("pard_trail", 3.0)):
            g, v = self.near(name, box)
            if len(g):
                xy, p, own = _lines(g)
                _burn_lines(ease, x0, y0, CELL, xy, p, np.full(len(p) - 1, r), v[own].astype(np.float32), 2)
        cost *= ease
        cost[(bld > 0) & (ease == 1)] = BUILDING
        for name, r in (("creek", 3.0), ("rail", 3.0)):
            g, v = self.near(name, box)
            if len(g):
                xy, p, own = _lines(g)
                _burn_lines(add, x0, y0, CELL, xy, p, np.full(len(p) - 1, r), (v[own] / (2 * r)).astype(np.float32), 1)
        # an existing path or road already has its culvert or bridge
        cost += np.where(ease < 1, add * 0.1, add)
        # beside a busy street
        side = np.zeros((ny, nx), np.uint8)
        g, v = self.near("busy_line", box)
        if len(g):
            xy, p, own = _lines(g)
            _burn_lines(side, x0, y0, CELL, xy, p, np.full(len(p) - 1, 22.0), np.ones(len(p) - 1, np.uint8), 0)
            cost[side > 0] = np.maximum(cost[side > 0], 3.0)
        cost = np.minimum(cost, 250.0)
        g, v = self.near("busy", box)
        if len(g):
            xy, p, own = _lines(g)
            _burn_lines(cost, x0, y0, CELL, xy, p, v[own].astype(float), np.full(len(p) - 1, WALL, np.float32), 0)
        g, v = self.near("lake", box)
        if len(g):
            xy, rp, pp, own = _polys(g)
            _fill_polygons(cost, x0, y0, CELL, xy, rp, pp, np.full(len(own), WALL, np.float32))
        return land, bld, side, cost


def map_joins(edges: gpd.GeoDataFrame, quiet: np.ndarray) -> pd.DataFrame:
    """Places where a quiet path and a quiet street touch on the ground but not on the map.

    The map often draws a path a few metres from a street without joining them. A rider simply rolls across. The same happens
    when a street counts as calm because of a protected path beside it, and that path is also drawn on its own. Without these
    joins the search reports hundreds of false gaps. A join needs the two within 12 m (30 m for a street and its own protected
    path), both at ground level. One row per spot, every 40 m at most:
    path_edge, path_at, street_edge, street_at (row numbers in ``edges`` and metres from the edge's start), gap_m, x, y.
    """
    level = (edges["bridge"].isna() & edges["tunnel"].isna()).to_numpy()
    is_path = edges["highway"].isin(PATHS).to_numpy()
    prot = (edges["facility_underway"] == "separated").to_numpy()
    geom, L = edges.geometry.to_numpy(), edges["length_m"].to_numpy(float)
    p = np.flatnonzero(quiet & is_path & level)
    k = np.maximum(np.ceil(L[p] / 40).astype(int), 1) + 1
    e = np.repeat(p, k)
    at = (np.arange(len(e)) - np.repeat(np.cumsum(k) - k, k)) / np.repeat(k - 1, k) * L[e]
    pt = shapely.line_interpolate_point(geom[e], at)
    out = []
    for reach, st in ((12.0, quiet & ~is_path & level), (30.0, quiet & ~is_path & level & prot)):
        s = np.flatnonzero(st)
        (i, j), gap = shapely.STRtree(geom[s]).query_nearest(pt, max_distance=reach, all_matches=False, return_distance=True)
        o = s[j]
        out.append(pd.DataFrame({"path_edge": e[i], "path_at": at[i], "street_edge": o, "street_at": shapely.line_locate_point(geom[o], pt[i]), "gap_m": gap,
                                 "x": shapely.get_x(pt[i]), "y": shapely.get_y(pt[i])}))
    return pd.concat(out, ignore_index=True).drop_duplicates(["path_edge", "path_at", "street_edge"]).reset_index(drop=True)


def quiet_graph(edges: gpd.GeoDataFrame, quiet: np.ndarray):
    """The calm network as (node ids, edge ends, graph arrays, size of each edge's connected piece in metres).

    Every at-grade crossing of a busy street is allowed: crossings are priced elsewhere, so a gap that a safe crossing alone
    would close must not show up here as a missing link. Two side streets that meet a busy street up to 40 m apart count as
    one crossing. Paths and streets that touch on the ground are joined (``map_joins``).
    """
    ids, code = np.unique(edges[["u", "v"]].to_numpy(), return_inverse=True)
    code = code.reshape(-1, 2)
    touch = np.zeros(len(ids), bool)
    touch[code[quiet].ravel()] = True
    hop = (edges["length_m"] <= 40).to_numpy() & touch[code].all(axis=1) & ~edges["highway"].isin(["motorway", "motorway_link", "service"]).to_numpy()
    use = quiet | (hop & edges["is_traversable_ideal"].to_numpy()) | edges["is_corner_gap"].to_numpy()
    j = map_joins(edges, quiet)
    L = edges["length_m"].to_numpy(float)
    u, v, w = [code[use, 0]], [code[use, 1]], [L[use]]
    P, S, pa, sa, gap = (j[c].to_numpy() for c in ("path_edge", "street_edge", "path_at", "street_at", "gap_m"))
    for x, dx in ((0, pa), (1, np.maximum(L[P] - pa, 0))):
        for y, dy in ((0, sa), (1, np.maximum(L[S] - sa, 0))):
            u.append(code[P, x])
            v.append(code[S, y])
            w.append(dx + gap + dy)
    u, v, w = np.concatenate(u), np.concatenate(v), np.concatenate(w)
    comp = connected_components(csr_matrix((np.ones(len(u)), (u, v)), shape=(len(ids),) * 2), directed=False)[1]
    size = np.bincount(comp[code[quiet, 0]], weights=edges["length_m"].to_numpy()[quiet], minlength=comp.max() + 1)
    return ids, code, _csr(len(ids), u, v, w), size[comp[code[:, 0]]]


def search(edges: gpd.GeoDataFrame, quiet: np.ndarray, only: shapely.Geometry | None = None) -> gpd.GeoDataFrame:
    """Every place where two quiet streets nearly touch but the quiet way round is long. One row per pair of 25 m anchors."""
    busy = busy_edges(edges, quiet)
    ids, code, csr, island = quiet_graph(edges, quiet)
    elen = edges["length_m"].to_numpy(float)
    street = (edges["is_traversable_ideal"] & (~edges["highway"].eq("service") | edges["service"].eq("alley"))).to_numpy()
    if CLOSED.exists():
        street = street & ~edges["edge_id"].isin(pd.read_parquet(CLOSED)["edge_id"]).to_numpy()
    full = _csr(len(ids), *code[street].T, elen[street])
    src = quiet & (island >= 150)
    lay = Layers(edges, src, busy)
    step = 25.0
    first = np.concatenate([[0], np.cumsum((elen // step).astype(int) + 2)])
    owner = np.repeat(np.arange(len(edges)), np.diff(first))
    geom = edges.geometry.to_numpy()

    j = gpd.read_parquet(COA / "jurisdictions.parquet").to_crs(CRS)
    city = shapely.union_all(j[j["JURISDICTION_TYPE"].eq("FULL")].geometry.buffer(250).to_numpy())
    if only is not None:
        city = city.intersection(only)
    shapely.prepare(city)
    x0, y0, x1, y1 = city.bounds
    tiles = [(x, y) for x in np.arange(np.floor(x0 / TILE) * TILE, x1, TILE) for y in np.arange(np.floor(y0 / TILE) * TILE, y1, TILE)
             if city.intersects(shapely.box(x, y, x + TILE, y + TILE))]
    out, t0 = [], time.time()
    for n, (x, y) in enumerate(tiles):
        bx, by = x - MARGIN, y - MARGIN
        box = shapely.box(bx, by, x + TILE + MARGIN, y + TILE + MARGIN)
        land, bld, side, cost = lay.grids(box)
        ny, nx = cost.shape
        lab = np.full((ny, nx), -1, np.int64)
        g, v = lay.near("quiet", box)
        if len(g) == 0:
            continue
        xy, p, own = _lines(g)
        _burn_labels(lab, bx, by, CELL, xy, p, first[v[own]], step)
        dist, length, parent = _grow(cost, lab, MAX_HALF, CELL)
        m = int(MARGIN / CELL)
        L = lab.ravel()
        a, b, ca, cb, d = _meetings(L, dist, length, nx, ny, (m, ny - m, m, nx - m), MAX_LINK)
        if len(a) == 0:
            continue
        best = pd.DataFrame({"a": a, "b": b, "d": d}).groupby(["a", "b"])["d"].idxmin().to_numpy()
        a, b, ca, cb, d = a[best], b[best], ca[best], cb[best], d[best]
        def root(c):
            c = c.copy()
            while True:
                q = parent[c]
                go = q >= 0
                if not go.any():
                    return c
                c[go] = q[go]
        ra, rb = root(ca), root(cb)
        def xy_of(c):
            return np.column_stack([bx + (c % nx + 0.5) * CELL, by + (c // nx + 0.5) * CELL])
        pa, pb = xy_of(ra), xy_of(rb)
        ea, eb = owner[a], owner[b]
        sa, sb = shapely.line_locate_point(geom[ea], shapely.points(pa)), shapely.line_locate_point(geom[eb], shapely.points(pb))
        link = length[ca] + length[cb] + CELL
        gap = np.hypot(*(pa - pb).T)
        need = np.maximum(link + MIN_EXTRA, MIN_RATIO * gap)
        ok = (gap <= MAX_STRAIGHT) & ((island[ea] >= 400) | (island[eb] >= 400))
        dq = np.zeros(len(a))
        dq[ok] = _pair_distances(*csr, code[:, 0], code[:, 1], elen, ea[ok], sa[ok], eb[ok], sb[ok], need[ok])
        for k in np.flatnonzero(ok & ~np.isfinite(dq)):
            left, right = [ca[k]], [cb[k]]
            while parent[left[-1]] >= 0:
                left.append(parent[left[-1]])
            while parent[right[-1]] >= 0:
                right.append(parent[right[-1]])
            cells = np.array(left[::-1] + right)
            q = xy_of(cells)
            mid = shapely.Point(q[len(q) // 2])
            if not city.contains(mid):
                continue
            w = np.empty(len(q))
            seg = np.hypot(*np.diff(q, axis=0).T)
            w[1:-1] = (seg[1:] + seg[:-1]) / 2
            w[0], w[-1] = seg[0] / 2, seg[-1] / 2
            row = {"a": ea[k], "sa": sa[k], "b": eb[k], "sb": sb[k], "hard": float(d[k]), "length_m": float(link[k]), "straight_m": float(gap[k]),
                   "building_m": float(w[bld.ravel()[cells] > 0].sum()), "beside_m": float(w[side.ravel()[cells] > 0].sum()),
                   "a_island_m": island[ea[k]], "b_island_m": island[eb[k]], "geometry": shapely.LineString(q)}
            row["land"] = np.bincount(land.ravel()[cells], weights=w, minlength=len(LAND)).round(1)
            out.append(row)
        if n % 10 == 0:
            print(f"  tile {n + 1}/{len(tiles)}: {len(out):,} pairs so far, {time.time() - t0:.0f} s", flush=True)
    r = gpd.GeoDataFrame(out, crs=CRS)
    r["quiet_detour_m"] = _pair_distances(*csr, code[:, 0], code[:, 1], elen, *(r[c].to_numpy() for c in ("a", "sa", "b", "sb")), np.full(len(r), FAR))
    r["street_detour_m"] = _pair_distances(*full, code[:, 0], code[:, 1], elen, *(r[c].to_numpy() for c in ("a", "sa", "b", "sb")), np.full(len(r), FAR))
    return r


@njit(cache=True)
def _greedy(indptr, nbr, wt, eu, ev, elen, ea, sa, eb, sb, L, extra, ratio, gap):
    """Take links in the order given. Skip one if the links already taken leave less than ``extra`` to save."""
    n, m = len(indptr) - 1, len(ea)
    head, nxt, to, xw = np.full(n, -1), np.empty(8 * m, np.int64), np.empty(8 * m, np.int64), np.empty(8 * m)
    ehead, enxt, elink, eside = np.full(len(eu), -1), np.empty(2 * m, np.int64), np.empty(2 * m, np.int64), np.empty(2 * m, np.int64)
    na = ne = 0
    keep = np.zeros(m, np.bool_)
    dist = np.full(n, np.inf)
    touched = np.empty(n, np.int64)
    hd = [(0.0, eu[0])]
    hd.clear()
    for k in range(m):
        a, b = ea[k], eb[k]
        limit = max(L[k] + extra[k], ratio * gap[k])
        nt = 0
        best = np.inf
        if a == b:
            best = abs(sa[k] - sb[k])
        S = [(0.0, eu[0])]
        S.clear()
        T = [(0.0, eu[0])]
        T.clear()
        for e, s0, out in ((a, sa[k], S), (b, sb[k], T)):
            out.append((s0, eu[e]))
            out.append((max(0.0, elen[e] - s0), ev[e]))
            q = ehead[e]
            while q >= 0:  # links already attached to this same block
                j, side = elink[q], eside[q]
                o, os = (eb[j], sb[j]) if side == 0 else (ea[j], sa[j])
                here = sa[j] if side == 0 else sb[j]
                w = abs(here - s0) + L[j]
                out.append((w + os, eu[o]))
                out.append((w + max(0.0, elen[o] - os), ev[o]))
                other, sother = (b, sb[k]) if e == a else (a, sa[k])
                if o == other:
                    best = min(best, w + abs(os - sother))
                q = enxt[q]
        for d, u in S:
            if d < dist[u]:
                if dist[u] == np.inf:
                    touched[nt] = u
                    nt += 1
                dist[u] = d
                heapq.heappush(hd, (d, u))
        while len(hd) > 0:
            d, u = heapq.heappop(hd)
            if d > dist[u]:
                continue
            if d >= best or d > limit:
                break
            for w, t in T:
                if t == u and d + w < best:
                    best = d + w
            for q in range(indptr[u], indptr[u + 1]):
                v, nd = nbr[q], d + wt[q]
                if nd < dist[v] and nd <= limit:
                    if dist[v] == np.inf:
                        touched[nt] = v
                        nt += 1
                    dist[v] = nd
                    heapq.heappush(hd, (nd, v))
            q = head[u]
            while q >= 0:
                v, nd = to[q], d + xw[q]
                if nd < dist[v] and nd <= limit:
                    if dist[v] == np.inf:
                        touched[nt] = v
                        nt += 1
                    dist[v] = nd
                    heapq.heappush(hd, (nd, v))
                q = nxt[q]
        hd.clear()
        for q in range(nt):
            dist[touched[q]] = np.inf
        if best <= limit:
            continue
        keep[k] = True
        for x, dx in ((eu[a], sa[k]), (ev[a], max(0.0, elen[a] - sa[k]))):
            for y, dy in ((eu[b], sb[k]), (ev[b], max(0.0, elen[b] - sb[k]))):
                for f, g in ((x, y), (y, x)):
                    to[na], xw[na], nxt[na] = g, dx + L[k] + dy, head[f]
                    head[f] = na
                    na += 1
        for e, side in ((a, 0), (b, 1)):
            elink[ne], eside[ne], enxt[ne] = k, side, ehead[e]
            ehead[e] = ne
            ne += 1
    return keep


def along_street(r: pd.DataFrame) -> pd.Series:
    """A public street already joins the two ends almost as directly; it is just not calm. A street or crossing job, not a missing link."""
    return (r["beside_m"] > 0.5 * r["length_m"]) | (r["street_detour_m"] <= np.maximum(1.6 * r["length_m"], r["straight_m"] + 100))


def thin(r: gpd.GeoDataFrame, edges: gpd.GeoDataFrame, quiet: np.ndarray) -> gpd.GeoDataFrame:
    """Keep the easiest few links around each barrier.

    Links are taken from easiest to hardest. A link is skipped when those already taken leave it less than 300 m to save
    (600 m when it needs a house lot or runs through a building). Links along a busy street compete only with each other.
    """
    ids, code, csr, _ = quiet_graph(edges, quiet)
    elen = edges["length_m"].to_numpy(float)
    fw = edges[edges["highway"].isin(FREEWAY)].geometry.to_numpy()
    crosses = np.zeros(len(r), bool)
    crosses[shapely.STRtree(fw).query(r.geometry.to_numpy(), predicate="intersects")[0]] = True
    # The two sides of one divided street are a crossing, not a gap
    nm, hw = edges["name"].fillna("").to_numpy(), edges["highway"].isin(PATHS).to_numpy()
    a, b = r["a"].to_numpy(), r["b"].to_numpy()
    twin = (nm[a] == nm[b]) & (nm[a] != "") & ~hw[a] & ~hw[b] & (r["length_m"] < 45).to_numpy()
    r = r[~crosses & ~twin].reset_index(drop=True)
    land = np.stack(r["land"].to_numpy())
    bad = (land[:, 1] > 4) | (r["building_m"].to_numpy() > 3)
    end_a, end_b = (np.minimum(r[s], elen[r[e]] - r[s]) < 13 for e, s in (("a", "sa"), ("b", "sb")))
    order = r["hard"] + 12.0 * (~end_a).astype(float) + 12.0 * (~end_b).astype(float) + np.where(bad, 1000.0, 0.0)
    side = along_street(r)
    keep = []
    for group in (~side, side):
        g = r[group].assign(o=order[group]).sort_values("o")
        ok = _greedy(*csr, code[:, 0], code[:, 1], elen, *(g[c].to_numpy() for c in ("a", "sa", "b", "sb", "length_m")),
                     np.where(bad[g.index], 600.0, 300.0), 2.0, g["straight_m"].to_numpy())
        keep.append(g.index[ok])
    k = np.concatenate(keep)
    # Nobody would cut through house lots to dodge a short stretch of busy street that a side path could serve
    k = k[~(bad[k] & (side | (r["street_detour_m"] <= r["length_m"] + 250)).to_numpy()[k])]
    return r.loc[k].reset_index(drop=True)


# --------------------------------------------------------------------------------------------------------------------------
# 3. Whose land, what is in the way, what it might cost
# --------------------------------------------------------------------------------------------------------------------------

FT = 3.28084
# Dollars: (low, central, high). "csv" = research/unit_costs.csv or research/greenways/greenway_costs.csv. The rest is our guess.
COST = {
    "path_ft": (435, 1000, 1700),      # csv short_connector_path: rests on one finished City job (Copperfield, $940-1,240 a foot)
    "slope_ft": (125, 175, 225),       # guess, added where the ground slopes over 8%
    "steep_ft": (375, 525, 675),       # guess, added instead where it slopes over 15%
    "open_path_ft": (40, 120, 250),    # guess: a path is there; widen, repair, sign
    "road_ft": (10, 30, 60),           # guess: a driveway or parking lot is there; mark and sign
    "sidepath_ft": (758, 890, 1326),   # csv arterial_shared_use_path, $4.0M-7.0M a mile
    "least": (30_000, 60_000, 120_000),  # guess: no job costs less than this for survey, design, permit and crew
    "least_short": (5_000, 15_000, 40_000),  # guess: the same for a curb ramp or up to 15 m of path
    "ditch": (15_000, 40_000, 100_000),  # guess: pipe or small culvert, drainage area under 64 acres
    "span_ft": (4_200, 15_600, 26_400),  # csv ped_bike_bridge_creek_by_length
    "ramp": (50_000, 200_000, 500_000),  # guess: where a street or path is on a bridge or in a tunnel at the join
    "under": (150_000, 500_000, 1_500_000),  # guess: a path squeezed under an existing street bridge
    "easement": (10_000, 35_000, 100_000),  # guess, each private parcel
    "school": (10_000, 25_000, 75_000),  # guess: agreement and fencing
    "house": (50_000, 550_000, 950_000),  # guess, each house lot: side-yard easement, buy the house, buy it and more
    "rail": (500_000, 2_500_000, 14_500_000),  # low: gated crossing at track level (guess); high: csv bridge over a highway
}
# Creek bridge length by drainage area in acres. Measured: lengths of the 371 path bridges over such creeks in and around Austin
# on OpenStreetMap; quarter of them shorter than the first figure, half than the second, nine in ten than the third.
SPAN_FT = {64: (30, 42, 128), 320: (32, 50, 116), 640: (44, 80, 260)}


def _share_near(pts, w, link, geoms, d, n):
    """Length of each link whose cells lie within ``d`` metres of any of ``geoms``."""
    hit = np.zeros(len(pts), bool)
    if len(geoms):
        hit[shapely.STRtree(np.asarray(geoms, object)).query(pts, predicate="dwithin", distance=d)[0]] = True
    return np.bincount(link, weights=w * hit, minlength=n), hit


def assess(t: gpd.GeoDataFrame, edges: gpd.GeoDataFrame, quiet: np.ndarray) -> gpd.GeoDataFrame:
    """Land, barriers, class and cost for each candidate."""
    t = t.reset_index(drop=True)
    n = len(t)
    lay = Layers(edges, quiet, busy_edges(edges, quiet))
    land = np.stack(t["land"].to_numpy())
    line = t.geometry.to_numpy()
    xy, link = shapely.get_coordinates(line, return_index=True)
    pts = shapely.points(xy)
    seg = np.zeros(len(xy))
    same = link[1:] == link[:-1]
    d = np.hypot(*np.diff(xy, axis=0).T) * same
    seg[1:] += d / 2
    seg[:-1] += d / 2
    code = land_code(lay, pts)

    # Private parcels: which ones, how many metres in each
    private = np.isin(code, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 18])
    house = code == 1
    pi, li = shapely.STRtree(lay.parcels.geometry.to_numpy()).query(pts[private], predicate="intersects")
    pr = pd.DataFrame({"link": link[private][pi], "m": seg[private][pi], "house": house[private][pi],
                       "pid": lay.parcels["PARCEL_ID"].fillna("").to_numpy()[li].astype(str), "row": li})
    pr.loc[pr["pid"].isin(["", "0"]), "pid"] = "r" + pr["row"].astype(str)
    pr = pr.groupby(["link", "pid"]).agg(m=("m", "sum"), house=("house", "max")).reset_index().query("m > 4")
    t["private_parcels"] = pr.groupby("link").size().reindex(range(n), fill_value=0).to_numpy()
    t["house_parcels"] = pr[pr["house"]].groupby("link").size().reindex(range(n), fill_value=0).to_numpy()

    # What is already on the ground
    foot = lay.t["footpath"][1]
    sw = gpd.read_parquet(RAW / "sidewalks.parquet")
    sw = sw[sw["PEDESTRIAN_FACILITY_TYPE"].isin(["EXISTING_SIDEWALK", "SHARED_USE_PATH", "SHARED_STREET"])]
    ut = gpd.read_parquet(RAW / "urban_trails_public.parquet")
    on_ground = np.concatenate([foot, lay.t["pard_trail"][1], ut[ut["BUILD_STATUS"].eq("EXISTING")].geometry.to_numpy(), sw.geometry.to_numpy()])
    t["path_there_m"], on_path = _share_near(pts, seg, link, on_ground, 4.0, n)
    road_m, on_road = _share_near(pts, seg, link, lay.t["pavement"][1], 4.0, n)
    t["road_there_m"] = np.bincount(link, weights=seg * (on_road & ~on_path), minlength=n)
    walks = lay.osm["highway"].isin(["footway", "path", "cycleway", "pedestrian", "track"])
    rides = lay.osm[walks & (lay.osm["bicycle"].isin(["yes", "designated", "permissive"]) | lay.osm["highway"].eq("cycleway"))].geometry.to_numpy()
    walk_only = lay.osm[walks & lay.osm["bicycle"].isin(["no", "dismount", "private"])].geometry.to_numpy()
    t["bikes_allowed"] = _share_near(pts, seg, link, rides, 4.0, n)[0] >= 0.6 * t["length_m"]
    t["bikes_banned"] = _share_near(pts, seg, link, walk_only, 4.0, n)[0] >= 0.3 * t["length_m"]
    steps = lay.osm[lay.osm["highway"].eq("steps")].geometry.to_numpy()
    t["steps"] = _share_near(pts, seg, link, steps, 3.0, n)[0] > 0
    t["fence"] = False
    t.loc[np.unique(shapely.STRtree(lay.fence.geometry.to_numpy()).query(line, predicate="intersects")[0]), "fence"] = True
    gates = gpd.read_parquet(RAW / "osm_barrier_nodes.parquet")
    gates = gates[gates["barrier"].isin(["gate", "lift_gate", "swing_gate", "sliding_gate", "chain"])]
    t["gate"] = False
    t.loc[np.unique(shapely.STRtree(gates.geometry.to_numpy()).query(line, predicate="dwithin", distance=5.0)[0]), "gate"] = True
    ez = gpd.read_parquet(RAW / "easements.parquet")
    use = (ez["EASEMENT_TYPE"].fillna("") + " " + ez["EASEMENT_USE"].fillna("")).str.upper()
    walk = use.str.contains("ACCESS|SIDEWALK|TRAIL|PUBLIC USE|PEDESTRIAN|BIKE") & ~ez["EASEMENT_STATUS"].fillna("").str.upper().isin(["RELEASED", "VACATED"])
    drain = use.str.contains("DRAINAGE|WATER QUALITY|D\\.E\\.")
    t["access_easement_m"] = _share_near(pts[private], seg[private], link[private], ez[walk].geometry.to_numpy(), 0.5, n)[0]
    t["drainage_easement_m"] = _share_near(pts[private], seg[private], link[private], ez[drain & ~walk].geometry.to_numpy(), 0.5, n)[0]

    # Creeks and rail. A crossing on an existing path or road counts as already bridged.
    def crossings(gdf, val):
        a, b = shapely.STRtree(gdf.geometry.to_numpy()).query(line, predicate="intersects")
        out = pd.DataFrame({"link": a, "val": np.asarray(val)[b], "at": shapely.point_on_surface(shapely.intersection(line[a], gdf.geometry.to_numpy()[b]))})
        there = np.concatenate([foot, lay.t["pavement"][1]])
        out["bridged"] = False
        out.loc[np.unique(shapely.STRtree(there).query(out["at"].to_numpy(), predicate="dwithin", distance=4.0)[0]), "bridged"] = True
        return out
    ck = crossings(lay.creeks, lay.creeks["acres"])
    ck_open = ck[~ck["bridged"]]
    t["creek_acres"] = ck_open.groupby("link")["val"].max().reindex(range(n)).to_numpy()
    top = ck_open.sort_values("val", ascending=False).drop_duplicates("link").set_index("link")["at"].reindex(range(n)).to_numpy()
    t["creek_at_m"] = shapely.line_locate_point(line, np.where(pd.isna(top), None, top))
    t["creek_bridged"] = np.isin(np.arange(n), ck[ck["bridged"]]["link"])
    rl = crossings(lay.rail, np.ones(len(lay.rail)))
    t["rail"] = np.isin(np.arange(n), rl[~rl["bridged"]]["link"])
    t["rail_bridged"] = np.isin(np.arange(n), rl[rl["bridged"]]["link"])

    L = t["length_m"].to_numpy()
    big_creek = t["creek_acres"].fillna(-1).to_numpy() >= 64
    small = t["creek_acres"].notna().to_numpy() & ~big_creek
    m = {LAND[k]: land[:, k] for k in LAND}
    homes = m["house lot"] > 4
    # A public access easement across a house lot means the lot need not be bought
    homes &= ~((t["access_easement_m"] >= 0.9 * np.maximum(m["house lot"], 1)).to_numpy())
    beside = (t["beside_m"] > 0.5 * t["length_m"]).to_numpy()
    t["street_jog"] = along_street(t).to_numpy()
    lifted = edges[(edges["bridge"].notna() | edges["tunnel"].notna()) & (quiet | busy_edges(edges, quiet))].geometry.to_numpy()
    t["level_change"] = False
    short = np.flatnonzero(t["length_m"] <= 30)
    t.loc[short[np.unique(shapely.STRtree(lifted).query(line[short], predicate="dwithin", distance=20.0)[0])], "level_change"] = True
    t["under_street"] = False
    t.loc[np.unique(shapely.STRtree(lay.t["under"][1]).query(line, predicate="intersects")[0]), "under_street"] = True
    under = t["under_street"].to_numpy()
    others = t["private_parcels"].to_numpy() - t["house_parcels"].to_numpy()
    hard_land = (m["golf"] > 4) | (m["airport"] > 4) | (m["preserve"] > 4) | (m["rail land"] > 8)
    owned = (others > 0) | (np.array([sum(land[i, k] for k in (2, 3, 4, 5, 6, 7, 8, 10, 18)) for i in range(n)]) > 4)
    klass = np.full(n, "A", object)
    klass[big_creek | (m["school"] > 4) | under] = "B"
    klass[owned] = "C"
    klass[homes | t["rail"].to_numpy() | hard_land | (others > 2)] = "D"
    # A path that riders may already use needs no new permission, whoever owns the ground
    open_now = (t["bikes_allowed"] & (t["path_there_m"] >= 0.8 * t["length_m"])).to_numpy() & ~(big_creek | under | homes | t["rail"].to_numpy() | hard_land)
    klass[open_now] = "A"
    others, owned, school_m = np.where(open_now, 0, others), owned & ~open_now, np.where(open_now, 0, m["school"])
    klass[t["building_m"].to_numpy() > 3] = "X"
    t["class"] = klass
    t["path_there"] = (t["path_there_m"] >= 0.8 * t["length_m"]) & (klass != "X")
    t["barrier"] = np.select(
        [t["building_m"] > 3, t["rail"], under, big_creek, hard_land & (m["golf"] > 4), hard_land & (m["preserve"] > 4), hard_land & (m["airport"] > 4), beside, homes, m["school"] > 4,
         m["apartments"] > 4, m["church"] > 4, m["business"] > 4, m["common area or private park"] > 4, t["path_there"], L <= 15, small, m["park"] > 0.4 * L, m["city land"] > 0.4 * L, owned],
        ["building", "railway", "under a street bridge", "creek", "golf course", "nature preserve", "airport", "beside a busy street", "house lots", "school", "apartments", "church", "business lots", "common area",
         "existing footpath", "last few metres", "ditch", "park", "city land", "other private land"], "street right-of-way")

    # Cost
    beside_m = L * beside
    there = np.minimum(t["path_there_m"], L - beside_m)
    road = np.minimum(t["road_there_m"], np.maximum(L - beside_m - there, 0))
    new = np.maximum(L - beside_m - there - road, 0)
    for k, tag in enumerate(("low", "central", "high")):
        c = FT * (new * COST["path_ft"][k] + there * COST["open_path_ft"][k] + road * COST["road_ft"][k] + beside_m * COST["sidepath_ft"][k])
        c = np.maximum(c, np.where(L <= 15, COST["least_short"][k], COST["least"][k])) + t["level_change"].to_numpy() * COST["ramp"][k]
        span = np.zeros(n)
        for acres, ft in SPAN_FT.items():
            span[t["creek_acres"].to_numpy() == acres] = ft[k]
        c = c + span * COST["span_ft"][k] + small * COST["ditch"][k] + (under & (t["path_there_m"] < 0.8 * L).to_numpy()) * COST["under"][k]
        c = c + np.maximum(others, owned.astype(int)) * COST["easement"][k] + (school_m > 4) * COST["school"][k]
        c = c + np.where(homes, np.maximum(t["house_parcels"], 1), 0) * COST["house"][k] + t["rail"].to_numpy() * COST["rail"][k]
        t[f"cost_{tag}"] = c
    t["land"] = ["; ".join(f"{LAND[k]} {land[i, k]:.0f} m" for k in np.argsort(-land[i]) if land[i, k] >= 2) for i in range(n)]
    t["small_ditch"] = small
    t["land_private"] = [land[i, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 18]].tolist() for i in range(n)]
    return t


def land_code(lay: Layers, pts: np.ndarray) -> np.ndarray:
    """The land code under each point, by the same rules the grid uses."""
    out = np.zeros(len(pts), np.uint8)
    for name in ("other_parcel", "land_use", "row", "city", "other_park", "park", "school"):
        tree, _, val = lay.t[name]
        i, j = tree.query(pts, predicate="intersects")
        o = np.argsort(j, kind="stable")
        v = out.copy()
        v[i[o]] = val[j[o]]
        if name in ("city", "other_park"):
            v = np.where(np.isin(out, [9, 12, 16, 17]), out, v)
        out = v
    for name, r, over, to in STRIPS:
        i = np.unique(lay.t[name][0].query(pts, predicate="dwithin", distance=r)[0])
        out[i] = np.where(np.isin(out[i], over), to, out[i])
    return out


# --------------------------------------------------------------------------------------------------------------------------
# 4. Slope, from the City's 2-foot contours (2021)
# --------------------------------------------------------------------------------------------------------------------------

CONTOURS = "https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services/ELEVATION_contours_2021/FeatureServer/0/query"


def _key(g) -> str:
    b = g.bounds
    return "_".join(f"{v:.0f}" for v in (*b, g.length))


def fetch_slopes(t: gpd.GeoDataFrame) -> pd.DataFrame:
    """Heights along each link where it crosses a contour. Saved by link shape, so a rerun fetches only what is new."""
    import httpx

    f = RAW / "link_slopes.parquet"
    old = pd.read_parquet(f) if f.exists() else pd.DataFrame({"key": [], "at": [], "z": []})
    line = shapely.simplify(t.geometry.to_numpy(), 1.5)
    todo = {}
    for g, k in zip(line, map(_key, t.geometry)):
        if g.length >= 15:
            todo[k] = g
    todo = {k: g for k, g in todo.items() if k not in set(old["key"])}
    c = httpx.Client(timeout=90, limits=httpx.Limits(max_connections=4))

    def one(a):
        k, g = a
        q = {"where": "1=1", "geometry": ",".join(f"{v:.0f}" for v in g.buffer(6).bounds), "geometryType": "esriGeometryEnvelope", "inSR": 32614, "outSR": 32614,
             "outFields": "ELEVATION", "f": "geojson", "geometryPrecision": 1, "maxAllowableOffset": 1}
        for wait in (1, 3, 8, 20):
            try:
                fs = c.get(CONTOURS, params=q).json()["features"]
                break
            except Exception:
                time.sleep(wait)
        else:
            return None
        at, z = [], []
        for x in fs:
            h = shapely.intersection(g, shapely.geometry.shape(x["geometry"]))
            for p in shapely.get_parts(h):
                if p.is_empty:  # a contour near the link that does not cross it
                    continue
                at.append(float(shapely.line_locate_point(g, shapely.point_on_surface(p))))
                z.append(float(x["properties"]["ELEVATION"]) / FT)
        o = np.argsort(at)
        return {"key": k, "at": np.array(at, float)[o], "z": np.array(z, float)[o]}

    with ThreadPoolExecutor(4) as ex:
        new = [r for r in ex.map(one, todo.items()) if r]
    out = pd.concat([old, pd.DataFrame(new)], ignore_index=True) if new else old
    out.to_parquet(f)
    print(f"contours: {len(new)} new, {len(todo) - len(new)} failed, {len(out)} in all")
    return out


def apply_slopes(t: gpd.GeoDataFrame, prof: pd.DataFrame) -> gpd.GeoDataFrame:
    """Add grade and a measured creek width; adjust cost and class.

    * ``max_grade_pct``: steepest 20 m, leaving out the stretch a creek bridge would span
    * creek bridge length, creeks draining 640 acres or more: how wide the ground is less than 4 ft above the creek's lowest
      point, measured along the link and kept within 30-260 ft, the range of real path bridges here. The 2 ft contours are too
      coarse for smaller creeks, which keep the median length of real bridges (``SPAN_FT``)
    * new path costs more on slopes over 8% and over 15% (``COST``); where the ground climbs 4 m or more within 20 m the link
      becomes class D (switchbacks, walls or stairs)
    """
    t = t.copy()
    P = {k: (np.asarray(a, float)[np.isfinite(a)], np.asarray(z, float)[np.isfinite(a)]) for k, a, z in zip(prof["key"], prof["at"], prof["z"])}
    n = len(t)
    grade, span, rise = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    creek, at = t["creek_acres"].fillna(-1).to_numpy() >= 64, t["creek_at_m"].to_numpy()
    for i, g in enumerate(t.geometry):
        a, z = P.get(_key(g), (np.zeros(0), np.zeros(0)))
        if g.length < 15:
            continue
        if len(a) < 2:
            grade[i] = 0.0 if _key(g) in P else np.nan
            continue
        x = np.arange(0, g.length + 2.5, 2.5)
        h = np.interp(x, a, z)
        dry = np.ones(len(x), bool)
        if creek[i]:
            by = np.flatnonzero(np.abs(x - at[i]) <= 25) if np.isfinite(at[i]) else np.arange(len(x))
            m = int(by[np.argmin(h[by])])
            for up in (4, 8):
                lo = hi = m
                while lo > 0 and h[lo - 1] < h[m] + up / FT:
                    lo -= 1
                while hi < len(x) - 1 and h[hi + 1] < h[m] + up / FT:
                    hi += 1
                if up == 4:
                    span[i] = x[hi] - x[lo]
            dry[lo:hi + 1] = False  # the creek banks, up to 8 ft
        w = min(8, len(x) - 1)
        ok = dry[:-w] & dry[w:]
        dz = np.abs(h[w:] - h[:-w])
        if ok.any():
            grade[i] = 100 * dz[ok].max() / (w * 2.5)
        else:
            grade[i] = 0.0
        rise[i] = h.max() - h.min() if not creek[i] else (h[dry].max() - h[dry].min() if dry.any() else 0)
    t["max_grade_pct"], t["span_m"] = grade, span
    there = t["path_there"].to_numpy()
    k15, k8 = (np.nan_to_num(grade) > 15) & ~there, (np.nan_to_num(grade) > 8) & ~there
    new = np.maximum(t["length_m"] - t["path_there_m"] - t["road_there_m"], 0) * (t["beside_m"] <= 0.5 * t["length_m"])
    guess = t["creek_acres"].map({a: ft[1] for a, ft in SPAN_FT.items()}).to_numpy(float)
    seen = np.isfinite(span) & (t["creek_acres"].to_numpy() >= 640)
    feet = np.where(seen, np.clip(span * FT, 30, 260), guess)
    t["span_ft"] = np.where(creek, feet, np.nan)
    for j, tag in enumerate(("low", "central", "high")):
        t[f"cost_{tag}"] += FT * new * np.where(k15, COST["steep_ft"][j], np.where(k8, COST["slope_ft"][j], 0.0))
        was = t["creek_acres"].map({a: ft[j] for a, ft in SPAN_FT.items()}).fillna(0).to_numpy(float)
        t[f"cost_{tag}"] += np.where(seen, (feet * (0.7, 1.0, 1.4)[j] - was) * COST["span_ft"][j], 0.0)
    cliff = (np.nan_to_num(grade) > 20) & (np.nan_to_num(rise) >= 4) & ~there & t["class"].isin(["A", "B", "C"]).to_numpy()
    t["cliff"] = cliff
    t.loc[cliff, "class"] = "D"
    return t


@njit(cache=True)
def _ball(indptr, nbr, wt, starts, sdist, limit, dist, seen):
    """Distances from a point to every node within ``limit``. Fills ``dist`` and returns how many entries of ``seen`` are set."""
    hd = [(0.0, starts[0])]
    hd.clear()
    n = 0
    for k in range(len(starts)):
        if sdist[k] < dist[starts[k]]:
            if dist[starts[k]] == np.inf:
                seen[n] = starts[k]
                n += 1
            dist[starts[k]] = sdist[k]
            heapq.heappush(hd, (sdist[k], starts[k]))
    while len(hd) > 0:
        d, u = heapq.heappop(hd)
        if d > dist[u]:
            continue
        for q in range(indptr[u], indptr[u + 1]):
            v, nd = nbr[q], d + wt[q]
            if nd <= limit and nd < dist[v]:
                if dist[v] == np.inf:
                    seen[n] = v
                    n += 1
                dist[v] = nd
                heapq.heappush(hd, (nd, v))
    return n


@njit(cache=True)
def _sides(indptr, nbr, wt, eu, ev, elen, ea, sa, eb, sb, L, people, near, gain):
    """People within ``near`` metres of each end whose ride to the other end gets at least ``gain`` metres shorter."""
    n, m = len(indptr) - 1, len(ea)
    da, db = np.full(n, np.inf), np.full(n, np.inf)
    ia, ib = np.empty(n, np.int64), np.empty(n, np.int64)
    out = np.zeros((m, 2))
    s, d = np.empty(2, np.int64), np.empty(2)
    for k in range(m):
        lim = near + L[k] + gain
        s[0], s[1], d[0], d[1] = eu[ea[k]], ev[ea[k]], sa[k], max(0.0, elen[ea[k]] - sa[k])
        na = _ball(indptr, nbr, wt, s, d, lim, da, ia)
        s[0], s[1], d[0], d[1] = eu[eb[k]], ev[eb[k]], sb[k], max(0.0, elen[eb[k]] - sb[k])
        nb = _ball(indptr, nbr, wt, s, d, lim, db, ib)
        for q in range(na):
            u = ia[q]
            if da[u] <= near and db[u] - da[u] - L[k] >= gain:
                out[k, 0] += people[u]
        for q in range(nb):
            u = ib[q]
            if db[u] <= near and da[u] - db[u] - L[k] >= gain:
                out[k, 1] += people[u]
        da[ia[:na]] = np.inf
        db[ib[:nb]] = np.inf
    return out


def who_gains(t: gpd.GeoDataFrame, edges: gpd.GeoDataFrame, quiet: np.ndarray) -> np.ndarray:
    """Residents plus jobs within a 1.5 km quiet ride of each end that would reach the other end at least 400 m sooner."""
    ids, code, csr, _ = quiet_graph(edges, quiet)
    b = gpd.read_parquet(ROOT / "data/raw/census/census_blocks_2020_austin.parquet", columns=["GEOID20", "POP20", "geometry"]).to_crs(CRS)
    w = pd.read_parquet(ROOT / "data/raw/census/lodes_wac_2024_austin.parquet")
    n = b["POP20"].to_numpy(float) + b["GEOID20"].astype(str).map(w.assign(k=w["geoid20"].astype(str)).set_index("k")["workplace_jobs"]).fillna(0).to_numpy(float)
    e = edges[quiet]
    ends = np.unique(code[quiet].ravel())
    xy = np.zeros((len(ids), 2))
    for col, k in ((0, 0), (1, -1)):
        p = shapely.get_point(e.geometry.to_numpy(), k)
        xy[code[quiet, col]] = np.column_stack([shapely.get_x(p), shapely.get_y(p)])
    from scipy.spatial import cKDTree
    c = b.representative_point()
    d, i = cKDTree(xy[ends]).query(np.column_stack([c.x, c.y]))
    people = np.bincount(ends[i[d <= 500]], weights=n[d <= 500], minlength=len(ids))
    return _sides(*csr, code[:, 0], code[:, 1], edges["length_m"].to_numpy(float), *(t[c].to_numpy() for c in ("a", "sa", "b", "sb", "length_m")), people, 1500.0, 400.0)


# --------------------------------------------------------------------------------------------------------------------------
# 5. Plans, names, output
# --------------------------------------------------------------------------------------------------------------------------

NO_ROUTE_SAVES = 5000.0  # metres credited when no quiet route exists within 10 km


def _names(edges: gpd.GeoDataFrame, idx: np.ndarray, at: np.ndarray) -> list[str]:
    """Street name at each end. An unnamed path is described by the nearest named street."""
    named = edges[edges["name"].notna() & ~edges["highway"].isin(["motorway", "motorway_link", "service"])]
    tree = shapely.STRtree(named.geometry.to_numpy())
    j = tree.query_nearest(at, all_matches=False)[1]
    near, own, hw = named["name"].to_numpy()[j], edges["name"].to_numpy()[idx], edges["highway"].to_numpy()[idx]
    return [o if isinstance(o, str) else (f"path near {k}" if h in PATHS else f"alley near {k}" if h == "service" else f"unnamed street near {k}") for o, k, h in zip(own, near, hw)]


def plan_match(t: gpd.GeoDataFrame) -> pd.Series:
    """Which City plan, if any, already follows the link: at least half of it within 25 m of a planned line."""
    def g(p):
        return gpd.read_parquet(p).to_crs(CRS)
    ut = g(RAW / "urban_trails_public.parquet")
    ut = ut[~ut["BUILD_STATUS"].isin(["EXISTING"]) & ut["BUILD_STATUS"].notna()]
    pr = ut["PRIORITY_2023UTP"].map({"1": "tier 1", "2": "tier 2", "3": "tier 3"}).fillna("")
    a = pd.DataFrame({"what": ("Urban trail" + ut["PROPOSED_TRAIL_NAME"].map(lambda v: f" ({v.strip()})" if isinstance(v, str) else "") + ": "
                               + ut["BUILD_STATUS"].str.lower().str.replace("_", " ") + pr.map(lambda v: f", {v}" if v else "")), "geometry": ut.geometry, "rank": 1})
    mo = g(COA / "aaa_moped_lines.parquet")
    b = pd.DataFrame({"what": "City project: " + mo["project_name"].fillna("unnamed").str.strip() + " (" + mo["current_phase_name_simple"].fillna("").str.lower() + ")", "geometry": mo.geometry,
                      "rank": mo["current_phase_name_simple"].map({"Complete": 0, "Construction": 0}).fillna(2)})
    bp = g(COA / "asmp_bike_plan_2023.parquet")
    c = pd.DataFrame({"what": "2023 bicycle plan: " + bp["ProjectNameLimitsOnly"].fillna("unnamed").str.strip() + " (" + bp["PhaseSimple"].fillna("").str.lower() + ")", "geometry": bp.geometry, "rank": 3})
    pp = g(RAW / "pard_proposed_trails.parquet")
    d = pd.DataFrame({"what": "Parks proposed trail: " + pp["PARK_NAME"].fillna("").str.title(), "geometry": pp.geometry, "rank": 4})
    plan = pd.concat([a, b, c, d], ignore_index=True)
    plan = plan[~shapely.is_missing(plan["geometry"].to_numpy())].reset_index(drop=True)
    pg = plan["geometry"].to_numpy()
    i, j = shapely.STRtree(pg).query(t.geometry.to_numpy(), predicate="dwithin", distance=25.0)
    share = shapely.length(shapely.intersection(t.geometry.to_numpy()[i], shapely.buffer(pg[j], 25.0))) / t.geometry.length.to_numpy()[i]
    m = pd.DataFrame({"i": i, "what": plan["what"].to_numpy()[j], "rank": plan["rank"].to_numpy()[j], "share": share, "along": shapely.length(pg[j])})
    m = m[(m["share"] >= 0.5)].sort_values(["i", "rank", "share"], ascending=[True, True, False])
    # A planned line that only passes across the link is not a plan for it
    out = m.groupby("i")["what"].first().reindex(range(len(t))).fillna("")

    old = RAW / "earlier_connectors.geojson"
    if old.exists():
        o = gpd.read_file(old).to_crs(CRS)
        i, j = shapely.STRtree(o.geometry.to_numpy()).query(t.geometry.to_numpy(), predicate="dwithin", distance=60.0)
        mid = shapely.distance(shapely.line_interpolate_point(t.geometry.to_numpy()[i], 0.5, normalized=True), o.geometry.to_numpy()[j])
        e = pd.DataFrame({"i": i, "id": o["connector_id"].to_numpy()[j], "d": mid}).query("d <= 90").sort_values("d").groupby("i")["id"].first().reindex(range(len(t)))
        out = pd.Series([w + ("; " if w and isinstance(k, str) else "") + (f"earlier gap list {k}" if isinstance(k, str) else "") for w, k in zip(out, e)])
    return out


def loose_paths(t: gpd.GeoDataFrame, edges: gpd.GeoDataFrame, quiet: np.ndarray) -> pd.DataFrame:
    """Links to a piece of path or alley that touches no other quiet street: do they lead anywhere?

    A garden loop or a delivery alley is cut off from the quiet network, so a link to it looks as if it saved an endless
    detour. It helps a rider only if a second link lets them ride through. For each such link this gives the piece's length,
    the most that a ride through the piece saves (metres), and the partner link that ride needs. ``keep`` is false where no
    pair saves 700 m and the piece is under 1 km long.
    """
    ids, code, (ip, nb, wt), _ = quiet_graph(edges, quiet)
    comp = connected_components(csr_matrix((np.ones(len(nb)), nb, ip), shape=(len(ids),) * 2), directed=False)[1]
    L = edges["length_m"].to_numpy(float)
    street = quiet & ~edges["highway"].isin([*PATHS, "service"]).to_numpy()
    n = comp.max() + 1
    street_m = np.bincount(comp[code[street, 0]], weights=L[street], minlength=n)
    all_m = np.bincount(comp[code[quiet, 0]], weights=L[quiet], minlength=n)
    a, b = t["a"].to_numpy(), t["b"].to_numpy()
    ca, cb = comp[code[a, 0]], comp[code[b, 0]]
    la, lb = (street_m[ca] < 30) & (ca != cb), (street_m[cb] < 30) & (ca != cb)
    flip = lb & (~la | (all_m[cb] < all_m[ca]))  # the loose end first
    piece = np.where(flip, cb, ca)
    ie, js = np.where(flip, b, a), np.where(flip, t["sb"], t["sa"])
    oe, os_ = np.where(flip, a, b), np.where(flip, t["sa"], t["sb"])
    r = pd.DataFrame({"loose_m": np.where(la | lb, all_m[piece], np.nan), "through_m": np.nan, "partner": ""}, index=t.index)
    P = [(i, j) for g in pd.Series(np.flatnonzero(la | lb)).groupby(piece[la | lb]).groups.values()
         for x, i in enumerate(np.flatnonzero(la | lb)[g]) for j in np.flatnonzero(la | lb)[g][x + 1:]]
    if P:
        i, j = np.array(P).T
        far = lambda e, s: _pair_distances(ip, nb, wt, code[:, 0], code[:, 1], L, e[i], s[i].astype(float), e[j], s[j].astype(float), np.full(len(i), FAR))
        length = t["length_m"].to_numpy()
        gain = np.minimum(far(oe, os_), FAR) - far(ie, js) - length[i] - length[j]
        lid = t["link_id"].to_numpy()
        through = np.full(len(t), -np.inf)
        partner = np.full(len(t), "", object)
        for k in np.argsort(gain):
            for x, y in ((i[k], j[k]), (j[k], i[k])):
                through[x], partner[x] = gain[k], lid[y]
        r["through_m"], r["partner"] = np.where(np.isfinite(through), np.minimum(through, NO_ROUTE_SAVES), np.nan), partner
    r["keep"] = r["loose_m"].isna() | (r["through_m"] >= 700) | (r["loose_m"] >= 1000)
    return r


def finish(t: gpd.GeoDataFrame, edges: gpd.GeoDataFrame, quiet: np.ndarray) -> gpd.GeoDataFrame:
    lp = loose_paths(t, edges, quiet)
    t, lp = t[lp["keep"]].reset_index(drop=True), lp[lp["keep"]].reset_index(drop=True)
    a, b = t["a"].to_numpy(), t["b"].to_numpy()
    geom = edges.geometry.to_numpy()
    pa, pb = shapely.line_interpolate_point(geom[a], t["sa"].to_numpy()), shapely.line_interpolate_point(geom[b], t["sb"].to_numpy())
    line = shapely.simplify(t.geometry.to_numpy(), 1.5)
    line = np.array([shapely.LineString([(p.x, p.y), *g.coords, (q.x, q.y)]) for p, g, q in zip(pa, line, pb)], object)
    line = shapely.remove_repeated_points(line, 0.5)
    U, V, EL = edges["u"].to_numpy(), edges["v"].to_numpy(), edges["length_m"].to_numpy()
    o = gpd.GeoDataFrame({"link_id": t["link_id"].to_numpy()}, geometry=line, crs=CRS)
    o["a_edge"], o["b_edge"] = edges["edge_id"].to_numpy()[a], edges["edge_id"].to_numpy()[b]
    o["a_xy"], o["b_xy"] = [[p.x, p.y] for p in pa], [[p.x, p.y] for p in pb]
    o["a_node"], o["b_node"] = np.where(t["sa"] <= EL[a] / 2, U[a], V[a]), np.where(t["sb"] <= EL[b] / 2, U[b], V[b])
    o["length_m"] = t["length_m"].round(1)
    o["quiet_detour_before_m"] = t["quiet_detour_m"].where(np.isfinite(t["quiet_detour_m"])).round(0)
    o["no_quiet_route"] = ~np.isfinite(t["quiet_detour_m"])
    o["saved_m"] = np.where(o["no_quiet_route"], NO_ROUTE_SAVES, t["quiet_detour_m"].clip(upper=FAR) - t["length_m"])
    o["saved_m"] = np.where(lp["loose_m"].isna(), o["saved_m"], lp["through_m"].fillna(0).clip(lower=0)).round(0)
    o["street_detour_m"] = t["street_detour_m"].where(np.isfinite(t["street_detour_m"])).round(0)
    o["pocket_km"] = (np.minimum(t["a_island_m"], t["b_island_m"]) / 1000).round(2)
    g = who_gains(t, edges, quiet)
    o["people_a"], o["people_b"] = g[:, 0].round().astype(int), g[:, 1].round().astype(int)
    # A rough order of value: people on both sides (geometric mean) times kilometres saved, at most 3
    o["value"] = (np.sqrt(g[:, 0] * g[:, 1]) * np.minimum(o["saved_m"], 3000) / 1000).round(0)
    o["class"], o["barrier"], o["land"], o["private_parcels"] = t["class"], t["barrier"], t["land"], t["private_parcels"]
    for k in ("low", "central", "high"):
        o[f"cost_{k}"] = (t[f"cost_{k}"] / 1000).round().astype(int) * 1000
    o["path_there"], o["street_jog"], o["under_street"] = t["path_there"], t["street_jog"], t["under_street"]
    o["planned"] = plan_match(t).to_numpy()
    na, nb = _names(edges, a, pa), _names(edges, b, pb)
    o["near"] = [f"{x} to {y}" for x, y in zip(na, nb)]
    o["max_grade_pct"] = t.get("max_grade_pct", pd.Series(np.nan, index=t.index)).round(0)
    lim = gpd.read_parquet(RAW / "limited_access_communities.parquet").to_crs(CRS)
    one_way_out = np.zeros(len(t), bool)
    one_way_out[shapely.STRtree(lim.geometry.to_numpy()).query(line, predicate="intersects")[0]] = True
    notes = []
    for k, r in enumerate(t.itertuples()):
        w = []
        if r.path_there:
            w.append("a path is already there and mapped as open to bikes" if r.bikes_allowed else "a path or sidewalk is already there")
        if r.bikes_banned:
            w.append("the path there is mapped as closed to bikes")
        if np.isfinite(r.creek_acres) and r.creek_acres >= 64:
            ft = getattr(r, "span_ft", np.nan)
            w.append(f"creek draining over {r.creek_acres:.0f} acres, " + (f"bridge about {ft:.0f} ft" if np.isfinite(ft) else "bridge length unknown"))
        if r.small_ditch:
            w.append("small ditch")
        if r.creek_bridged:
            w.append("creek already crossed by a path or road")
        if r.rail_bridged:
            w.append("rail already crossed by a path or road")
        if r.gate:
            w.append("gate within 5 m")
        if r.fence:
            w.append("fence or wall mapped across it")
        if r.steps:
            w.append("steps mapped along it")
        if r.road_there_m > 0.5 * r.length_m:
            w.append("mostly on an existing driveway, parking lot or private road")
        if r.access_easement_m > 0.5 * max(sum(r.land_private), 1) and sum(r.land_private) > 4:
            w.append("an access, sidewalk or public-use easement covers most of the private part")
        if o["max_grade_pct"][k] > 8:
            w.append(f"steep, about {o['max_grade_pct'][k]:.0f}%" + (", needs switchbacks, walls or stairs" if getattr(r, "cliff", False) else ""))
        if one_way_out[k]:
            w.append("touches a neighborhood the fire districts list as having one way in and out")
        if r.barrier == "beside a busy street":
            w.append("runs along a busy street, priced as a side path")
        if r.street_jog:
            w.append(f"a busy street already joins the two ends in {r.street_detour_m:.0f} m")
        if r.level_change:
            w.append("a bridge or tunnel is mapped here, so the two may be at different heights: ramp priced in")
        if r.under_street:
            w.append("passes under a street bridge")
        if np.isfinite(lp["loose_m"][k]):
            far = lp["through_m"][k]
            w.append(f"joins a {lp['loose_m'][k]:.0f} m piece of path or alley that touches no other quiet street, " + (
                f"so it saves this much only together with {lp['partner'][k]}" if far >= 700 else "so it opens no through route"))
        notes.append("; ".join(w))
    o["notes"] = notes
    return o


def keep_ids(t: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Give each link a lasting id. A link with the same shape as last time keeps its number; a new one gets the next free number.

    Other work refers to links by id, so a rerun must never renumber them.
    """
    f = RAW / "link_ids.parquet"
    old = pd.read_parquet(f) if f.exists() else pd.DataFrame({"key": [], "link_id": []})
    known = dict(zip(old["key"], old["link_id"]))
    free = max([int(v[1:]) for v in known.values()], default=0) + 1
    ids = []
    for k in map(_key, t.geometry):
        if k not in known:
            known[k] = f"L{free:04d}"
            free += 1
        ids.append(known[k])
    pd.DataFrame({"key": list(known), "link_id": list(known.values())}).to_parquet(f)
    return t.assign(link_id=ids)


def main(step: str = "all") -> None:
    edges = _load_edges()
    OUT.mkdir(parents=True, exist_ok=True)
    if step in ("quiet", "all"):
        c = find_closed_streets(edges)
        c.to_parquet(CLOSED)
        print(c["reason"].value_counts().to_dict())
    quiet = quiet_edges(edges)
    if step in ("search", "all"):
        j = map_joins(edges, quiet)
        eid = edges["edge_id"].to_numpy()
        j.assign(path_edge=eid[j["path_edge"]], street_edge=eid[j["street_edge"]]).to_parquet(OUT / "map_joins.parquet")
        print(f"{len(j):,} spots where a path and a street touch but are not joined on the map (or already are, at a corner)")
        r = search(edges, quiet)
        r.to_parquet(RAW / "link_pairs.parquet")
        t = thin(r, edges, quiet)
        print(f"{len(r):,} meeting points, {len(t):,} after keeping the easiest few around each barrier")
        keep_ids(t).to_parquet(RAW / "link_candidates.parquet")

    if step in ("land", "all"):
        t = assess(gpd.read_parquet(RAW / "link_candidates.parquet"), edges, quiet)
        t.to_parquet(RAW / "link_assessed.parquet")
        print(t["class"].value_counts().to_dict(), t["barrier"].value_counts().to_dict())
    if step in ("slope", "all"):
        fetch_slopes(gpd.read_parquet(RAW / "link_assessed.parquet").query("`class` != 'X'"))
    if step in ("finish", "all"):
        f = RAW / "link_slopes.parquet"
        t = gpd.read_parquet(RAW / "link_assessed.parquet")
        if f.exists():
            t = apply_slopes(t, pd.read_parquet(f))
        o = finish(t, edges, quiet)
        o.to_parquet(OUT / "links.parquet")
        print(f"{len(o):,} links written to {OUT / 'links.parquet'}", o["class"].value_counts().to_dict())


if __name__ == "__main__":
    main(*sys.argv[1:2])
