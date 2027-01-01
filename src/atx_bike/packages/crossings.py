"""Crossings: score street units AND street crossings together on a network where big streets are real barriers.

The base package model lets a calm rider cross any street at any corner. Here a rider may cross a street at an
unsignalized corner only when the published Mineta criteria (Mekuria, Furth & Nixon 2012, Tables 7 and 8) rate
that crossing LTS 1 or 2, or when there is a traffic signal, a pedestrian hybrid beacon or an all-way stop.

How it works (movement level, no nodes deleted)
  * At every corner on a hard-to-cross street the node is split into its sides: one sub-node per wedge between
    the legs of the big street. A side street attaches to the wedge it comes from.
  * A big street is stored twice, once per side, so someone riding a finished bikeway stays on the side they
    joined until they reach a corner where crossing is allowed. Riding through the bikeway's own corners, or
    turning off on the side they are already on, needs no crossing.
  * The wedges of one corner are joined by zero-length links. A link is open when the corner is signalized or
    otherwise fine to cross, or when its crossing is in the built set.
  * Corners that one project would fix (both roadways of a divided street, a path a few metres from a corner)
    are merged into one buildable crossing.
With every crossing link open, distances equal the base model's exactly (checked in ``self_test``).

Main entry points
  ``load_honest()``                                  network + crossings table (cached)
  ``score_mix(h, units, crossings, start=...)``      percent of trips unlocked by a package of both
  ``optimize(h, budget=..., ...)``                   best package of crossings, street units, or both
"""

from __future__ import annotations

import pickle
from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from numba import njit, prange
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

import atx_bike.packages.problem as pp
from atx_bike.config import StudyConfig, load_config
from atx_bike.packages.problem import DETOUR_MAX, Problem, load_problem
from atx_bike.packages.routing import _pop, _push, trip_distances

# --- Mineta Tables 7 and 8 ---------------------------------------------------------------------------------
# rows: speed limit of the street being crossed (<=25, 30, 35, 40+); columns: total lanes (<=3, 4-5, 6+)
NO_REFUGE = np.array([[1, 2, 4], [1, 2, 4], [2, 3, 4], [3, 4, 4]])
REFUGE = np.array([[1, 1, 2], [1, 2, 3], [2, 3, 4], [3, 4, 4]])

LANE_M = 3.35
SIGNAL_R_M = 30.0        # a corner this close to a signal or PHB counts as signalized
SIGNAL_SPACING_M = 91.44  # 300 ft: a new signal or PHB closer than this to an old one is not a realistic project
MERGE_M = 30.0           # corners this close are one project
MAX_SPAN_M = 75.0
STREETS = {"trunk", "primary", "secondary", "tertiary", "unclassified", "residential"}
SIGNAL_ON = {"TURNED_ON", "PENDING_TAKEOVER"}
SIGNAL_COMING = {"CONSTRUCTION"}      # one in design, or waiting to start, does not count as there


@dataclass(frozen=True)
class Rule:
    """One version of the crossing rule. The defaults are the main case; the rest are sensitivity tests."""

    name: str = "mineta"
    speed_shift: float = 0.0        # add to every posted speed (-5 = streets are easier to cross than posted)
    lane_shift: int = 0
    two_stage: bool = False         # judge each roadway of a divided street with a refuge on its own lanes
    repo_rule: bool = False         # repo's strict rule: any street that is LTS 3+ to ride along is a barrier
    track_sides: bool = True        # False: a finished bikeway can be left on either side at any corner
    free: bool = False              # base model: cross anywhere
    jog_m: float = 0.0              # >0: a project may also include a side path this long between offset corners,
                                    # or from a dead-end corner to a nearby signal ("spot fixes")


def crossing_lts(speed, lanes, refuge) -> np.ndarray:
    """LTS of an unsignalized crossing from the published table. ``lanes`` counts the whole street."""
    s = np.asarray(speed, float)
    r = np.where(s <= 27.5, 0, np.where(s <= 32.5, 1, np.where(s < 37.5, 2, 3)))
    c = np.where(np.asarray(lanes, float) < 3.5, 0, np.where(np.asarray(lanes, float) < 5.5, 1, 2))
    return np.where(np.asarray(refuge, bool), REFUGE[r, c], NO_REFUGE[r, c])


@dataclass
class Honest:
    """The split network. Items (what ``open`` flags refer to): street edges, their second-side copies, links."""

    prob: Problem
    rule: Rule
    indptr: np.ndarray
    nbr: np.ndarray
    arc_item: np.ndarray
    item_len: np.ndarray
    item_edge: np.ndarray       # base edge of an item, -1 for a crossing link
    item_cross: np.ndarray      # crossing index of a link, -1 for streets or for links nobody can build
    item_today: np.ndarray      # link open today
    item_pipe: np.ndarray       # link opens once signals in design or construction are finished
    crossings: gpd.GeoDataFrame
    node_sub: np.ndarray        # first sub-node of each base node (len n+1)
    trips: dict = field(default_factory=dict)
    corner: pd.DataFrame = None  # one row per split base node, for auditing

    def open_items(self, units=None, crossings=None, *, start="pipeline", street_open=None) -> np.ndarray:
        """Which items a calm rider may use. ``crossings='all'`` opens every buildable crossing."""
        st = self.prob.open_edges(units, start=start) if street_open is None else street_open
        out = np.zeros(len(self.item_edge), dtype=bool)
        is_st = self.item_edge >= 0
        out[is_st] = st[self.item_edge[is_st]]
        out |= self.item_today
        if start == "pipeline":
            out |= self.item_pipe
        if crossings is not None:
            has = self.item_cross >= 0
            if isinstance(crossings, str):
                out |= (~is_st) if crossings == "every corner" else has
            else:
                m = np.zeros(len(self.crossings), dtype=bool)
                m[np.asarray(crossings)] = True
                out[has] |= m[self.item_cross[has]]
        return out

    def distances(self, name: str, item_open: np.ndarray) -> np.ndarray:
        t = self.trips[name]
        return trip_distances(self.indptr, self.nbr, self.arc_item, self.item_len, item_open, t.src_nodes,
                              t.src_ptr, t.dst, t.direct * DETOUR_MAX, pp.N_THREADS)


def _pct(t, ok) -> dict:
    out = {"pct": 100.0 * float(t.w[ok].sum()) / t.total}
    for f in (0, 1):
        m = t.fold == f
        out[f"pct_fold{f}"] = 100.0 * float(t.w[ok & m].sum()) / float(t.w[m].sum())
    return out


def score_mix(h: Honest, units=None, crossings=None, *, start: str = "pipeline", trips=("commute", "everyday"),
              street_open=None) -> dict:
    """Percent of trips with a calm direct route once ``units`` and ``crossings`` are both built.

    ``units``: indices (or a boolean mask) into ``prob.units``. ``crossings``: indices into ``h.crossings``,
    ``'all'`` for every buildable crossing, or ``'every corner'`` for the base model's cross-anywhere rule.
    Returns ``<trips>_pct`` with fold versions, and ``J`` (mean of commute and everyday) the same way.
    """
    op = h.open_items(units, crossings, start=start, street_open=street_open)
    out = {"start": start, "miles": 0.0, "crossings": 0}
    if units is not None:
        out["miles"] = float(h.prob.units["miles"].to_numpy()[np.asarray(units)].sum())
    if crossings is not None:
        out["crossings"] = len(h.crossings) if isinstance(crossings, str) else len(crossings)
    for nm in trips:
        t = h.trips[nm]
        for k, v in _pct(t, h.distances(nm, op) < DETOUR_MAX * t.direct).items():
            out[f"{nm}_{k}"] = v
    if {"commute", "everyday"} <= set(trips):
        for s in ("", "_fold0", "_fold1"):
            out[f"J{s}"] = 0.5 * (out[f"commute_pct{s}"] + out[f"everyday_pct{s}"])
    return out


# --- street attributes for crossing -------------------------------------------------------------------------

def _weighted_median(v, w):
    o = np.argsort(v)
    c = np.cumsum(w[o])
    return v[o][np.searchsorted(c, 0.5 * c[-1])]


