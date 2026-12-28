"""A turn-aware map for greenway planning: quiet streets, paths, possible new links, crossings and big-street lanes.

Every piece has two rider costs, in metres of easy riding: as it is, and once built (``inf`` = a cautious rider will not
use it as it is). It also has a price in dollars. Riders move from piece to piece. Each move pays for turning, and for
getting across a big street. Where there is no signal, all-way stop or other control, that crossing must be built first.

    net = build()             # about 30 seconds, cached in data/outputs/greenways/network.pkl
"""

from __future__ import annotations

import pickle
from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from numba import njit

from atx_bike.config import load_config
from atx_bike.packages import corrections as cr
from atx_bike.packages import crossings as cx

QUIET, PATH, LANE, BUSY, LINK = range(5)
KINDS = ["quiet street", "path", "finished lane", "big street", "new link"]

# Rider costs. Broach, Dill & Gliebe (2012): a turn is worth 0.042 miles (commute) to 0.074 (other trips), a signal
# 0.021 to 0.036, and a bike boulevard makes distance feel 11% to 18% shorter.
TURN_M, SIGNAL_M, SMALL_CROSS_M = 80.0, 45.0, 25.0
TREATED, PATH_F, LANE_F, NEW_LANE_F = 0.85, 0.80, 1.05, 1.10
# Nothing is a wall. A busy street without a lane feels about 7 times as long (Broach: 7.2 to 8.2 over 30,000 cars a day), and
# crossing one without a signal is worth a detour of about 600 m (450 to 774 over 20,000 cars) or 130 m (92 to 159 at 10,000 to 20,000).
BUSY_NOW, GAP_NOW, CROSS_BIG_M, CROSS_SMALL_M = 7.0, 2.5, 600.0, 130.0
# Prices, dollars. research/unit_costs.csv and research/costs_and_bond.md; a beacon is the City's 2026 figure.
MILE = 1609.344
GREENWAY_PER_M = 600_000 / MILE
LANE_PER_M = 1_000_000 / MILE
BEACON, SMALL_CROSSING = 575_000.0, 150_000.0
ON_GROUND = ["unmapped path", "existing footpath", "curb or map gap", "map gap"]       # there already, only missing from the map
NO_GO = ["house lots", "golf course", "nature preserve", "airport"]        # links the main case leaves out


@dataclass
class Net:
    """``piece``: one row per piece. States are directed pieces (2i forward, 2i+1 back); ``arc_*`` are the moves."""

    piece: gpd.GeoDataFrame
    node_xy: np.ndarray
    indptr: np.ndarray
    arc_to: np.ndarray
    arc_turn: np.ndarray
    arc_cross: np.ndarray        # crossing that must exist for this move, -1 = none needed
    out_ptr: np.ndarray          # states that leave each node
    out_state: np.ndarray
    cross: pd.DataFrame          # one row per crossing project
    edge_piece: np.ndarray       # network edge -> piece, -1 when unused
    cache: dict = field(default_factory=dict)


def _heading(g, from_end: bool):
    """Direction in radians in which each line leaves its start (or its end)."""
    L = shapely.length(g)
    s = np.minimum(18.0, L)
    p = shapely.get_point(g, -1 if from_end else 0)
    q = shapely.line_interpolate_point(g, L - s if from_end else s)
    return np.arctan2(shapely.get_y(q) - shapely.get_y(p), shapely.get_x(q) - shapely.get_x(p)) % (2 * np.pi)