def street_table(cfg: StudyConfig, prob: Problem) -> gpd.GeoDataFrame:
    """Speed, total lanes and median for crossing each street edge, in ``prob`` edge order."""
    from atx_bike.analysis.segment_grid_scorer import _canonical_corridor_key, _short_street
    from atx_bike.spatial import _directed_bearing_deg, conflate_lines_by_buffer_and_bearing

    cols = ["edge_id", "osm_id", "u", "v", "highway", "name", "ref", "lanes", "oneway", "ctn_full_street_name", "ctn_total_lane_count",
            "ctn_speed_limit", "txdot_spd_max", "maxspeed", "txdot_num_lanes", "asmp_exist_lanes", "effective_speed_mph",
            "effective_lanes", "lts_existing", "bridge", "tunnel", "length_m", "in_austin_fp", "geometry"]
    e = gpd.read_parquet(cfg.processed_dir / "austin_network_edges.parquet", columns=cols)
    e = e.set_index("edge_id").loc[prob.edge_id].reset_index()
    st = e["highway"].isin(STREETS)
    raw = e["name"].fillna(e["ref"]).fillna(e["ctn_full_street_name"].where(st)).fillna("").astype(str)  # ramps and alleys borrow bad names
    e["street"] = raw.map(_short_street)
    e["key"] = raw.map(_canonical_corridor_key)
    st = st.to_numpy()
    s = e[st].copy()

    ctn = gpd.read_parquet(cfg.raw_dir / "coa" / "bike_loc_ctn.parquet").to_crs(cfg.metric_crs)
    m = conflate_lines_by_buffer_and_bearing(s, ctn, ["ONE_WAY", "TOTAL_LANE_COUNT"], buffer_m=18.0)
    ctn_n = pd.to_numeric(m["TOTAL_LANE_COUNT"], errors="coerce")
    ctn_n = ctn_n.where(ctn_n >= 1).to_numpy(float)
    ctn_one = (m["ONE_WAY"] == "Y").to_numpy()
    osm_n = pd.to_numeric(s["lanes"].astype(str).str.extract(r"(\d+)")[0], errors="coerce").to_numpy(float)
    one = s["oneway"].fillna("").isin({"yes", "1", "true", "-1"}).to_numpy()

    # the other roadway of a divided street: opposite direction, same street, within 45 m
    mid = shapely.line_interpolate_point(s.geometry.to_numpy(), 0.5, normalized=True)
    brg = s.geometry.map(_directed_bearing_deg).to_numpy()
    brg = np.where(s["oneway"].astype(str) == "-1", (brg + 180) % 360, brg)
    ow = np.flatnonzero(one)
    tree = shapely.STRtree(s.geometry.to_numpy()[ow])
    a, b = tree.query(mid[ow], predicate="dwithin", distance=45.0)
    a, b = ow[a], ow[b]
    key, hw = s["key"].to_numpy(), s["highway"].to_numpy()
    d = np.abs(brg[a] - brg[b]) % 360
    d = np.minimum(d, 360 - d)
    ok = (d >= 150) & (key[a] == key[b]) & (hw[a] == hw[b])
    a, b = a[ok], b[ok]
    gap = shapely.distance(mid[a], s.geometry.to_numpy()[b])
    pr = pd.DataFrame({"a": a, "b": b, "gap": gap}).sort_values("gap").drop_duplicates("a").set_index("a")
    twin = np.full(len(s), -1)
    twin[pr.index] = pr["b"]
    gaps = np.full(len(s), np.nan)
    gaps[pr.index] = pr["gap"]
    has = twin >= 0

    dflt = {"trunk": 6, "primary": 4, "secondary": 4, "tertiary": 2, "unclassified": 2, "residential": 2}
    fallback = pd.to_numeric(s["asmp_exist_lanes"], errors="coerce").where(lambda x: x >= 1)
    fallback = fallback.combine_first(pd.to_numeric(s["txdot_num_lanes"], errors="coerce").where(lambda x: x >= 1))
    fallback = fallback.fillna(s["highway"].map(dflt)).to_numpy(float)
    own_osm = np.where(np.isfinite(osm_n), osm_n, np.where(one, np.ceil(fallback / 2), fallback))
    osm_total = own_osm + np.where(has, own_osm[np.maximum(twin, 0)], 0)
    ctn_total = np.where(ctn_one & has, ctn_n + np.where(ctn_one[np.maximum(twin, 0)], ctn_n[np.maximum(twin, 0)], np.nan), ctn_n)
    # a one-way roadway with no twin, matched to a two-way centerline, cannot use that centerline's count
    ctn_total = np.where(one & ~has & ~ctn_one, np.nan, ctn_total)
    total = np.where(np.isfinite(ctn_total), ctn_total, osm_total)
    speed = s["effective_speed_mph"].to_numpy(float)
    known = (s["ctn_speed_limit"].notna() | s["txdot_spd_max"].notna() | s["maxspeed"].notna()).to_numpy()

    # one bad match must not open or close a corner: a value that covers less than a quarter of the street within
    # 200 m (or that is only a default) is replaced by the length-weighted median there
    xy = np.column_stack([shapely.get_x(mid), shapely.get_y(mid)])
    w = np.maximum(s["length_m"].to_numpy(float), 1.0)
    sp2, ln2, ow2 = speed.copy(), total.copy(), osm_total.copy()
    for k, ix in s.groupby("key").indices.items():
        if len(ix) < 2 or not k:
            continue
        nb = cKDTree(xy[ix]).query_ball_point(xy[ix], 200.0)
        for i, js in zip(ix, nb):
            js = ix[np.asarray(js)]
            js = js[has[js] == has[i]]
            wj = w[js] * np.where(known[js], 1.0, 0.1)
            if not known[i] or wj[speed[js] == speed[i]].sum() < 0.25 * wj.sum():
                sp2[i] = _weighted_median(speed[js], wj)
            if w[js][total[js] == total[i]].sum() < 0.25 * w[js].sum():
                ln2[i] = _weighted_median(total[js], w[js])
            ow2[i] = _weighted_median(osm_total[js], w[js])

    own = np.where(has, np.maximum(1, np.round(ln2 / 2)), ln2)
    med = np.where(has, gaps - LANE_M * ln2 / 2, 0.0)
    out = pd.DataFrame({
        "is_street": st, "is_oneway": False, "twin": has_all(len(e), st, has), "x_speed": np.nan, "x_lanes": np.nan, "x_own_lanes": np.nan,
        "x_median_m": np.nan, "x_lanes_osm": np.nan, "x_speed_known": False,
    })
    for c, v in (("is_oneway", one), ("x_speed", sp2), ("x_lanes", ln2), ("x_own_lanes", own), ("x_median_m", med), ("x_lanes_osm", ow2), ("x_speed_known", known)):
        out.loc[st, c] = v
    # a service-class street under 4 lanes with a borrowed arterial speed is a side street, not a barrier
    small = e["highway"].isin({"residential"}).to_numpy() & (out["x_lanes"].to_numpy() < 3.5)
    out.loc[small, "x_speed"] = np.minimum(out.loc[small, "x_speed"], 30.0)
    return gpd.GeoDataFrame(pd.concat([e, out], axis=1), geometry="geometry", crs=cfg.metric_crs)


def has_all(n, st, has):
    x = np.zeros(n, dtype=bool)
    x[st] = has
    return x


def edge_barrier(t: pd.DataFrame, rule: Rule, prob: Problem) -> np.ndarray:
    """Per edge: is an unsignalized crossing of this street LTS 3 or 4?"""
    if rule.free:
        return np.zeros(len(t), dtype=bool)
    st = t["is_street"].to_numpy()
    if rule.repo_rule:
        return st & (t["lts_existing"].to_numpy() >= 3)
    ref = (t["x_median_m"].fillna(0) >= 1.83).to_numpy()
    lanes = t["x_lanes"].fillna(2).to_numpy() + rule.lane_shift
    if rule.two_stage:
        lanes = np.where(ref & t["twin"].to_numpy(), t["x_own_lanes"].fillna(2).to_numpy() + rule.lane_shift, lanes)
    hard = crossing_lts(t["x_speed"].fillna(25).to_numpy() + rule.speed_shift, lanes, ref) >= 3
    if "x_busy" in t:           # the greenway study also counts slow streets with heavy traffic
        hard |= t["x_busy"].to_numpy(bool)
    return st & hard


# --- signals and stops --------------------------------------------------------------------------------------

def control_points(cfg: StudyConfig) -> dict[str, gpd.GeoDataFrame]:
    """Operating signals and PHBs, signals under construction, and all-way stops, in metres."""
    sig = gpd.read_parquet(cfg.raw_dir / "coa" / "signals.parquet").to_crs(cfg.metric_crs)
    on = sig[sig["SIGNAL_STATUS"].isin(SIGNAL_ON)]
    # a signal taken down for a street that is being rebuilt right now (I-35 at Woodland) will come back with it
    ways = gpd.read_parquet(cfg.raw_dir / "osm" / "osm_ways_austin.parquet", columns=["highway", "geometry"]).to_crs(cfg.metric_crs)
    dig = ways.loc[ways["highway"] == "construction", "geometry"].union_all()
    gone = sig["SIGNAL_STATUS"].astype(str).str.startswith("REMOVED")
    back = (sig["SIGNAL_STATUS"] == "REMOVED_TEMPORARILY") | (gone & (sig.geometry.distance(dig) <= 50) & (sig.geometry.distance(on.union_all()) > 100))
    coming = sig[sig["SIGNAL_STATUS"].isin(SIGNAL_COMING) | back]
    ox = gpd.read_parquet(cfg.raw_dir / "osm" / "osm_crossings_signals_austin.parquet").to_crs(cfg.metric_crs)
    yes = (ox["highway"] == "traffic_signals") | (ox["crossing"] == "traffic_signals") | (ox["crossing_signals"] == "yes")
    tags = cfg.outputs_dir / "packages" / "crossings" / "osm_stop_tags.parquet"
    if not tags.exists():
        _read_stop_tags(cfg, tags)
    return {"on": on, "coming": coming, "osm": ox[yes], "stop": gpd.read_parquet(tags).to_crs(cfg.metric_crs)}


def _read_stop_tags(cfg, path):
    """``stop=all`` and ``direction`` are not in the downloaded crossings file, so read them from the OSM extract."""
    import osmium

    rows = []

    class H(osmium.SimpleHandler):
        def node(self, n):
            if len(n.tags) and n.tags.get("highway") == "stop":
                rows.append((n.id, n.location.lon, n.location.lat, n.tags.get("stop"), n.tags.get("direction")))

    H().apply_file(str(cfg.raw_dir / "osm" / "austin.osm.pbf"))
    d = pd.DataFrame(rows, columns=["osm_id", "lon", "lat", "stop", "direction"])
    path.parent.mkdir(parents=True, exist_ok=True)
    gpd.GeoDataFrame(d, geometry=gpd.points_from_xy(d["lon"], d["lat"]), crs="EPSG:4326").to_parquet(path)


def _near(points: gpd.GeoDataFrame, xy: np.ndarray) -> np.ndarray:
    p = np.column_stack([points.geometry.x, points.geometry.y])
    return cKDTree(p).query(xy)[0]


# --- build --------------------------------------------------------------------------------------------------

def _mode(s):
    s = s[s.astype(str) != ""].dropna()
    return s.mode().iloc[0] if len(s) else ""


def _all_way_stops(stops, leg, t, xy, split) -> np.ndarray:
    """Split nodes where traffic on every incoming leg of the big street has a stop sign within 35 m."""
    big = leg[leg["big"]]
    be = np.unique(big["edge"].to_numpy())
    g = t.geometry.to_numpy()[be]
    p = stops.geometry.to_numpy()
    i, j = shapely.STRtree(g).query(p, predicate="dwithin", distance=1.5)
    pos = shapely.line_locate_point(g[j], p[i])
    ln = shapely.length(g[j])
    hit = {(int(e), 0) for e, d in zip(be[j], pos) if d <= 35} | {(int(e), 1) for e, d in zip(be[j], ln - pos) if d <= 35}
    one = t["is_oneway"].to_numpy()
    out = []
    for nd, q in big.groupby("node"):
        inc = [(int(e), int(k)) for e, k in zip(q["edge"], q["end"]) if not (one[e] and k == 0)]  # traffic arriving here
        if inc and all(x in hit for x in inc):
            out.append(nd)
    allw = stops[stops["stop"] == "all"]
    near = split[_near(allw, xy[split]) <= 20.0] if len(allw) else np.empty(0, int)
    return np.union1d(np.array(out, dtype=np.int64), near)


def _merge_corners(todo: pd.DataFrame, prob, leg, u, v, L, merge_m=MERGE_M, max_span_m=MAX_SPAN_M) -> np.ndarray:
    """Group corners one project would fix. Returns a crossing number per row of ``todo``."""
    nd = todo["node"].to_numpy()
    pos = pd.Series(np.arange(len(nd)), index=nd)
    xy = todo[["x", "y"]].to_numpy()
    key = todo["key"].to_numpy()
    # two roadways of one divided street joined by a short piece of the side street: always one crossing
    sl = leg[~leg["big"]]["edge"].unique()
    q = sl[np.isin(u[sl], nd) & np.isin(v[sl], nd) & (L[sl] <= 60.0)]
    a, b = pos[u[q]].to_numpy(), pos[v[q]].to_numpy()
    ok = key[a] == key[b]
    a, b = a[ok], b[ok]
    k = len(nd)
    _, atom = connected_components(csr_matrix((np.ones(len(a)), (a, b)), shape=(k, k)), directed=False)
    # corners within MERGE_M on the same street join too, as long as the group stays under MAX_SPAN_M across
    pr = cKDTree(xy).query_pairs(merge_m, output_type="ndarray")
    pr = pr[key[pr[:, 0]] == key[pr[:, 1]]]
    _, grp = connected_components(csr_matrix((np.ones(len(a) + len(pr)), (np.r_[a, pr[:, 0]], np.r_[b, pr[:, 1]])), shape=(k, k)), directed=False)
    out = np.zeros(k, dtype=np.int64)
    nxt = 0
    for _, ix in pd.Series(np.arange(k)).groupby(grp):
        ix = ix.to_numpy()
        at, inv = np.unique(atom[ix], return_inverse=True)
        if len(at) == 1:
            out[ix] = nxt; nxt += 1
            continue
        D = np.hypot(*(xy[ix][:, None] - xy[ix][None]).transpose(2, 0, 1))
        M = np.zeros((len(at), len(at)))
        for i in range(len(at)):
            for j in range(i):
                M[i, j] = M[j, i] = D[np.ix_(inv == i, inv == j)].max()
        lab = fcluster(linkage(M[np.triu_indices(len(at), 1)], "complete"), max_span_m, "distance")
        out[ix] = nxt + lab[inv] - 1
        nxt += lab.max()
    return pd.factorize(out)[0]


def _both_sides(q, leg, t, u, v) -> pd.Series:
    """Does something meet the street from both sides (a through crossing), or only from one (a T)?"""
    cr = q.set_index("node")["cross"]
    g = leg[leg["node"].isin(q["node"])].copy()
    g["cross"] = g["node"].map(cr)
    b = g[g["big"]]
    axis = np.arctan2(np.sin(2 * b["ang"]).groupby(b["cross"]).sum(), np.cos(2 * b["ang"]).groupby(b["cross"]).sum()) / 2
    s = g[~g["big"]].copy()
    e = s["edge"].to_numpy()
    far = np.where(s["end"] == 0, v[e], u[e])
    inner = pd.Series(far).map(cr).to_numpy() == s["cross"].to_numpy()
    link = t["highway"].astype(str).str.endswith("_link").to_numpy()[e]
    s = s[~inner & ~link]
    d = np.sin(s["ang"].to_numpy() - axis.loc[s["cross"]].to_numpy())
    s["sgn"] = np.where(d > 0.17, 1, np.where(d < -0.17, -1, 0))
    n = s[s["sgn"] != 0].groupby("cross")["sgn"].nunique()
    return n.reindex(np.sort(q["cross"].unique())).fillna(0).astype(int)


def _crossing_table(cfg, c, side, t, pts, leg, u, v) -> gpd.GeoDataFrame:
    """One row per buildable crossing, named by its two streets."""
    from atx_bike.analysis.segment_grid_scorer import _FRONTAGE_RE

    q = c[c["cross"] >= 0]
    s = side[["node", "edge", "left"]].copy()
    s["cross"] = s["node"].map(q.set_index("node")["cross"])
    s = s.dropna(subset=["cross"])
    s["nm"] = t["street"].to_numpy()[s["edge"]]
    s["hw"] = t["highway"].to_numpy()[s["edge"]]
    s["key"] = t["key"].to_numpy()[s["edge"]]
    s["bigkey"] = s["node"].map(q.set_index("node")["key"])
    rank = {"trunk": 0, "primary": 0, "secondary": 1, "tertiary": 2, "unclassified": 3, "residential": 4, "cycleway": 5, "path": 6}
    s["rk"] = s["hw"].map(rank).fillna(8) + np.where(s["nm"] == "", 20, 0)
    s = s[s["key"] != s["bigkey"]]
    first = s.sort_values("rk").drop_duplicates("cross").set_index("cross")
    names = s[s["nm"] != ""].sort_values("rk").groupby("cross")["nm"].agg(lambda x: " / ".join(pd.unique(x)[:2]))
    g = q.groupby("cross")
    out = pd.DataFrame({
        "street": g["street"].agg(_mode), "x": g["x"].mean(), "y": g["y"].mean(), "corners": g.size(), "speed": g["speed"].max(),
        "lanes": g["lanes"].max(), "lanes_osm": g["lanes_osm"].max(), "divided": g["divided"].max(), "median_m": g["median_m"].min(),
        "austin": g["austin"].max(), "speed_known": g["speed_known"].max(), "highway": g["highway"].agg(_mode),
        "sides_used": g["n_sides_used"].max(), "coming_signal": g["coming"].max(), "nodes": g["node"].agg(list),
    })
    what = {"cycleway": "bike path", "path": "path", "footway": "path", "service": "driveway or alley", "track": "path", "pedestrian": "path"}
    out["side_street"] = names.reindex(out.index)
    fb = first["hw"].reindex(out.index).map(what).fillna("side street")
    out["side_type"] = first["hw"].reindex(out.index)
    out["side_street"] = out["side_street"].fillna("unnamed " + fb)
    out["name"] = out["street"].replace("", "(unnamed street)") + " at " + out["side_street"]
    out["xlts"] = crossing_lts(out["speed"], out["lanes"], out["median_m"].fillna(0) >= 1.83)
    xy = out[["x", "y"]].to_numpy()
    out["signal_m"] = np.minimum(_near(pts["on"], xy), _near(pts["osm"], xy))
    out["frontage"] = out["street"].str.contains(_FRONTAGE_RE)
    out["through"] = _both_sides(q, leg, t, u, v) >= 2 if leg is not None else False
    # what a City could really put in: not next to a signal, not a highway frontage road, not a 55+ mph highway
    out["buildable"] = (out["signal_m"] >= SIGNAL_SPACING_M) & ~out["frontage"] & (out["speed"] <= 50) & ~out["coming_signal"].astype(bool)
    gd = gpd.GeoDataFrame(out, geometry=gpd.points_from_xy(out["x"], out["y"]), crs=cfg.metric_crs)
    ll = gd.geometry.to_crs("EPSG:4326")
    gd["lat"], gd["lon"] = ll.y, ll.x
    cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs(cfg.metric_crs)
    j = gpd.sjoin(gd[["geometry"]], cd[["COUNCIL_DISTRICT", "geometry"]], how="left", predicate="within")
    gd["district"] = pd.to_numeric(j[~j.index.duplicated()]["COUNCIL_DISTRICT"], errors="coerce")
    gd["in_austin"] = gd["district"].notna()
    return gd