def _classify(e: pd.DataFrame, t: pd.DataFrame, quiet: pd.DataFrame | None):
    """Kind of each edge, and its rider cost per metre as it is and once built."""
    hw = e["highway"].astype(str).to_numpy()
    calm = (e["lts_funded_pipeline"] <= 2).to_numpy()
    fac = e["facility_funded_pipeline"].astype(str).to_numpy()
    lanes, speed = e["effective_lanes"].fillna(2).to_numpy(), e["effective_speed_mph"].fillna(25).to_numpy()
    level = e["asmp_street_level"].fillna(1).to_numpy()
    closed = e["access"].astype(str).isin(["private", "no"]).to_numpy() & ~e["bicycle"].astype(str).isin(["yes", "designated", "permissive"]).to_numpy()
    street = np.isin(hw, ["residential", "unclassified", "living_street", "tertiary", "tertiary_link", "secondary", "secondary_link",
                          "primary", "primary_link", "trunk", "trunk_link"])
    small = np.isin(hw, ["residential", "unclassified", "living_street", "tertiary", "tertiary_link"]) & (lanes <= 3) & (speed <= 30) & (level <= 2)
    path = np.isin(hw, ["cycleway", "path", "pedestrian", "footway", "track"])
    alley = (hw == "service") & ((e["service"].astype(str) == "alley") | e["bicycle"].astype(str).isin(["designated", "yes"])).to_numpy()
    k = np.full(len(e), -1)
    k[street] = BUSY
    k[street & calm & np.isin(fac, ["separated", "buffered_lane", "bike_lane", "neighborhood_bikeway"])] = LANE
    k[small & calm] = QUIET
    k[(path & calm)] = PATH
    k[alley & calm] = QUIET
    k[closed | ~e["is_traversable_ideal"].to_numpy() | np.isin(hw, ["motorway", "motorway_link"])] = -1
    now, then = np.full(len(e), np.inf), np.full(len(e), np.inf)
    now[k == QUIET], then[k == QUIET] = 1.0, TREATED
    now[k == LANE] = then[k == LANE] = LANE_F
    now[k == BUSY], then[k == BUSY] = BUSY_NOW, NEW_LANE_F
    dirt = e["surface"].astype(str).isin(["unpaved", "dirt", "ground", "gravel", "fine_gravel", "earth", "grass", "sand", "mud"]).to_numpy() | (hw == "track")
    now[k == PATH] = then[k == PATH] = np.where(dirt, 1.5, PATH_F)[k == PATH]
    now[alley & (k == QUIET)], then[alley & (k == QUIET)] = 1.25, 1.1
    done = (k == QUIET) & (fac == "neighborhood_bikeway")
    now[done] = TREATED
    if quiet is not None:     # daily cars: over about 1,500 a street stops feeling quiet; over about 3,000 signs and humps cannot fix it
        adt = quiet["adt_est"].reindex(e["edge_id"]).fillna(600).to_numpy()
        f = np.interp(adt, [500, 1500, 3000, 6000, 12000], [1.0, 1.1, 1.45, 2.2, 3.0])
        q = k == QUIET
        now[q] *= f[q]
        then[q] = np.where(adt[q] > 3000, now[q], TREATED * np.interp(adt[q], [500, 1500, 3000], [1.0, 1.05, 1.25]))
        shut = quiet["gated_private"].reindex(e["edge_id"]).fillna(False).to_numpy(bool)
        k[shut] = -1
    price = np.zeros(len(e))
    L = e["length_m"].to_numpy()
    price[(k == QUIET) & ~done] = (GREENWAY_PER_M * L)[(k == QUIET) & ~done]
    price[(k == QUIET) & (then >= now)] = 0.0
    price[k == BUSY] = (LANE_PER_M * L)[k == BUSY]
    return k, now, then, price


def elevation(xy, crs, path) -> np.ndarray:
    """Ground height in metres at each corner: the nearest City spot elevations (2003), weighted by distance."""
    from scipy.spatial import cKDTree
    z = gpd.read_parquet(path).to_crs(crs)
    d, i = cKDTree(np.column_stack([z.geometry.x, z.geometry.y])).query(xy, k=4)
    w = 1 / np.maximum(d, 3.0) ** 2
    out = (z["ELEVATION"].to_numpy()[i] * 0.3048 * w).sum(1) / w.sum(1)
    return np.where(d[:, 0] < 150, out, np.nan)


def hill_factor(grade: np.ndarray) -> np.ndarray:
    """How much longer a slope feels, averaged over riding it both ways. Broach et al. put climbs of 2-4% at 1.4 to 1.7
    times flat distance, 4-6% at 2.2 to 3.9, and more above that; capped because grades over one block are noisy."""
    return np.interp(np.nan_to_num(np.abs(grade)), [0.015, 0.03, 0.05, 0.08], [1.0, 1.25, 1.9, 2.8])


def _barrier_legs(t, cn, u, v, geom):
    """Every edge end at a node on a hard-to-cross street, with the side of that street it is on."""
    big = cx.edge_barrier(t, cx.Rule(), None)
    m = len(t)
    leg = pd.DataFrame({"node": np.concatenate([u, v]), "edge": np.tile(np.arange(m), 2), "end": np.repeat([0, 1], m),
                        "ang": np.concatenate([_heading(geom, False), _heading(geom, True)])})
    leg["big"] = big[leg["edge"]]
    leg["key"], leg["street"] = t["key"].to_numpy()[leg["edge"]], t["is_street"].to_numpy()[leg["edge"]]
    at = np.zeros(cn, bool)
    at[leg.loc[leg["big"], "node"]] = True
    x = leg[at[leg["node"]]]
    bk = x[x["big"] & (x["key"] != "")][["node", "key"]].drop_duplicates().assign(hit=True)
    same = x.merge(bk, on=["node", "key"], how="left")["hit"].notna().to_numpy()
    leg.loc[x.index, "big"] = x["big"].to_numpy() | (same & x["street"].to_numpy())
    return leg, big