def _spots(cfg, rule, c, side, leg, t, pts, prob, u, v, L):
    """Spot fixes: a crossing (where one is needed) plus the short side path that ties offset corners together.

    Corners on one hard street are grouped while the group spans at most ``jog_m``. A project opens the group's
    stressful street pieces, and its crossing unless one of its corners already has a signal or all-way stop.
    """
    hard = t["is_street"].to_numpy() & ~prob.edge_calm & (t["key"].to_numpy() != "")
    ends = pd.DataFrame({"node": np.r_[u, v], "edge": np.tile(np.arange(len(t)), 2)})
    ends["key"], ends["hard"] = t["key"].to_numpy()[ends["edge"]], hard[ends["edge"]]
    hk = ends[ends["hard"]].groupby("node")["key"].agg(_mode).rename("hkey")
    ends = ends.join(hk, on="node").dropna(subset=["hkey"])
    side2 = ends[ends["key"] != ends["hkey"]]
    extra = np.setdiff1d(side2["node"].unique(), c["node"].to_numpy())
    q = ends[ends["node"].isin(extra) & ends["hard"] & (ends["key"] == ends["hkey"])]
    ei = q["edge"].to_numpy()
    ex = pd.DataFrame({"node": q["node"].to_numpy(), "key": q["key"].to_numpy(), "street": t["street"].to_numpy()[ei], "speed": t["x_speed"].to_numpy()[ei],
                       "lanes": t["x_lanes"].to_numpy()[ei], "lanes_osm": t["x_lanes_osm"].to_numpy()[ei], "median_m": t["x_median_m"].to_numpy()[ei],
                       "divided": t["twin"].to_numpy()[ei], "austin": t["in_austin_fp"].to_numpy()[ei], "speed_known": t["x_speed_known"].to_numpy()[ei],
                       "highway": t["highway"].to_numpy()[ei]}).groupby("node", as_index=False).first()
    ex["x"], ex["y"] = prob.node_xy[ex["node"], 0], prob.node_xy[ex["node"], 1]
    for col, val in {"signal": False, "coming": False, "stop_all": False, "fine": False, "n_side_legs": 1, "n_sides_used": 1, "cross": -1}.items():
        ex[col] = val
    c = c.copy()
    c["split"], ex["split"] = True, False
    a = pd.concat([c, ex], ignore_index=True)
    a["fine"] = a["fine"].astype(bool)
    todo = a[(a["n_side_legs"] > 0) & (a["key"] != "")]
    a.loc[todo.index, "cross"] = _merge_corners(todo, prob, leg, u, v, L, rule.jog_m, rule.jog_m)
    cr = pd.Series(a["cross"].to_numpy(), index=a["node"].to_numpy())
    cu, cv = cr.reindex(u).fillna(-1).to_numpy(np.int64), cr.reindex(v).fillna(-1).to_numpy(np.int64)
    gk = a[a["cross"] >= 0].groupby("cross")["key"].first()
    inside = hard & (cu == cv) & (cu >= 0)
    inside[inside] = t["key"].to_numpy()[inside] == gk.loc[cu[inside]].to_numpy()
    edge_cross = np.where(inside, cu, -1)
    s2 = side2[["node", "edge"]].copy()
    s2["left"] = 0
    tab = _crossing_table(cfg, a, s2, t, pts, None, u, v)
    g = a[a["cross"] >= 0]
    has_control = g.groupby("cross")["fine"].any()
    tab["has_control"] = has_control
    tab["new_crossing"] = g[g["split"] & ~g["fine"]].groupby("cross").size().reindex(tab.index).fillna(0).gt(0) & ~has_control
    pm = pd.Series(L[inside] * np.where(t["twin"].to_numpy()[inside], 0.5, 1.0)).groupby(cu[inside]).sum()
    tab["path_m"] = pm.reindex(tab.index).fillna(0.0)
    ok = ~tab["frontage"] & (tab["speed"] <= 50)
    tab["buildable"] = ok & ((tab["new_crossing"] & (tab["signal_m"] >= SIGNAL_SPACING_M)) | (~tab["new_crossing"] & (tab["path_m"] > 0)))
    # where the group already has a signal, riders cross there; the project is only the side path
    a.loc[a["cross"].map(has_control).fillna(False).astype(bool), "cross"] = -1
    out = a[a["split"]].drop(columns="split").reset_index(drop=True)
    return tab, out, edge_cross


def build_honest(cfg: StudyConfig, rule: Rule = Rule(), *, prob: Problem | None = None, table=None) -> Honest:
    prob = prob or load_problem(cfg)
    n, m = len(prob.indptr) - 1, len(prob.edge_len)
    t = street_table(cfg, prob) if table is None else table
    big = edge_barrier(t, rule, prob)
    idx = pd.Series(np.arange(n), index=prob.node_ids)
    u, v = idx.loc[t["u"]].to_numpy(), idx.loc[t["v"]].to_numpy()

    # legs: one per edge end, with the direction it leaves the corner in
    g = t.geometry.to_numpy()
    L = shapely.length(g)
    step = np.minimum(15.0, L)
    p0, p1 = shapely.get_point(g, 0), shapely.get_point(g, -1)
    a0, a1 = shapely.line_interpolate_point(g, step), shapely.line_interpolate_point(g, L - step)
    ang = lambda p, q: np.arctan2(shapely.get_y(q) - shapely.get_y(p), shapely.get_x(q) - shapely.get_x(p)) % (2 * np.pi)
    leg = pd.DataFrame({
        "node": np.concatenate([u, v]), "edge": np.tile(np.arange(m), 2), "end": np.repeat([0, 1], m),
        "ang": np.concatenate([ang(p0, a0), ang(p1, a1)]),
    })
    leg["big"] = big[leg["edge"]]
    leg["street"] = t["is_street"].to_numpy()[leg["edge"]]
    leg["key"] = t["key"].to_numpy()[leg["edge"]]
    cand = np.zeros(n, dtype=bool)
    cand[leg.loc[leg["big"], "node"]] = True
    leg = leg[cand[leg["node"]]].sort_values(["node", "ang"]).reset_index(drop=True)
    # where a street's rating changes at a corner, the corner takes the harder side
    bk = leg[leg["big"] & (leg["key"] != "")][["node", "key"]].drop_duplicates()
    same = leg.merge(bk.assign(hit=True), on=["node", "key"], how="left")["hit"].notna().to_numpy()
    leg["big"] |= same & leg["street"].to_numpy()

    nsec = np.ones(n, dtype=np.int64)
    k = leg.groupby("node")["big"].sum()
    split = k.index[k >= 2].to_numpy()
    nsec[split] = k[k >= 2].to_numpy()
    sub = np.concatenate([[0], np.cumsum(nsec)])
    n_sub = int(sub[-1])
    is_split = np.zeros(n, dtype=bool)
    is_split[split] = True

    # wedge of each leg: number of big legs at or before it going counter-clockwise, wrapped
    leg = leg[is_split[leg["node"]]].copy()
    leg["cum"] = leg.groupby("node")["big"].cumsum()
    kk = nsec[leg["node"]]
    leg["left"] = leg["cum"] % kk                      # wedge just counter-clockwise of a big leg / wedge of a side leg
    leg["right"] = np.where(leg["big"], (leg["cum"] - 1) % kk, leg["left"])

    # end attachments per edge and side
    A = {("l", 0): sub[u].copy(), ("l", 1): sub[v].copy(), ("r", 0): sub[u].copy(), ("r", 1): sub[v].copy()}
    for end in (0, 1):
        q = leg[leg["end"] == end]
        base = sub[q["node"].to_numpy()]
        ei = q["edge"].to_numpy()
        # leaving the corner at end 0, the left side of the edge is counter-clockwise; seen from end 1 it is clockwise
        A[("l", end)][ei] = base + (q["left"] if end == 0 else q["right"]).to_numpy()
        A[("r", end)][ei] = base + (q["right"] if end == 0 else q["left"]).to_numpy()
    if rule.track_sides:
        two = np.flatnonzero((A[("l", 0)] != A[("r", 0)]) | (A[("l", 1)] != A[("r", 1)]))
    else:
        two = np.empty(0, dtype=np.int64)

    # --- which corners are already fine ---
    pts = control_points(cfg)
    xy = prob.node_xy
    c = pd.DataFrame({"node": split, "x": xy[split, 0], "y": xy[split, 1]})
    cxy = c[["x", "y"]].to_numpy()
    c["d_coa"], c["d_osm"], c["d_coming"] = _near(pts["on"], cxy), _near(pts["osm"], cxy), _near(pts["coming"], cxy)
    c["signal"] = (c["d_coa"] <= SIGNAL_R_M) | (c["d_osm"] <= 0.6 * SIGNAL_R_M)
    c["coming"] = ~c["signal"] & (c["d_coming"] <= SIGNAL_R_M)
    c["stop_all"] = ~c["signal"] & c["node"].isin(_all_way_stops(pts["stop"], leg, t, xy, split))
    bigleg = leg[leg["big"]]
    side = leg[~leg["big"]]
    c["n_side_legs"] = c["node"].map(side.groupby("node").size()).fillna(0).astype(int)
    c["n_sides_used"] = c["node"].map(side.groupby("node")["left"].nunique()).fillna(0).astype(int)
    ti = bigleg["edge"].to_numpy()
    at = pd.DataFrame({"node": bigleg["node"].to_numpy(), "speed": t["x_speed"].to_numpy()[ti], "lanes": t["x_lanes"].to_numpy()[ti],
                       "lanes_osm": t["x_lanes_osm"].to_numpy()[ti], "median_m": t["x_median_m"].to_numpy()[ti], "twin": t["twin"].to_numpy()[ti],
                       "street": t["street"].to_numpy()[ti], "key": bigleg["key"].to_numpy(), "fp": t["in_austin_fp"].to_numpy()[ti],
                       "known": t["x_speed_known"].to_numpy()[ti], "highway": t["highway"].to_numpy()[ti]})
    ag = at.groupby("node").agg(speed=("speed", "max"), lanes=("lanes", "max"), lanes_osm=("lanes_osm", "max"), median_m=("median_m", "min"),
                                divided=("twin", "max"), street=("street", _mode), key=("key", _mode), austin=("fp", "max"),
                                speed_known=("known", "max"), highway=("highway", _mode))
    c = c.join(ag, on="node")
    c["fine"] = c["signal"] | c["stop_all"]
    c["cross"] = -1

    edge_cross = np.full(m, -1, dtype=np.int64)
    todo = c[~c["fine"] & (c["n_side_legs"] > 0)].copy()
    if rule.jog_m:
        crossings, c, edge_cross = _spots(cfg, rule, c, side, leg, t, pts, prob, u, v, L)
    elif len(todo):
        c.loc[todo.index, "cross"] = _merge_corners(todo, prob, leg, u, v, L)
        crossings = _crossing_table(cfg, c, side, t, pts, leg, u, v)
    else:
        crossings = gpd.GeoDataFrame({"x": []})

    # --- items ---
    links_a, links_b, lc, lt, lp = [], [], [], [], []
    for nd, cr, fine, com in zip(c["node"], c["cross"], c["fine"], c["coming"]):
        for j in range(1, nsec[nd]):
            links_a.append(sub[nd]); links_b.append(sub[nd] + j); lc.append(cr); lt.append(fine); lp.append(com)
    ea = np.concatenate([A[("l", 0)], A[("r", 0)][two], np.array(links_a, dtype=np.int64)])
    eb = np.concatenate([A[("l", 1)], A[("r", 1)][two], np.array(links_b, dtype=np.int64)])
    ea_in, eb_in = ea.copy(), eb.copy()
    nl = len(links_a)
    item_edge = np.concatenate([np.arange(m), two, np.full(nl, -1)])
    item_len = np.concatenate([prob.edge_len, prob.edge_len[two], np.zeros(nl)])
    item_cross = np.concatenate([edge_cross, edge_cross[two], np.array(lc, dtype=np.int64)])
    item_today = np.concatenate([np.zeros(m + len(two), bool), np.array(lt, dtype=bool)])
    item_pipe = np.concatenate([np.zeros(m + len(two), bool), np.array(lp, dtype=bool)])

    # trips that start or end on a split corner may use any side of it (one-way doors, so nobody passes through)
    door = np.flatnonzero(is_split)
    d_in = np.full(n, -1); d_in[door] = n_sub + np.arange(len(door))
    d_out = np.full(n, -1); d_out[door] = n_sub + len(door) + np.arange(len(door))
    da, db = [], []
    for nd in door:
        for j in range(nsec[nd]):
            da.append(d_in[nd]); db.append(sub[nd] + j)
            da.append(sub[nd] + j); db.append(d_out[nd])
    free_item = len(item_edge)
    item_edge = np.append(item_edge, -1); item_len = np.append(item_len, 0.0); item_cross = np.append(item_cross, -1)
    item_today = np.append(item_today, True); item_pipe = np.append(item_pipe, True)

    N = n_sub + 2 * len(door)
    if not rule.track_sides:
        # A big street gets a "get on" and a "get off" point at each corner. Someone who rode in along the street
        # may leave on any side; someone who came from a side street may not pass straight through.
        on = np.full(n, -1); on[door] = N + np.arange(len(door))
        off = np.full(n, -1); off[door] = N + len(door) + np.arange(len(door))
        N += 2 * len(door)
        for end, (out_, in_) in enumerate(((ea, ea_in), (eb, eb_in))):
            q = leg[(leg["end"] == end) & leg["big"]]
            out_[q["edge"].to_numpy()] = on[q["node"].to_numpy()]
            in_[q["edge"].to_numpy()] = off[q["node"].to_numpy()]
        for nd in door:
            da.append(off[nd]); db.append(on[nd])
            for j in range(nsec[nd]):
                da.append(sub[nd] + j); db.append(on[nd])
                da.append(off[nd]); db.append(sub[nd] + j)
    k_items = np.arange(len(ea))
    src = np.concatenate([ea, eb, np.array(da, dtype=np.int64)])
    dst = np.concatenate([eb_in, ea_in, np.array(db, dtype=np.int64)])
    it = np.concatenate([k_items, k_items, np.full(len(da), free_item)])
    o = np.argsort(src, kind="stable")
    indptr = np.concatenate([[0], np.cumsum(np.bincount(src, minlength=N))]).astype(np.int64)

    h = Honest(prob=prob, rule=rule, indptr=indptr, nbr=dst[o].astype(np.int64), arc_item=it[o].astype(np.int64), item_len=item_len,
               item_edge=item_edge, item_cross=item_cross, item_today=item_today, item_pipe=item_pipe, crossings=crossings, node_sub=sub, corner=c)
    for nm, ts in prob.trips.items():
        s2 = np.where(is_split[ts.src_nodes], d_in[ts.src_nodes], sub[ts.src_nodes])
        d2 = np.where(is_split[ts.dst], d_out[ts.dst], sub[ts.dst])
        h.trips[nm] = pp.TripSet(src=ts.src, dst=d2.astype(np.int64), w=ts.w, direct=ts.direct, src_nodes=s2.astype(np.int64), src_ptr=ts.src_ptr, fold=ts.fold)
    return h


def load_honest(cfg: StudyConfig | None = None, rule: Rule = Rule(), *, force: bool = False) -> Honest:
    cfg = cfg or load_config()
    d = cfg.outputs_dir / "packages" / "crossings"
    path = d / f"honest_{rule.name}.pkl"
    if path.exists() and not force:
        with path.open("rb") as fh:
            h = pickle.load(fh)
        h.prob = load_problem(cfg)
        return h
    prob = load_problem(cfg)
    tab = d / "street_table.parquet"
    if tab.exists() and not force:
        t = gpd.read_parquet(tab)
    else:
        t = street_table(cfg, prob)
        d.mkdir(parents=True, exist_ok=True)
        t.to_parquet(tab)
    h = build_honest(cfg, rule, prob=prob, table=t)
    h.prob = None
    with path.open("wb") as fh:
        pickle.dump(h, fh, protocol=5)
    h.prob = prob
    return h


def self_test(h: Honest) -> dict:
    """With every corner open, every trip distance must equal the base model's."""
    out = {}
    for start in ("today", "pipeline"):
        a = h.open_items(None, "every corner", start=start)
        b = h.prob.open_edges(None, start=start)
        for nm in ("commute", "everyday"):
            x, y = h.distances(nm, a), h.prob.distances(nm, b)
            out[start, nm] = (int((np.isfinite(x) != np.isfinite(y)).sum()), float(np.nanmax(np.abs(np.where(np.isfinite(x) & np.isfinite(y), x - y, 0)))))
    return out


# --- optimizer ------------------------------------------------------------------------------------------------
# A project is anything a city can build in one go: project p < U is street unit p, project U + c is crossing c.

@njit(cache=True, parallel=True)
def _trip_needs(indptr, nbr, arc_item, item_len, item_price, item_proj, src_nodes, src_ptr, dst, dmax, active, kmax, n_threads):
    """For each active trip, the unbuilt projects on its cheapest route that is still short enough to count.

    ``item_price``: 0 when open, a price in metres when it can be built, inf when it cannot.
    Returns (needs [n, kmax] padded with -1, count; -1 = no route, -2 = more than ``kmax`` projects).
    """
    n_nodes, n_src, n_trip = len(indptr) - 1, len(src_nodes), len(dst)
    needs = np.full((n_trip, kmax), -1, dtype=np.int32)
    count = np.full(n_trip, -1, dtype=np.int32)
    for t in prange(n_threads):
        cost = np.full(n_nodes, np.inf)
        ln = np.zeros(n_nodes)
        pn = np.zeros(n_nodes, dtype=np.int64)
        pi = np.zeros(n_nodes, dtype=np.int64)
        touched = np.empty(n_nodes, dtype=np.int64)
        cap = 6 * n_nodes
        hd = np.empty(cap)
        hn = np.empty(cap, dtype=np.int64)
        want = np.zeros(n_nodes, dtype=np.int32)
        buf = np.empty(kmax, dtype=np.int32)
        for s in range(t, n_src, n_threads):
            a, b = src_ptr[s], src_ptr[s + 1]
            lim, left = 0.0, 0
            for k in range(a, b):
                if active[k]:
                    lim = max(lim, dmax[k])
                    if want[dst[k]] == 0:
                        want[dst[k]] = 1
                        left += 1
            if left == 0:
                continue
            root = src_nodes[s]
            cost[root] = 0.0; ln[root] = 0.0; pn[root] = -1
            touched[0] = root
            nt = 1
            size = _push(hd, hn, 0, 0.0, root)
            while size > 0 and left > 0:
                d, u, size = _pop(hd, hn, size)
                if d > cost[u]:
                    continue
                if want[u] == 1:
                    want[u] = 2
                    left -= 1
                for q in range(indptr[u], indptr[u + 1]):
                    i = arc_item[q]
                    pr = item_price[i]
                    if pr == np.inf:
                        continue
                    nl = ln[u] + item_len[i]
                    if nl > lim:
                        continue
                    v = nbr[q]
                    nd = d + item_len[i] + pr
                    if nd < cost[v]:
                        if cost[v] == np.inf:
                            touched[nt] = v
                            nt += 1
                        cost[v] = nd; ln[v] = nl; pn[v] = u; pi[v] = i
                        if size < cap:
                            size = _push(hd, hn, size, nd, v)
            for k in range(a, b):
                if not active[k] or want[dst[k]] != 2 or ln[dst[k]] >= dmax[k]:
                    continue
                c, x = 0, dst[k]
                while pn[x] >= 0:
                    i = pi[x]
                    if item_price[i] > 0:
                        p = item_proj[i]
                        dup = False
                        for j in range(min(c, kmax)):
                            if buf[j] == p:
                                dup = True
                                break
                        if not dup:
                            if c < kmax:
                                buf[c] = p
                            c += 1
                    x = pn[x]
                if c > kmax:
                    count[k] = -2
                else:
                    count[k] = c
                    for j in range(c):
                        needs[k, j] = buf[j]
            for k in range(a, b):
                want[dst[k]] = 0
            for j in range(nt):
                cost[touched[j]] = np.inf
    return needs, count