@njit(cache=True)
def _moves(node_ptr, end_state_in, end_state_out, end_ang, end_wedge, end_minor, node_nw, node_cross, node_ok, end_piece, count_only, to, turn, cross, indptr):
    """All legal moves at every node. An 'end' is one piece-side arriving at / leaving a node."""
    k = 0
    for n in range(len(node_ptr) - 1):
        a, b = node_ptr[n], node_ptr[n + 1]
        deg = 0
        for i in range(a, b):
            new = True
            for j in range(a, i):
                if end_piece[j] == end_piece[i]:
                    new = False
            deg += new
        for i in range(a, b):
            for j in range(a, b):
                if end_piece[i] == end_piece[j]:
                    continue
                c, cost = -1, 0.0
                if node_nw[n] >= 2 and end_wedge[i] != end_wedge[j]:
                    if node_ok[n]:
                        cost += 45.0
                    elif node_cross[n] >= 0:
                        c = node_cross[n]
                        cost += 45.0
                    else:
                        continue
                if count_only:
                    indptr[end_state_in[i] + 1] += 1
                    continue
                d = abs(end_ang[i] - end_ang[j]) % (2 * np.pi)
                d = min(d, 2 * np.pi - d)
                bend = np.pi - d
                if deg > 2:
                    if bend > 0.87:
                        cost += 80.0
                    elif bend > 0.52:
                        cost += 30.0
                    if end_minor[i] and end_minor[j] and node_nw[n] < 2:
                        for q in range(a, b):
                            if not end_minor[q]:
                                cost += 25.0
                                break
                s = end_state_in[i]
                p = indptr[s]
                to[p], turn[p], cross[p] = end_state_out[j], cost, c
                indptr[s] += 1
                k += 1
    return k