@njit(cache=True, parallel=True)
def _bundle_gain(sets, cnt, cost, w, first_ptr, first_trip, needs, ncount, share, n_threads):
    """For each candidate set: weight of trips it would finish, plus ``share`` of the progress on the rest it touches."""
    out = np.zeros(len(sets))
    for th in prange(n_threads):
        for i in range(th, len(sets), n_threads):
            g = 0.0
            for a in range(cnt[i]):
                p = sets[i, a]
                for q in range(first_ptr[p], first_ptr[p + 1]):
                    k = first_trip[q]
                    # count each trip once: only at its first need that is in this set
                    inn, tot, seen = 0.0, 0.0, False
                    lead = True
                    for j in range(ncount[k]):
                        r = needs[k, j]
                        tot += cost[r]
                        hit = False
                        for b in range(cnt[i]):
                            if sets[i, b] == r:
                                hit = True
                                break
                        if hit:
                            if not seen:
                                seen = True
                                lead = r == p
                            inn += cost[r]
                    if lead:
                        f = inn / tot
                        g += w[k] * (1.0 if f > 0.999999 else share * f)
            out[i] = g
    return out


def _prices(h: Honest, built, menu, pcost, scale, start) -> tuple[np.ndarray, np.ndarray]:
    """Item price (metres) and project id. Street units charge by the length used, crossings per pass."""
    U = len(h.prob.units)
    if "proj" not in h.trips:
        proj = np.full(len(h.item_edge), -1, dtype=np.int64)
        st = h.item_edge >= 0
        proj[st] = h.prob.edge_unit[h.item_edge[st]]
        lk = h.item_cross >= 0
        proj[lk] = U + h.item_cross[lk]
        frac = np.zeros(len(proj))
        ul = np.bincount(h.prob.edge_unit[h.prob.edge_unit >= 0], h.prob.edge_miles[h.prob.edge_unit >= 0], minlength=U)
        s2 = st & (proj >= 0) & (proj < U)
        frac[s2] = h.prob.edge_miles[h.item_edge[s2]] / np.maximum(ul[proj[s2]], 1e-6)
        div = h.crossings["divided"].to_numpy().astype(bool) & (h.crossings["corners"].to_numpy() > 1)
        cl = lk & ~st
        frac[cl] = np.where(div[h.item_cross[cl]], 0.5, 1.0)
        spot_e = lk & st
        frac[spot_e] = 0.25
        h.trips["proj"], h.trips["frac"] = proj, frac
    proj, frac = h.trips["proj"], h.trips["frac"]
    op = h.open_items(None, None, start=start)
    ok = np.zeros(len(pcost), dtype=bool)
    ok[menu] = True
    price = np.full(len(proj), np.inf)
    has = proj >= 0
    can = has & ok[np.maximum(proj, 0)]
    price[can] = np.maximum(pcost[proj[can]] * scale * frac[can], 1e-3)
    if built is not None and len(built):
        b = np.zeros(len(pcost), dtype=bool)
        b[built] = True
        price[has & b[np.maximum(proj, 0)]] = 0.0
    price[op] = 0.0
    return price, proj


class _Trips:
    """Commute and everyday trips of one fold, weighted so that the total is the objective J in percentage points."""

    def __init__(self, h, fold=0):
        self.sets = []
        for nm in ("commute", "everyday"):
            t = h.trips[nm]
            m = np.ones(len(t.w), bool) if fold is None else t.fold == fold
            self.sets.append((t, m, 50.0 * t.w * m / t.w[m].sum()))

    def narrow(self, h, menu, U, start, base=()):
        """Keep only trips the whole menu can unlock and that are not unlocked already: the rest cannot change."""
        base = np.asarray(base, dtype=np.int64)
        both = np.union1d(menu, base).astype(np.int64)
        lo = h.open_items(base[base < U], base[base >= U] - U, start=start)
        hi = h.open_items(both[both < U], both[both >= U] - U, start=start)
        for i, nm in enumerate(("commute", "everyday")):
            t, m, w = self.sets[i]
            lim = DETOUR_MAX * t.direct
            self.sets[i] = (t, m & (h.distances(nm, hi) < lim) & ~(h.distances(nm, lo) < lim), w)
        return self

    def needs(self, h, price, proj, kmax, only=None):
        N, C, W = [], [], []
        for i, (t, m, w) in enumerate(self.sets):
            act = m if only is None else m & only[i]
            a, c = _trip_needs(h.indptr, h.nbr, h.arc_item, h.item_len, price, proj, t.src_nodes, t.src_ptr, t.dst, t.direct * DETOUR_MAX, act, kmax, pp.N_THREADS)
            N.append(a); C.append(c); W.append(w)
        return np.concatenate(N), np.concatenate(C), np.concatenate(W)


def trips_for(h: Honest, menu, start="pipeline", fold=0, base=()) -> _Trips:
    """The trips a menu could change; make it once and pass it to several ``optimize`` calls."""
    return _Trips(h, fold).narrow(h, np.asarray(menu), len(h.prob.units), start, base)


def nested_order(h: Honest, built, pcost, *, start="pipeline", scale=300.0, kmax=8, tr=None) -> np.ndarray:
    """Rank a package from most to least worth keeping by taking projects away, weakest first."""
    tr = tr or trips_for(h, built, start)
    left, out = np.asarray(built).copy(), []
    while len(left) > 1:
        needs, count, w = usage(tr, h, left, pcost, scale, kmax, start)
        loss = np.zeros(len(pcost))
        for j in range(needs.shape[1]):
            q = (count > 0) & (needs[:, j] >= 0)
            np.add.at(loss, needs[q, j], w[q])
        o = left[np.argsort(loss[left] / pcost[left], kind="stable")]
        n = max(1, len(left) // 25)
        out += o[:n].tolist()
        left = np.setdiff1d(left, o[:n])
    return np.array(left.tolist() + out[::-1], dtype=np.int64)


def _best_needs(tr, h, built, menu, pcost, scales, kmax, start):
    """Cheapest set of missing projects per trip over several price levels."""
    best, bc, cost = None, None, None
    ext = np.append(pcost, 0.0)
    for sc in scales:
        price, proj = _prices(h, built, menu, pcost, sc, start)
        nd, ct, w = tr.needs(h, price, proj, kmax)
        c = np.where(ct >= 0, ext[nd].sum(axis=1), np.inf)
        if best is None:
            best, bc, cost = nd, ct, c
        else:
            up = c < cost
            best[up], bc[up], cost[up] = nd[up], ct[up], c[up]
    return best, bc, w


def _greedy_step(needs, count, w, pcost, room, share):
    """Add the bundle with the most benefit per cost; returns its projects (empty when nothing fits)."""
    k = np.flatnonzero((count > 0) & (w > 0))
    if not len(k):
        return np.empty(0, int)
    nd, ct, ww = needs[k], count[k], w[k]
    ext = np.append(pcost, 0.0)
    c = ext[nd].sum(axis=1)
    fit = c <= room
    if not fit.any():
        return np.empty(0, int)
    srt = np.sort(np.where(nd < 0, 2**30, nd), axis=1)
    u, ix = np.unique(srt[fit], axis=0, return_index=True)
    ix = np.flatnonzero(fit)[ix]
    P = len(pcost)
    flat = nd.ravel()
    tid = np.repeat(np.arange(len(k)), nd.shape[1])
    ok = flat >= 0
    flat, tid = flat[ok], tid[ok]
    o = np.argsort(flat, kind="stable")
    ptr = np.concatenate([[0], np.cumsum(np.bincount(flat, minlength=P))])
    g = _bundle_gain(nd[ix], ct[ix], pcost, ww, ptr, tid[o], nd, ct, share, pp.N_THREADS)
    b = ix[np.argmax(g / c[ix])]
    return nd[b][nd[b] >= 0].astype(np.int64)


def _strip(needs, count, add):
    """Remove newly built projects from every trip's list of needs."""
    hit = np.isin(needs, add)
    if hit.any():
        rows = np.flatnonzero(hit.any(axis=1))
        for r in rows:
            keep = needs[r][(needs[r] >= 0) & ~hit[r]]
            needs[r] = -1
            needs[r, : len(keep)] = keep
            count[r] = len(keep)


def optimize(h: Honest, *, budget: float, menu: np.ndarray, pcost: np.ndarray, start="pipeline", scales=(1.0,), share=0.0,
             kmax=8, refresh=0.05, over=1.25, rounds=2, base=None, tr=None, log=None) -> np.ndarray:
    """Best package under ``budget`` (same unit as ``pcost``), judged on fold 0 only.

    Greedy over bundles (the exact set of projects some trip is waiting for), re-routing every ``refresh`` of the
    budget; then overbuild by ``over`` and drop the projects whose removal strands the least travel; repeat.
    ``scales`` turn a project's cost into metres of detour a rider would accept to avoid needing it.
    """
    tr = tr or trips_for(h, menu, start, base=() if base is None else base)
    fixed = np.empty(0, np.int64) if base is None else np.asarray(base, dtype=np.int64)
    built = fixed.copy()
    for r in range(rounds):
        target = budget * (over if r < rounds or over > 1 else 1.0)
        while True:
            spent = pcost[np.setdiff1d(built, fixed)].sum()
            if spent >= target - 1e-9:
                break
            needs, count, w = _best_needs(tr, h, built, menu, pcost, scales, kmax, start)
            stop, got = min(target, spent + max(refresh * budget, pcost[menu].min())), 0
            while spent < stop:
                add = _greedy_step(needs, count, w, pcost, target - spent, share)
                if not len(add):
                    break
                built = np.union1d(built, add)
                spent += pcost[add].sum()
                _strip(needs, count, add)
                got += len(add)
            if not got:
                break
        built = _prune(tr, h, built, fixed, pcost, budget, scales[0], kmax, start, menu)
        if log:
            log(f"round {r}: {len(built)} projects, cost {pcost[built].sum():.2f}")
    return built


def usage(tr: _Trips, h: Honest, built, pcost, scale, kmax, start) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Which built projects each unlocked trip relies on, choosing the route that relies on the fewest."""
    price, proj = _prices(h, None, built, pcost, scale, start)
    return tr.needs(h, price, proj, kmax)


def _prune(tr, h, built, fixed, pcost, budget, scale, kmax, start, menu):
    """Drop the projects that strand the least travel per unit of cost until the package fits the budget."""
    built = np.asarray(built)
    while pcost[np.setdiff1d(built, fixed)].sum() > budget + 1e-9:
        needs, count, w = usage(tr, h, built, pcost, scale, kmax, start)
        loss = np.zeros(len(pcost))
        k = count > 0
        for j in range(needs.shape[1]):
            q = k & (needs[:, j] >= 0)
            np.add.at(loss, needs[q, j], w[q])
        free = np.setdiff1d(built, fixed)
        over = pcost[free].sum() - budget
        o = free[np.argsort(loss[free] / pcost[free], kind="stable")]
        cum = np.cumsum(pcost[o])
        # take out at most a fifth of the excess (or every idle project) before measuring again
        n_drop = max(1, int((loss[o] <= 1e-12).sum() if over > 0 else 0), int(np.searchsorted(cum, max(over / 5, 0))))
        n_drop = min(n_drop, max(1, int(np.searchsorted(cum, over)) + 1))
        built = np.setdiff1d(built, o[:n_drop])
    return built


# --- what decides funding: injuries and bus stops --------------------------------------------------------------

def one_at_a_time(h: Honest, built, *, start="pipeline", units=None) -> pd.DataFrame:
    """Exact J (both folds) each crossing adds alone to the start network, and loses if dropped from ``built``."""
    built = np.asarray(built)
    U = len(h.prob.units)
    un = np.empty(0, np.int64) if units is None else np.asarray(units)
    tr = trips_for(h, built + U, start, fold=None, base=un)
    small = []
    for t, m, w in tr.sets:
        k = np.flatnonzero(m)
        src, first = np.unique(t.src[k], return_index=True)
        node = pd.Series(t.src_nodes, index=np.unique(t.src))
        small.append((w[k], pp.TripSet(src=t.src[k], dst=t.dst[k], w=t.w[k], direct=t.direct[k], src_nodes=node.loc[src].to_numpy(np.int64),
                                       src_ptr=np.append(first, len(k)).astype(np.int64), fold=t.fold[k])))

    def gain(cr):
        op = h.open_items(un, cr, start=start)
        out = []
        for w, t in small:
            d = trip_distances(h.indptr, h.nbr, h.arc_item, h.item_len, op, t.src_nodes, t.src_ptr, t.dst, t.direct * DETOUR_MAX, pp.N_THREADS)
            ok = d < DETOUR_MAX * t.direct
            out += [w[ok].sum(), t.w[ok].sum()]
        return np.array(out)

    full, none = gain(built), gain(built[:0])
    rows = []
    for c in built:
        a, b = gain(np.array([c])) - none, full - gain(built[built != c])
        rows.append((c, a[0] + a[2], b[0] + b[2], a[1], b[1], a[3], b[3]))
    return pd.DataFrame(rows, columns=["crossing", "j_alone", "j_if_dropped", "commutes_alone", "commutes_if_dropped", "everyday_alone", "everyday_if_dropped"])


def add_context(cfg: StudyConfig, crossings: gpd.GeoDataFrame, *, crash_m: float = 45.0, bus_m: float = 75.0) -> gpd.GeoDataFrame:
    """Add serious injuries and deaths of people walking, biking or on scooters near each crossing (2021 on), and bus stops."""
    x = crossings.copy()
    pts = np.column_stack([x["x"], x["y"]])
    c = gpd.read_parquet(cfg.raw_dir / "coa" / "vision_zero_crashes.parquet").to_crs(cfg.metric_crs)
    c = c[~c["is_deleted"].astype(bool) & c.geometry.notna() & ~c.geometry.is_empty]
    num = lambda k: pd.to_numeric(c[k], errors="coerce").fillna(0).to_numpy()
    who = {"ped": "pedestrian", "bike": "bicycle", "scooter": "micromobility"}
    hurt = {k: num(f"{v}_serious_injury_count") for k, v in who.items()}
    dead = {k: num(f"{v}_death_count") for k, v in who.items()}
    s, d = sum(hurt.values()), sum(dead.values())
    keep = (s + d) > 0
    cxy = np.column_stack([c.geometry.x, c.geometry.y])[keep]
    s, d, b = s[keep], d[keep], (hurt["bike"] + dead["bike"] + hurt["scooter"] + dead["scooter"])[keep]
    near = cKDTree(cxy).query_ball_point(pts, crash_m)
    x["walk_bike_serious"] = [int(s[i].sum()) for i in near]
    x["walk_bike_deaths"] = [int(d[i].sum()) for i in near]
    x["bike_scooter_ksi"] = [int(b[i].sum()) for i in near]
    f = pd.read_parquet(cfg.raw_dir / "transit" / "capmetro_stops_freq.parquet")
    f = gpd.GeoDataFrame(f.drop(columns="geometry"), geometry=gpd.points_from_xy(f["stop_lon"], f["stop_lat"]), crs="EPSG:4326").to_crs(cfg.metric_crs)
    f = f[f["weekday_departures"] > 0]
    near = cKDTree(np.column_stack([f.geometry.x, f.geometry.y])).query_ball_point(pts, bus_m)
    dep = f["weekday_departures"].to_numpy()
    x["bus_stops"] = [len(i) for i in near]
    x["weekday_buses"] = [int(dep[i].sum()) for i in near]
    return x


# --- reproduce research/crossings.md ---------------------------------------------------------------------------

SENSITIVITY = [Rule(name="free", free=True), Rule(), Rule(name="turn_free", track_sides=False), Rule(name="repo", repo_rule=True),
               Rule(name="two_stage", two_stage=True), Rule(name="speed_m5", speed_shift=-5), Rule(name="speed_p5", speed_shift=5),
               Rule(name="lane_p1", lane_shift=1), Rule(name="lane_m1", lane_shift=-1)]


def crossing_menu(h: Honest) -> np.ndarray:
    """Project ids of the crossings a City package could choose from."""
    return len(h.prob.units) + np.flatnonzero((h.crossings["buildable"] & h.crossings["in_austin"]).to_numpy())


def run_headline(cfg, out) -> pd.DataFrame:
    """Trips with a calm direct route today, with the pipeline and with the full plan, under every version of the rule."""
    prob = load_problem(cfg)
    full = prob.open_edges(None) | prob.edge_plan
    rows = []
    for rule in SENSITIVITY:
        h = load_honest(cfg, rule)
        t = pd.read_parquet(cfg.outputs_dir / "packages" / "crossings" / "street_table.parquet",
                            columns=["u", "v", "is_street", "lts_existing", "x_median_m", "x_lanes", "x_own_lanes", "x_speed", "twin"])
        f = prob.edge_plan & ~prob.edge_calm & edge_barrier(t, rule, prob)
        hot = np.isin(prob.node_ids, np.r_[t["u"][f], t["v"][f]])
        on_plan = np.unique(h.corner["cross"][(h.corner["cross"] >= 0) & hot[h.corner["node"]]]) if len(h.corner) else np.empty(0, int)
        for lab, kw in {"today": {"start": "today"}, "pipeline": {}, "full plan, lanes only": {"street_open": full},
                        "full plan + crossings on its streets": {"street_open": full, "crossings": on_plan}}.items():
            rows.append(dict(rule=rule.name, state=lab, **score_mix(h, **kw)))
            print(rule.name, lab, round(rows[-1]["commute_pct"], 1), round(rows[-1]["everyday_pct"], 1), flush=True)
        pd.DataFrame(rows).to_csv(out / "headline_by_rule.csv", index=False)
    return pd.DataFrame(rows)


def run_packages(cfg, out, counts=(5, 10, 25, 50, 100, 200)):
    """Best crossings-only packages, each start, plus random picks and the held-out commute years."""
    import json

    h = load_honest(cfg)
    U, menu = len(h.prob.units), crossing_menu(h)
    pcost = np.r_[h.prob.units["miles"].to_numpy(), np.ones(len(h.crossings))]
    names = ("commute", "everyday", "commute_2019", "commute_2022")
    rows, sets = [], {}
    for st in ("pipeline", "today"):
        tr = trips_for(h, menu, st)
        rows.append(dict(N=0, kind="start", **score_mix(h, start=st, trips=names)))
        for n in counts:
            b = optimize(h, budget=n, menu=menu, pcost=pcost, start=st, scales=(300.0, 60.0), refresh=0.1, tr=tr)
            sets[f"{st}_{n}"] = (b - U).tolist()
            rows.append(dict(N=n, kind="best set", **score_mix(h, None, b - U, start=st, trips=names)))
            print(st, n, round(rows[-1]["J_fold1"], 3), flush=True)
        o = nested_order(h, b, pcost, start=st, tr=tr) - U
        sets[f"{st}_order"] = o.tolist()
        rng = np.random.default_rng(0)
        rows += [dict(N=n, kind="nested", **score_mix(h, None, o[:n], start=st)) for n in (25, 50, 100) if n < len(o)]
        rows += [dict(N=100, kind="random", **score_mix(h, None, rng.choice(menu - U, 100, False), start=st)) for _ in range(3)]
        pd.DataFrame(rows).to_csv(out / "opt_mineta.csv", index=False)
        (out / "opt_mineta.json").write_text(json.dumps(sets))


def run_lanes(cfg, out, budgets=(0.5, 1, 1.5, 2, 3, 4, 5, 7.5, 10, 15, 25, 50, 100, 200), after=(25, 100, 200), counts=(25, 50, 100)):
    """The site ranking in miles on the same network, and the best crossings once some of those miles are built."""
    from atx_bike.packages import referee as rf

    h = load_honest(cfg)
    prob, U, menu = h.prob, len(h.prob.units), crossing_menu(h)
    order = rf.baseline_orders(prob)["site_ranking"]
    rows = []
    for st in ("pipeline", "today"):
        for b in (0, *budgets):
            k = rf.take(prob, order, b) if b else None
            r = score_mix(h, k, start=st)
            q = rf.score(prob, k, start=st, trips=("commute", "everyday"))
            rows += [dict(r, order="site_ranking", budget=b, net="honest"),
                     dict(order="site_ranking", budget=b, net="base", start=st, miles=r["miles"], J=rf.objective(q), J_fold0=rf.objective(q, fold=0), J_fold1=rf.objective(q, fold=1))]
    pd.DataFrame(rows).to_csv(out / "lane_curves.csv", index=False)
    pcost = np.r_[np.full(U, 1e-9), np.ones(len(h.crossings))]
    rows = []
    for mi in after:
        k = rf.take(prob, order, mi)
        rows += [dict(score_mix(h, k), mi=mi, what="lanes only"), dict(score_mix(h, k, menu - U), mi=mi, what="all buildable"),
                 dict(score_mix(h, k, "every corner"), mi=mi, what="every corner")]
        tr = trips_for(h, menu, base=k)
        for n in counts:
            b = optimize(h, budget=n, menu=menu, pcost=pcost, scales=(300.0, 60.0), refresh=0.1, tr=tr, base=k)
            rows.append(dict(score_mix(h, k, b[b >= U] - U), mi=mi, what=f"best {n}", ids=str((b[b >= U] - U).tolist())))
        pd.DataFrame(rows).to_csv(out / "crossings_after_lanes.csv", index=False)


def run_top_table(cfg, out):
    """top_crossings.csv: best packages, what each crossing is worth, injuries, bus stops, nearest signal."""
    import json

    h = load_honest(cfg)
    sets = json.loads((out / "opt_mineta.json").read_text())
    x = add_context(cfg, h.crossings)
    tiers = lambda o: [25 if i < 25 else 50 if i < 50 else 100 if i < 100 else 200 for i in range(len(o))]
    o, p2 = np.array(sets["pipeline_order"]), np.array(sets["today_order"])
    alone = one_at_a_time(h, o)[["crossing", "j_alone", "commutes_alone", "everyday_alone"]]
    parts, n0 = [], 0
    for n in (25, 50, 100, len(o)):
        d = one_at_a_time(h, o[:n])
        parts.append(d[d["crossing"].isin(o[n0:n])].assign(package_pipeline=n if n in (25, 50, 100) else 200)[
            ["crossing", "package_pipeline", "j_if_dropped", "commutes_if_dropped", "everyday_if_dropped"]])
        n0 = n
    r = alone.merge(pd.concat(parts), on="crossing").merge(pd.DataFrame({"crossing": p2, "package_today": tiers(p2)}), on="crossing", how="outer")
    r["kind"] = np.where(h.crossings["through"].loc[r["crossing"]], "street to street", "one side (reaches a bikeway)")
    cols = ["name", "lat", "lon", "district", "speed", "lanes", "signal_m", "walk_bike_serious", "walk_bike_deaths", "bike_scooter_ksi", "bus_stops", "xlts", "divided", "speed_known"]
    r = r.merge(x[cols], left_on="crossing", right_index=True).sort_values(["package_pipeline", "j_if_dropped"], ascending=[True, False], na_position="last")
    r.insert(0, "rank", np.arange(1, len(r) + 1))
    r.round(4).to_csv(out / "top_crossings.csv", index=False)


def run_spots(cfg, out, budgets=(7.5, 15, 30, 60), offsets=(0, 10, 15, 25)):
    """Extension: crossings plus side paths of up to 75 m between offset corners, and how much tiny map offsets hide."""
    import json

    h = load_honest(cfg, Rule(name="spots", jog_m=75.0))
    prob, x, U, menu = h.prob, h.crossings, len(h.prob.units), crossing_menu(h)
    cost = np.maximum(0.3 * x["new_crossing"].to_numpy() + 4.7 * x["path_m"].to_numpy() / 1609.344, 0.05)
    pcost = np.r_[prob.units["miles"].to_numpy() * 0.6, cost]
    tr = trips_for(h, menu)
    rows, sets = [dict(budget_musd=0, **score_mix(h))], {}
    for b in budgets:
        c = optimize(h, budget=b, menu=menu, pcost=pcost, tr=tr, scales=(1000.0, 250.0), refresh=0.1) - U
        sets[str(b)] = dict(crossings=c.tolist())
        rows.append(dict(budget_musd=b, spent=cost[c].sum(), new_crossings=int(x["new_crossing"].to_numpy()[c].sum()),
                         path_mi=x["path_m"].to_numpy()[c].sum() / 1609.344, **score_mix(h, None, c)))
    pd.DataFrame(rows).to_csv(out / "opt_spots.csv", index=False)
    (out / "opt_spots.json").write_text(json.dumps(sets))
    full, ec, rows = prob.open_edges(None) | prob.edge_plan, h.item_cross[: len(prob.edge_len)], []
    for lim in offsets:
        tiny = (x["path_m"] > 0) & (x["path_m"] <= lim)
        easy, tiny = np.flatnonzero((tiny & ~x["new_crossing"]).to_numpy()), np.flatnonzero(tiny.to_numpy())
        for st in ("today", "pipeline", "full plan"):
            so = full if st == "full plan" else prob.open_edges(None, start=st)
            r = score_mix(h, None, easy, start="today" if st == "today" else "pipeline", street_open=so)
            row = dict(offset_m=lim, state=st, honest_commute=r["commute_pct"], honest_everyday=r["everyday_pct"])
            for nm in ("commute", "everyday"):
                t = prob.trips[nm]
                row[f"base_{nm}"] = 100 * t.w[prob.unlocked(nm, so | (np.isin(ec, tiny) & (ec >= 0)))].sum() / t.total
            rows.append(row)
    pd.DataFrame(rows).to_csv(out / "micro_offsets.csv", index=False)


def main(argv=None):
    """``python -m atx_bike.packages.crossings [headline] [packages] [lanes] [table] [spots]`` (default: all; about an hour on 2 threads)."""
    import sys

    cfg = load_config()
    out = cfg.outputs_dir / "packages" / "crossings"
    pp.N_THREADS = 2
    steps = (argv or sys.argv[1:]) or ["headline", "packages", "lanes", "table", "spots"]
    print("every corner open equals the base model:", self_test(load_honest(cfg)))
    for name, fn in (("headline", run_headline), ("packages", run_packages), ("lanes", run_lanes), ("table", run_top_table), ("spots", run_spots)):
        if name in steps:
            fn(cfg, out)


if __name__ == "__main__":
    main()