def build(*, links: str | None = "data/outputs/greenways/links.parquet", quiet: str | None = "data/outputs/greenways/quiet_edges.parquet",
          force: bool = False, name: str = "network", hard: bool = False) -> Net:
    """``hard``: also allow links across house lots, golf courses, the nature preserve and the airport."""
    from pathlib import Path

    cfg = load_config()
    out = cfg.outputs_dir / "greenways"
    f = out / f"{name}.pkl"
    if f.exists() and not force:
        return pickle.loads(f.read_bytes())
    P, c = cr.load()          # leaves out freeways; also has the price of a lane on each big street, from the last bet's costing
    e = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet").drop_duplicates("edge_id")
    e = e.set_index("edge_id").loc[P.edge_id].reset_index()
    nodes = gpd.read_parquet(cfg.processed_dir / "austin_network_nodes.parquet")
    xy = np.column_stack([nodes.geometry.x, nodes.geometry.y])
    idx = pd.Series(np.arange(len(nodes)), index=nodes["node_id"])
    t = gpd.read_parquet(out / "street_table.parquet").set_index("edge_id").loc[e["edge_id"]].reset_index()
    q = pd.read_parquet(quiet).drop_duplicates("edge_id").set_index("edge_id") if quiet and Path(quiet).exists() else None
    kind, now, then, price = _classify(e, t, q)

    per_m = (c["cost"].to_numpy() * 1e6 / np.maximum(P.units["length_m"].to_numpy(), 1))
    unit = P.edge_unit
    b = (kind == BUSY) & (unit >= 0)
    price[b] = np.clip(per_m[unit[b]], 100, 6000) * e["length_m"].to_numpy()[b]

    u, v = idx.loc[e["u"]].to_numpy(), idx.loc[e["v"]].to_numpy()
    geom = e.geometry.to_numpy()
    leg, big = _barrier_legs(t, len(nodes), u, v, geom)
    corner = pd.read_parquet(out / "corners.parquet")
    corner["n"] = idx.reindex(P.node_ids[corner["node"]]).to_numpy()
    ok, cross_of = np.zeros(len(nodes), bool), np.full(len(nodes), -1)
    ok[corner["n"]] = corner["fine"] | corner["coming"]
    X = gpd.read_parquet(out / "crossings.parquet").reset_index(drop=True)
    # corners that no side street needs today still need a crossing if a new link or lane arrives there
    lone = corner[(corner["cross"] < 0) & ~(corner["fine"] | corner["coming"])]
    cross_of[corner["n"]] = corner["cross"]
    cross_of[lone["n"]] = len(X) + np.arange(len(lone))
    X = pd.concat([X[["name", "street", "x", "y", "speed", "lanes", "side_type", "signal_m", "buildable", "in_austin", "nodes"]],
                   lone.assign(name=lone["street"], side_type="", signal_m=lone["d_coa"], buildable=True, in_austin=lone["austin"], nodes=[[i] for i in lone["node"]])
                   [["name", "street", "x", "y", "speed", "lanes", "side_type", "signal_m", "buildable", "in_austin", "nodes"]]], ignore_index=True)
    X["price"] = np.where((X["lanes"] < 3.5) & (X["speed"] <= 37.5), SMALL_CROSSING, BEACON)
    X["now"] = np.where(X["price"] == SMALL_CROSSING, CROSS_SMALL_M, CROSS_BIG_M)
    X.loc[X["speed"] > 47.5, "price"] = 2 * BEACON      # high-speed roads need a full signal or more
    X.loc[X["speed"] > 47.5, "now"] = 2 * CROSS_BIG_M

    use = np.flatnonzero(kind >= 0)
    G = gpd.GeoDataFrame({"edge_id": e["edge_id"].to_numpy()[use], "kind": kind[use], "a": u[use], "b": v[use], "len": e["length_m"].to_numpy()[use],
                          "now": (now * e["length_m"].to_numpy())[use], "then": (then * e["length_m"].to_numpy())[use], "price": price[use],
                          "name": t["street"].to_numpy()[use], "big": big[use], "highway": e["highway"].to_numpy()[use], "link_id": "", "cls": "", "barrier": "",
                          "austin": e["in_austin_fp"].to_numpy()[use]}, geometry=geom[use], crs=e.crs)
    if links and Path(links).exists():
        K = gpd.read_parquet(links)
        K = K[~K["class"].isin(["X"]) & (hard | ~K["barrier"].isin(NO_GO))]
        a, bb = idx.reindex(K["a_node"]).to_numpy(), idx.reindex(K["b_node"]).to_numpy()
        good = np.isfinite(a) & np.isfinite(bb) & (a != bb)
        K, a, bb = K[good], a[good].astype(int), bb[good].astype(int)
        g = K.geometry.to_numpy()                                         # run the line out to the corners it joins
        flip = np.hypot(*(xy[a] - shapely.get_coordinates(shapely.get_point(g, 0))).T) > np.hypot(*(xy[a] - shapely.get_coordinates(shapely.get_point(g, -1))).T)
        full = [shapely.linestrings(np.vstack([xy[i], shapely.get_coordinates(s)[::-1] if r else shapely.get_coordinates(s), xy[j]])) for i, j, s, r in zip(a, bb, g, flip)]
        L = shapely.length(full)
        there = K["barrier"].isin(ON_GROUND).to_numpy() | (K["path_there"].to_numpy(bool) & (K["barrier"] != "beside a busy street").to_numpy())
        G = pd.concat([G, gpd.GeoDataFrame({"edge_id": -1, "kind": LINK, "a": a, "b": bb, "len": L, "now": np.where(there, 1.2 * L, np.inf), "then": L * PATH_F, "price": np.where(K["class"] == "D", K["cost_high"], K["cost_central"]).astype(float),
                                            "name": "", "big": False, "highway": "link", "link_id": K["link_id"].to_numpy(), "cls": K["class"].to_numpy(), "barrier": K["barrier"].to_numpy(), "austin": True},
                                           geometry=full, crs=e.crs)], ignore_index=True)
    G = gpd.GeoDataFrame(G.reset_index(drop=True), geometry="geometry", crs=e.crs)
    # a gap of up to 60 m with calm streets at both ends is a nuisance (walk it, or use the crosswalk), not a busy road
    calm_end = np.zeros(len(xy), bool)
    ok_ = G["kind"].isin([QUIET, PATH, LANE]).to_numpy()
    calm_end[G["a"].to_numpy()[ok_]] = calm_end[G["b"].to_numpy()[ok_]] = True
    tiny = (G["kind"] == BUSY).to_numpy() & (G["len"] <= 60).to_numpy() & calm_end[G["a"]] & calm_end[G["b"]]
    G.loc[tiny, "now"] = GAP_NOW * G.loc[tiny, "len"]
    zf = cfg.project_root / "data/raw/greenways/spot_elevations_2003.parquet" if hasattr(cfg, "project_root") else Path("data/raw/greenways/spot_elevations_2003.parquet")
    z = elevation(xy, e.crs, zf) if zf.exists() else np.full(len(xy), np.nan)
    G["rise"] = np.nan_to_num(z[G["b"]] - z[G["a"]])
    G["hill"] = hill_factor(G["rise"] / np.maximum(G["len"], 60.0))
    G["now"], G["then"] = G["now"] * G["hill"], G["then"] * G["hill"]

    # ends: big streets get one end per side, so a rider who joins on one side has to cross to leave on the other
    m = len(G)
    ga, gb = _heading(G.geometry.to_numpy(), False), _heading(G.geometry.to_numpy(), True)
    legs = leg[leg["big"]].sort_values(["node", "ang"])
    nw = np.bincount(legs["node"], minlength=len(nodes))
    lp = np.concatenate([[0], np.cumsum(nw)])
    la = legs["ang"].to_numpy()

    def wedge(node, ang):
        out_ = np.zeros(len(node), int)
        for i, (n, x) in enumerate(zip(node, ang)):
            if nw[n] >= 2:
                out_[i] = np.searchsorted(la[lp[n]:lp[n + 1]], x % (2 * np.pi), side="right") % nw[n]
        return out_

    two = G["big"].to_numpy() & np.isin(G["kind"], [BUSY, LANE])
    side = np.concatenate([np.zeros(m, int), np.ones(two.sum(), int)])
    base = np.concatenate([np.arange(m), np.flatnonzero(two)])            # copy -> piece
    eps = np.where(two[base], np.where(side == 0, 1e-3, -1e-3), 0.0)
    wa, wb = wedge(G["a"].to_numpy()[base], ga[base] + eps), wedge(G["b"].to_numpy()[base], gb[base] - eps)
    M = len(base)
    minor = ~np.isin(G["highway"], ["tertiary", "secondary", "primary", "trunk"])[base]
    end = pd.DataFrame({"node": np.concatenate([G["a"].to_numpy()[base], G["b"].to_numpy()[base]]), "sin": np.concatenate([2 * np.arange(M) + 1, 2 * np.arange(M)]),
                        "sout": np.concatenate([2 * np.arange(M), 2 * np.arange(M) + 1]), "ang": np.concatenate([ga[base], gb[base]]), "w": np.concatenate([wa, wb]),
                        "minor": np.tile(minor, 2), "piece": np.tile(base, 2)}).sort_values("node", kind="stable")
    np_ = np.concatenate([[0], np.cumsum(np.bincount(end["node"], minlength=len(nodes)))]).astype(np.int64)
    A = [np_, end["sin"].to_numpy(np.int64), end["sout"].to_numpy(np.int64), end["ang"].to_numpy(), end["w"].to_numpy(np.int64), end["minor"].to_numpy(), nw, cross_of, ok, end["piece"].to_numpy(np.int64)]
    ptr = np.zeros(2 * M + 1, np.int64)
    _moves(*A, True, np.empty(0, np.int64), np.empty(0), np.empty(0, np.int64), ptr)
    ptr = np.cumsum(ptr)
    to, turn, cross = np.empty(ptr[-1], np.int64), np.empty(ptr[-1]), np.empty(ptr[-1], np.int64)
    _moves(*A, False, to, turn, cross, ptr[:-1].copy())
    ep = np.full(int(e["edge_id"].max()) + 1, -1)
    ep[G["edge_id"].to_numpy()[G["edge_id"] >= 0]] = np.flatnonzero(G["edge_id"] >= 0)
    net = Net(piece=G, node_xy=xy, indptr=ptr, arc_to=to, arc_turn=turn, arc_cross=cross, out_ptr=np_, out_state=end["sout"].to_numpy(np.int64), cross=X, edge_piece=ep)
    net.cache["copy_piece"] = base.astype(np.int64)
    f.write_bytes(pickle.dumps(net, protocol=5))
    return net


if __name__ == "__main__":
    from atx_bike.greenways.network import build as _build      # so the cached class belongs to this module, not to __main__

    n = _build(force=True)
    g = n.piece
    print(g.assign(kind=np.array(KINDS)[g["kind"]], mi=g["len"] / MILE, musd=g["price"] / 1e6)[g["austin"]].groupby("kind")[["mi", "musd"]].sum().round(0))
    print(len(n.arc_to), "moves;", len(n.cross), "possible crossings")
