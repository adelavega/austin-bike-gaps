"""Neighborhood Bikeway & Greenway Spine Discovery (Vancouver-Style Quiet-Street Network).

Identifies continuous, multi-mile (0.65–6+ mi) low-volume, low-stress Neighborhood Bikeway
corridors across Austin using ONLY existing public calm streets and existing public trails
(zero speculative off-street shortcuts).

Method:
  1. Build a turn-penalized, arterial-avoidant Calm-Street Graph:
     - Favors quiet residential/local streets (<=30 mph, <=2 lanes, flat grade) and existing
       neighborhood bikeways / car-free greenbelt trails.
     - Heavily penalizes riding ALONG major corridors (Level 3–4 arterials, even those with
       roadside shared-use paths) so routing explicitly seeks pleasant parallel backstreets.
     - Allows perpendicular arterial crossings (low cost at existing signals/PHBs, moderate
       cost at unsignalized crossings) and charges a +55 m turn penalty to keep routes straight.
  2. Route two balanced 1–6 mi trip demand streams across Austin:
     - Stream A: Census 2024 LEHD LODES8 1.0–6.0 mi real commute pairs.
     - Stream B: Gravity-modeled 1.0–5.0 mi everyday trips from populated Austin blocks to
       schools, parks, groceries, transit hubs, and major civic/employment destinations.
  3. Extract clean, non-overlapping continuous on-street Greenway Spines (>=0.65 mi) by tracing
     aligned calm streets across arterial crossings (bridging <=130 m crossings/offset jogs).
  4. Audit every discovered greenway against:
     - City of Austin Bike Plan / AAA coverage (Off the Map vs Partial Plan vs Planned vs Built).
     - Exact parallel Level 3–4 major corridors relieved (speed, lanes, Vision Zero crashes).
     - Exact arterial crossing inventory (already signalized vs unsignalized crossings needed).
     - Schools, parks, frequent transit stops, and existing trails/AAA corridors connected.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import linemerge

from atx_bike.config import StudyConfig


def _edge_bearing_deg(geom) -> float:
    coords = list(geom.coords)
    dx = coords[-1][0] - coords[0][0]
    dy = coords[-1][1] - coords[0][1]
    return math.degrees(math.atan2(dy, dx)) % 180.0


def _angle_diff_undirected(a1: float, a2: float) -> float:
    d = abs(a1 - a2) % 180.0
    return min(d, 180.0 - d)


def _orientation_bucket(ang_deg: float) -> int:
    return int(((ang_deg + 22.5) % 180.0) // 45.0)


def _direction_label(ang_deg: float) -> str:
    if ang_deg < 22.5 or ang_deg >= 157.5:
        return "East–West"
    if 67.5 <= ang_deg < 112.5:
        return "North–South"
    if 22.5 <= ang_deg < 67.5:
        return "NE–SW"
    return "NW–SE"


def _pct_rank(arr: np.ndarray) -> np.ndarray:
    s = pd.Series(arr, dtype=float)
    if s.nunique(dropna=True) <= 1:
        return np.full(len(arr), 50.0)
    return (s.rank(pct=True, method="average").fillna(0.0).to_numpy()) * 100.0


def _clean_street_name(name: str | None) -> str:
    if not name or not isinstance(name, str):
        return ""
    s = name.strip()
    if s.lower() in {"", "nan", "none", "unnamed", "service road"}:
        return ""
    return s


def _build_everyday_od(
    cfg: StudyConfig,
    target_crs,
    calm_nodes: np.ndarray,
    calm_xy: np.ndarray,
    node_hub: dict[int, int],
) -> pd.DataFrame:
    """Build 1.0–5.0 mi everyday non-work OD pairs (residential blocks -> schools/parks/transit/groceries)."""
    blocks = gpd.read_parquet(cfg.raw_dir / "census/census_blocks_2020_austin.parquet").to_crs(target_crs)
    dests = gpd.read_parquet(cfg.processed_dir / "austin_destinations.parquet").to_crs(target_crs)
    calm_tree = cKDTree(calm_xy)

    # Aggregate populated blocks onto 700m cells for fast balanced citywide coverage
    pop_col = "POP20" if "POP20" in blocks.columns else ("pop20" if "pop20" in blocks.columns else None)
    if pop_col is None:
        for c in blocks.columns:
            if "pop" in c.lower():
                pop_col = c
                break
    b_pts = blocks.geometry.centroid
    b_df = pd.DataFrame({
        "x": b_pts.x.to_numpy(),
        "y": b_pts.y.to_numpy(),
        "pop": pd.to_numeric(blocks[pop_col], errors="coerce").fillna(0.0).to_numpy() if pop_col else np.ones(len(blocks)),
    })
    b_df = b_df[b_df["pop"] > 0].copy()
    b_df["cx"] = (b_df["x"] // 700.0).astype(int)
    b_df["cy"] = (b_df["y"] // 700.0).astype(int)
    orig_cells = b_df.groupby(["cx", "cy"], as_index=False).agg(
        pop=("pop", "sum"),
        x=("x", "mean"),
        y=("y", "mean"),
    )
    orig_cells = orig_cells[orig_cells["pop"] >= 50].copy()
    do, io = calm_tree.query(orig_cells[["x", "y"]].to_numpy(), workers=-1)
    ok_o = do <= 450.0
    orig_cells = orig_cells[ok_o].copy()
    orig_cells["state"] = [node_hub[int(calm_nodes[i])] for i in io[ok_o]]

    # Aggregate destinations onto 700m cells
    d_pts = dests.geometry.centroid
    d_df = pd.DataFrame({
        "x": d_pts.x.to_numpy(),
        "y": d_pts.y.to_numpy(),
        "w": pd.to_numeric(dests["weight"], errors="coerce").fillna(1.0).to_numpy() if "weight" in dests.columns else np.ones(len(dests)),
    })
    d_df["cx"] = (d_df["x"] // 700.0).astype(int)
    d_df["cy"] = (d_df["y"] // 700.0).astype(int)
    dest_cells = d_df.groupby(["cx", "cy"], as_index=False).agg(
        w=("w", "sum"),
        x=("x", "mean"),
        y=("y", "mean"),
    )
    dd, id_ = calm_tree.query(dest_cells[["x", "y"]].to_numpy(), workers=-1)
    ok_d = dd <= 450.0
    dest_cells = dest_cells[ok_d].copy()
    dest_cells["state"] = [node_hub[int(calm_nodes[i])] for i in id_[ok_d]]

    # Gravity pairs in 1,600 m – 8,047 m (1.0 – 5.0 mi)
    ox = orig_cells["x"].to_numpy()
    oy = orig_cells["y"].to_numpy()
    op = orig_cells["pop"].to_numpy()
    os_ = orig_cells["state"].to_numpy()

    dx = dest_cells["x"].to_numpy()
    dy = dest_cells["y"].to_numpy()
    dw = dest_cells["w"].to_numpy()
    ds_ = dest_cells["state"].to_numpy()

    d_tree = cKDTree(np.column_stack([dx, dy]))
    pairs_h, pairs_w, pairs_val = [], [], []
    # For each origin cell, connect to top 18 gravity-weighted destination cells within 1.0–5.0 mi
    neighs = d_tree.query_ball_point(np.column_stack([ox, oy]), r=8047.0, workers=-1)
    for i, js in enumerate(neighs):
        if not js:
            continue
        js_arr = np.array(js, dtype=np.int64)
        dist = np.hypot(dx[js_arr] - ox[i], dy[js_arr] - oy[i])
        mask = (dist >= 1600.0) & (ds_[js_arr] != os_[i])
        if not mask.any():
            continue
        js_arr = js_arr[mask]
        dist = dist[mask]
        # Gravity decay exp(-d / 3500)
        grav = dw[js_arr] * np.exp(-dist / 3500.0)
        if len(grav) > 18:
            top_k = np.argpartition(grav, -18)[-18:]
            js_arr = js_arr[top_k]
            grav = grav[top_k]
        # Normalize destination shares per origin so trips ~ sqrt(pop) * share (prevents extreme downtown domination)
        grav_norm = grav / max(1e-9, grav.sum())
        trip_budget = math.sqrt(float(op[i])) * 4.0
        for j_idx, g_share in zip(js_arr, grav_norm):
            pairs_h.append(int(os_[i]))
            pairs_w.append(int(ds_[j_idx]))
            pairs_val.append(trip_budget * float(g_share))

    od_ev = pd.DataFrame({"h_state": pairs_h, "w_state": pairs_w, "weight": pairs_val})
    return od_ev.groupby(["h_state", "w_state"], as_index=False)["weight"].sum()


def run_neighborhood_bikeway_discovery(
    cfg: StudyConfig,
    *,
    min_corridor_miles: float = 0.65,
    max_corridors: int = 120,
) -> dict[str, Path]:
    """Discover, trace, audit, and score continuous multi-mile Austin Neighborhood Bikeways."""
    t0 = time.time()
    out_dir = cfg.outputs_dir / "bikeways"
    out_dir.mkdir(parents=True, exist_ok=True)

    print("[Bikeways] Loading street network, signals, destinations, and plan layers...")
    edges = gpd.read_parquet(cfg.outputs_dir / "missing_links/austin_master_scored_edges.parquet")
    nodes = gpd.read_parquet(cfg.processed_dir / "austin_network_nodes.parquet")
    signals = gpd.read_parquet(cfg.raw_dir / "coa/signals.parquet").to_crs(edges.crs)
    prop_hex = gpd.read_parquet(cfg.outputs_dir / "propensity_variant/neighborhood_cycling_propensity.parquet").to_crs(edges.crs)
    dests = gpd.read_parquet(cfg.processed_dir / "austin_destinations.parquet").to_crs(edges.crs)
    schools = gpd.read_parquet(cfg.raw_dir / "coa/schools.parquet").to_crs(edges.crs)
    parks = gpd.read_parquet(cfg.raw_dir / "coa/parks.parquet").to_crs(edges.crs)
    stops = gpd.read_parquet(cfg.raw_dir / "transit/capmetro_stops_freq.parquet").to_crs(edges.crs)
    asmp_plan = gpd.read_parquet(cfg.raw_dir / "coa/asmp_bike_plan_2023.parquet").to_crs(edges.crs)

    in_atx = edges["in_austin_fp"].fillna(False).to_numpy()
    n_edges = len(edges)
    n_nodes = len(nodes)

    # Node dense indexing & signalized detection
    nid_to_idx = {int(nid): i for i, nid in enumerate(nodes["node_id"].to_numpy())}
    u_arr = np.array([nid_to_idx.get(int(x), -1) for x in edges["u"].to_numpy()], dtype=np.int64)
    v_arr = np.array([nid_to_idx.get(int(x), -1) for x in edges["v"].to_numpy()], dtype=np.int64)
    valid_uv = (u_arr >= 0) & (v_arr >= 0) & (u_arr != v_arr)

    node_xy = np.column_stack([nodes.geometry.x.to_numpy(), nodes.geometry.y.to_numpy()])
    sig_pts = signals.geometry.centroid
    sig_tree = cKDTree(np.column_stack([sig_pts.x.to_numpy(), sig_pts.y.to_numpy()]))
    d_sig, _ = sig_tree.query(node_xy, k=1)
    is_sig = nodes["is_signalized"].fillna(False).to_numpy() | (d_sig <= 32.0)

    # Classify edges into Greenway Routing Tiers
    hw = edges["highway"].fillna("").astype(str).to_numpy()
    lvl = edges["asmp_street_level"].fillna(-1).to_numpy()
    spd = edges["effective_speed_mph"].fillna(25.0).to_numpy()
    lanes = edges["effective_lanes"].fillna(2.0).to_numpy()
    fac_ex = edges["facility_existing"].fillna("none").astype(str).to_numpy()
    fac_pl = edges["facility_planned"].fillna("none").astype(str).to_numpy()
    is_planned_aaa = edges["is_planned_aaa"].fillna(False).to_numpy()
    is_hin = edges["is_hin_combined"].fillna(False).to_numpy()
    slope = edges["ctn_slope"].fillna(1.0).to_numpy()
    length_m = np.maximum(1.0, edges["length_m"].fillna(10.0).to_numpy())
    has_trail_name = edges["trail_urban_trail_name"].notna().to_numpy()
    names = np.array([_clean_street_name(x) for x in edges["name"].to_numpy()], dtype=object)
    trail_names = np.array([_clean_street_name(x) for x in edges["trail_urban_trail_name"].to_numpy()], dtype=object)
    crashes = edges["vz_crashes"].fillna(0.0).to_numpy()
    ksi = edges["vz_total_ksi"].fillna(0.0).to_numpy()
    zero_veh = edges["zero_veh_share"].fillna(0.0).to_numpy()
    dist_arr = edges["council_district"].fillna(0).astype(int).to_numpy()

    tier = np.zeros(n_edges, dtype=np.int8)
    is_freeway = np.isin(hw, ["motorway", "motorway_link", "trunk", "trunk_link"]) | (lvl == 5)
    is_service_or_foot = np.isin(hw, ["service", "footway", "steps", "track", "pedestrian", "bridleway", "corridor"]) & (~has_trail_name) & (fac_ex != "separated")
    is_offstreet_trail = (
        (np.isin(hw, ["cycleway", "path"]) | has_trail_name)
        & (~np.isin(lvl, [3, 4, 5]))
        & (~is_freeway)
    )
    is_arterial = (
        (~is_freeway)
        & (~is_offstreet_trail)
        & (
            np.isin(lvl, [3, 4])
            | np.isin(hw, ["primary", "primary_link", "secondary", "secondary_link"])
            | (spd >= 35.0)
            | (lanes >= 4.0)
            | is_hin
        )
    )
    is_local_calm = (
        (~is_freeway)
        & (~is_service_or_foot)
        & (~is_offstreet_trail)
        & (~is_arterial)
        & (np.isin(hw, ["residential", "living_street", "unclassified"]) | (lvl == 1) | (fac_ex == "neighborhood_bikeway"))
    )
    is_collector_quiet = (
        (~is_freeway)
        & (~is_service_or_foot)
        & (~is_offstreet_trail)
        & (~is_arterial)
        & (~is_local_calm)
        & (np.isin(hw, ["tertiary", "tertiary_link"]) | (lvl == 2))
    )

    tier[is_arterial] = 4
    tier[is_collector_quiet] = 3
    tier[is_offstreet_trail] = 2
    tier[is_local_calm] = 1
    tier[~valid_uv] = 0

    # Arterial nodes & names of arterials touching each node
    is_art_node = np.zeros(n_nodes, dtype=bool)
    node_art_names: dict[int, set[str]] = defaultdict(set)
    for eid in np.where(tier == 4)[0]:
        u, v = int(u_arr[eid]), int(v_arr[eid])
        is_art_node[u] = True
        is_art_node[v] = True
        nm = names[eid]
        if nm:
            node_art_names[u].add(nm)
            node_art_names[v].add(nm)

    geoms = edges.geometry.to_numpy()
    bearings = np.array([_edge_bearing_deg(g) for g in geoms], dtype=np.float32)
    buckets = np.array([_orientation_bucket(a) for a in bearings], dtype=np.int8)

    slope_mult = np.where(slope >= 4, 1.55, np.where(slope == 3, 1.25, 1.0))
    nb_bonus = np.where(fac_ex == "neighborhood_bikeway", 0.92, 1.0)
    edge_cost = np.full(n_edges, np.inf, dtype=np.float64)
    edge_cost[tier == 1] = length_m[tier == 1] * 1.00 * slope_mult[tier == 1] * nb_bonus[tier == 1]
    edge_cost[tier == 2] = length_m[tier == 2] * 0.95 * slope_mult[tier == 2]
    edge_cost[tier == 3] = length_m[tier == 3] * 1.25 * slope_mult[tier == 3] * nb_bonus[tier == 3]
    edge_cost[tier == 4] = length_m[tier == 4] * 5.50 + 120.0

    # --- 1. Build Turn-Penalized Calm-Street Graph ---
    active_e = np.where(tier > 0)[0]
    used_states: dict[tuple[int, int], int] = {}

    def get_state(n: int, b: int) -> int:
        k = (n, b)
        sid = used_states.get(k)
        if sid is None:
            sid = len(used_states)
            used_states[k] = sid
        return sid

    rows, cols, vals = [], [], []
    state_pair_to_eid: dict[tuple[int, int], int] = {}
    node_buckets: dict[int, set[int]] = defaultdict(set)

    for eid in active_e:
        u, v = int(u_arr[eid]), int(v_arr[eid])
        b = int(buckets[eid])
        su = get_state(u, b)
        sv = get_state(v, b)
        node_buckets[u].add(b)
        node_buckets[v].add(b)
        cross_u = (35.0 if is_sig[u] else 240.0) * 0.5 if (tier[eid] in (1, 2, 3) and is_art_node[u]) else 0.0
        cross_v = (35.0 if is_sig[v] else 240.0) * 0.5 if (tier[eid] in (1, 2, 3) and is_art_node[v]) else 0.0
        w = float(edge_cost[eid]) + cross_u + cross_v
        rows.extend([su, sv])
        cols.extend([sv, su])
        vals.extend([w, w])
        key = (su, sv) if su < sv else (sv, su)
        if key not in state_pair_to_eid:
            state_pair_to_eid[key] = int(eid)

    node_hub: dict[int, int] = {}
    for n, bs in node_buckets.items():
        blist = sorted(bs)
        for i in range(len(blist)):
            si = used_states[(n, blist[i])]
            for j in range(i + 1, len(blist)):
                sj = used_states[(n, blist[j])]
                t_cost = 55.0 + (20.0 if is_art_node[n] and not is_sig[n] else 0.0)
                rows.extend([si, sj])
                cols.extend([sj, si])
                vals.extend([t_cost, t_cost])
        if not is_art_node[n]:
            sh = get_state(n, 4)
            node_hub[n] = sh
            for b in blist:
                sb = used_states[(n, b)]
                rows.extend([sh, sb])
                cols.extend([sb, sh])
                vals.extend([1.0, 1.0])

    n_states = len(used_states)
    mat = csr_matrix((vals, (rows, cols)), shape=(n_states, n_states))
    print(f"[Bikeways] Turn-penalized graph built: {n_states:,} states, {len(vals)//2:,} undirected links [{time.time()-t0:.1f}s]")

    # --- 2. Build Balanced Cross-City OD Demand (LODES 1–6 mi + Everyday 1–5 mi) ---
    calm_nodes = np.array(sorted(node_hub.keys()), dtype=np.int64)
    calm_xy = node_xy[calm_nodes]
    calm_tree = cKDTree(calm_xy)

    lodes = pd.read_parquet(cfg.processed_dir / "lodes_short_od_austin.parquet")
    lodes = lodes[(lodes["euclid_m"] >= 1600.0) & (lodes["euclid_m"] <= 9656.0)].copy()
    cell = 650.0
    lodes["hc"] = (lodes["h_x"] // cell).astype(int).astype(str) + "_" + (lodes["h_y"] // cell).astype(int).astype(str)
    lodes["wc"] = (lodes["w_x"] // cell).astype(int).astype(str) + "_" + (lodes["w_y"] // cell).astype(int).astype(str)
    od_l = lodes.groupby(["hc", "wc"], as_index=False).agg(
        weight=("total_jobs", "sum"),
        hx=("h_x", "mean"), hy=("h_y", "mean"),
        wx=("w_x", "mean"), wy=("w_y", "mean"),
    )
    dh, ih = calm_tree.query(od_l[["hx", "hy"]].to_numpy(), workers=-1)
    dw, iw = calm_tree.query(od_l[["wx", "wy"]].to_numpy(), workers=-1)
    keep = (dh <= 450.0) & (dw <= 450.0) & (ih != iw)
    od_l = od_l[keep].copy()
    od_l["h_state"] = [node_hub[int(calm_nodes[i])] for i in ih[keep]]
    od_l["w_state"] = [node_hub[int(calm_nodes[i])] for i in iw[keep]]
    od_l = od_l.groupby(["h_state", "w_state"], as_index=False)["weight"].sum()

    od_ev = _build_everyday_od(cfg, edges.crs, calm_nodes, calm_xy, node_hub)
    print(f"[Bikeways] Everyday 1–5 mi OD pairs: {len(od_ev):,} | LODES 1–6 mi OD pairs: {len(od_l):,}")
    # Balance Stream A (commutes) & Stream B (everyday) equally!
    od_l["weight"] = od_l["weight"] * (100000.0 / max(1.0, od_l["weight"].sum()))
    od_ev["weight"] = od_ev["weight"] * (100000.0 / max(1.0, od_ev["weight"].sum()))
    od_all = pd.concat([od_l, od_ev], ignore_index=True).groupby(["h_state", "w_state"], as_index=False)["weight"].sum()
    print(f"[Bikeways] Routing {len(od_all):,} balanced 1–6 mi OD pairs (Commute + Everyday)...")

    src_s = od_all["h_state"].to_numpy()
    tgt_s = od_all["w_state"].to_numpy()
    w_arr = od_all["weight"].to_numpy(dtype=np.float64)
    if len(np.unique(tgt_s)) < len(np.unique(src_s)):
        src_s, tgt_s = tgt_s, src_s

    by_src: dict[int, list[int]] = defaultdict(list)
    for i, s in enumerate(src_s):
        by_src[int(s)].append(i)
    unique_srcs = list(by_src.keys())

    edge_flow = np.zeros(n_edges, dtype=np.float64)
    for start in range(0, len(unique_srcs), 64):
        chunk = unique_srcs[start : start + 64]
        d_mat, pred_mat = dijkstra(mat, directed=False, indices=chunk, limit=18000.0, return_predecessors=True)
        for ri, src in enumerate(chunk):
            preds = pred_mat[ri]
            d_row = d_mat[ri]
            for r_idx in by_src[src]:
                tgt = int(tgt_s[r_idx])
                if not np.isfinite(d_row[tgt]):
                    continue
                w = float(w_arr[r_idx])
                cur = tgt
                while cur != src and cur >= 0:
                    prev = int(preds[cur])
                    if prev < 0:
                        break
                    key = (prev, cur) if prev < cur else (cur, prev)
                    eid = state_pair_to_eid.get(key)
                    if eid is not None:
                        edge_flow[eid] += w
                    cur = prev

    print(f"[Bikeways] Routed all OD flows in {time.time()-t0:.1f}s!")

    # --- 3. Extract Clean, Non-Overlapping Multi-Mile On-Street Greenway Spines ---
    # On-street greenway candidate edges = Tier 1 (calm local) + calm Tier 3 (quiet 2-lane collector NOT already separated roadside corridor!)
    is_onstreet_calm = (
        in_atx
        & (
            (tier == 1)
            | ((tier == 3) & (fac_ex != "separated") & (lanes <= 2.0) & (spd <= 30.0))
        )
    )
    # Also allow short <=130m bridge/crossing links (including arterial offset jogs or short trail connectors) ONLY during spine chaining
    is_bridge_link = in_atx & (~is_onstreet_calm) & (tier > 0) & (length_m <= 130.0)

    # Build adjacency over candidate + bridge edges
    adj: dict[int, list[int]] = defaultdict(list)
    for eid in np.where(is_onstreet_calm | is_bridge_link)[0]:
        u, v = int(u_arr[eid]), int(v_arr[eid])
        adj[u].append(int(eid))
        adj[v].append(int(eid))

    # Flow threshold for seeding & continuing spines
    calm_flows = edge_flow[is_onstreet_calm & (edge_flow > 0)]
    seed_min_flow = float(np.percentile(calm_flows, 68)) if len(calm_flows) else 10.0
    cont_min_flow = float(np.percentile(calm_flows, 38)) if len(calm_flows) else 2.0
    print(f"[Bikeways] Calm-street flow thresholds: seed>={seed_min_flow:.1f}, cont>={cont_min_flow:.1f}")

    # Spatial index for claiming tiny parallel slivers / duplicate divided streets within 35m
    e_mid_xy = np.column_stack([
        shapely.get_x(shapely.centroid(geoms)),
        shapely.get_y(shapely.centroid(geoms)),
    ])

    claimed = np.zeros(n_edges, dtype=bool)
    seed_candidates = np.where(is_onstreet_calm & (edge_flow >= seed_min_flow))[0]
    seed_order = seed_candidates[np.argsort(-edge_flow[seed_candidates])]

    def _trace_direction(
        start_node: int,
        ref_bearing: float,
        ref_name: str,
        used_local: set[int],
        seed_flow: float,
    ) -> list[int]:
        path_edges: list[int] = []
        cur_node = start_node
        cur_bearing = ref_bearing
        cur_name = ref_name
        visited_nodes = {start_node}
        consec_bridges = 0
        consec_bridge_m = 0.0
        min_step_flow = max(cont_min_flow * 0.75, seed_flow * 0.08)

        for _ in range(220):
            best_eid = -1
            best_score = -1e9
            for eid in adj.get(cur_node, []):
                if claimed[eid] or eid in used_local:
                    continue
                nxt = int(v_arr[eid]) if int(u_arr[eid]) == cur_node else int(u_arr[eid])
                if nxt in visited_nodes:
                    continue

                is_br = bool(is_bridge_link[eid])
                if is_br and (consec_bridges >= 3 or consec_bridge_m + length_m[eid] > 200.0):
                    continue

                ef = float(edge_flow[eid])
                if (not is_br) and ef < min_step_flow:
                    continue

                b_e = float(bearings[eid])
                ang_diff = _angle_diff_undirected(cur_bearing, b_e)
                same_nm = bool(cur_name and names[eid] and names[eid] == cur_name)

                # Strict alignment unless same named curved neighborhood street
                max_ang = 52.0 if same_nm else 38.0
                if is_br:
                    # Allow short arterial crossing / offset jog if a calm continuation exists within 1-2 hops
                    has_calm_after = False
                    for e2 in adj.get(nxt, []):
                        if e2 == eid or claimed[e2] or e2 in used_local:
                            continue
                        if is_onstreet_calm[e2] and edge_flow[e2] >= min_step_flow:
                            if _angle_diff_undirected(cur_bearing, float(bearings[e2])) <= 45.0:
                                has_calm_after = True
                                break
                        elif is_bridge_link[e2] and consec_bridge_m + length_m[eid] + length_m[e2] <= 200.0:
                            nxt2 = int(v_arr[e2]) if int(u_arr[e2]) == nxt else int(u_arr[e2])
                            for e3 in adj.get(nxt2, []):
                                if e3 in (eid, e2) or claimed[e3] or e3 in used_local:
                                    continue
                                if is_onstreet_calm[e3] and edge_flow[e3] >= min_step_flow:
                                    if _angle_diff_undirected(cur_bearing, float(bearings[e3])) <= 45.0:
                                        has_calm_after = True
                                        break
                        if has_calm_after:
                            break
                    if not has_calm_after:
                        continue
                    sc = ef * 0.35 - length_m[eid] * 1.2
                else:
                    if ang_diff > max_ang:
                        continue
                    align_mult = math.cos(math.radians(ang_diff)) ** 2
                    name_mult = 1.65 if same_nm else 1.0
                    tier_mult = 1.15 if tier[eid] == 1 else 0.85
                    sc = (ef + 5.0) * align_mult * name_mult * tier_mult

                if sc > best_score:
                    best_score = sc
                    best_eid = eid

            if best_eid < 0:
                break

            nxt = int(v_arr[best_eid]) if int(u_arr[best_eid]) == cur_node else int(u_arr[best_eid])
            path_edges.append(best_eid)
            used_local.add(best_eid)
            visited_nodes.add(nxt)
            if is_bridge_link[best_eid]:
                consec_bridges += 1
                consec_bridge_m += float(length_m[best_eid])
            else:
                consec_bridges = 0
                consec_bridge_m = 0.0
                b_new = float(bearings[best_eid])
                if _angle_diff_undirected(cur_bearing, b_new) <= 45.0:
                    cur_bearing = b_new
                if names[best_eid]:
                    cur_name = names[best_eid]
            cur_node = nxt

        # Trim any trailing bridge links
        while path_edges and is_bridge_link[path_edges[-1]]:
            path_edges.pop()
        return path_edges

    raw_corridors: list[list[int]] = []
    for seed_eid in seed_order:
        if claimed[seed_eid]:
            continue
        used_local = {int(seed_eid)}
        b0 = float(bearings[seed_eid])
        nm0 = names[seed_eid]
        sf = float(edge_flow[seed_eid])

        fwd = _trace_direction(int(v_arr[seed_eid]), b0, nm0, used_local, sf)
        bwd = _trace_direction(int(u_arr[seed_eid]), b0, nm0, used_local, sf)
        chain = list(reversed(bwd)) + [int(seed_eid)] + fwd

        tot_len_m = float(length_m[chain].sum())
        if tot_len_m < min_corridor_miles * 1609.344:
            continue

        calm_len_m = float(length_m[[e for e in chain if is_onstreet_calm[e]]].sum())
        if calm_len_m / tot_len_m < 0.72:
            continue

        # Check overall directness (avoid winding loops)
        pts_u = node_xy[u_arr[chain[0]]]
        pts_v = node_xy[v_arr[chain[-1]]]
        # Better: compute max pairwise span across chain nodes
        chain_nodes = list({int(u_arr[e]) for e in chain} | {int(v_arr[e]) for e in chain})
        cxy = node_xy[chain_nodes]
        span_m = float(math.hypot(cxy[:, 0].max() - cxy[:, 0].min(), cxy[:, 1].max() - cxy[:, 1].min()))
        if span_m < min_corridor_miles * 1609.344 * 0.65:
            continue

        for e in chain:
            claimed[e] = True
        raw_corridors.append(chain)
        if len(raw_corridors) >= max_corridors * 2:
            break

    print(f"[Bikeways] Extracted {len(raw_corridors)} continuous >= {min_corridor_miles:.2f} mi candidate greenway spines!")

    # --- 4. Spatial Audit Context (Parallel Arterials, Plan Coverage, Destinations, Propensity) ---
    is_major_corridor = (
        in_atx
        & (np.isin(lvl, [3, 4]) | np.isin(hw, ["primary", "secondary"]))
        & (~np.isin(hw, ["motorway", "motorway_link", "trunk", "trunk_link", "cycleway", "path", "footway"]))
        & (~has_trail_name)
    )
    art_eids = np.where(is_major_corridor)[0]
    art_geoms = geoms[art_eids]
    art_tree = shapely.STRtree(art_geoms)

    # Plan coverage: check exact proximity to ASMP Bike Plan 2023 & existing facilities
    plan_nb = asmp_plan[asmp_plan["FacilityType"].fillna("").str.contains("Neighborhood Bikeway", case=False, na=False)]
    plan_all_geom = shapely.STRtree(asmp_plan.geometry.to_numpy()) if len(asmp_plan) else None

    school_xy = np.column_stack([schools.geometry.centroid.x.to_numpy(), schools.geometry.centroid.y.to_numpy()])
    school_tree = cKDTree(school_xy)
    park_tree = shapely.STRtree(parks.geometry.to_numpy())
    stop_xy = np.column_stack([stops.geometry.x.to_numpy(), stops.geometry.y.to_numpy()])
    stop_tree = cKDTree(stop_xy)

    trail_eids = np.where((tier == 2) & in_atx & (trail_names != ""))[0]
    trail_tree = shapely.STRtree(geoms[trail_eids]) if len(trail_eids) else None

    prop_centroids = prop_hex.geometry.centroid
    prop_tree = cKDTree(np.column_stack([prop_centroids.x.to_numpy(), prop_centroids.y.to_numpy()]))
    prop_scores = pd.to_numeric(prop_hex["area_cycling_propensity"], errors="coerce").fillna(50.0).to_numpy()

    # Build audited corridor records
    records = []
    for idx, chain in enumerate(raw_corridors):
        e_arr = np.array(chain, dtype=np.int64)
        lens = length_m[e_arr]
        tot_m = float(lens.sum())
        tot_mi = tot_m / 1609.344

        # Corridor geometry
        chain_geoms = [geoms[e] for e in e_arr]
        merged = linemerge(chain_geoms)
        geom_out = merged if isinstance(merged, (LineString, MultiLineString)) else MultiLineString(chain_geoms)

        # Ordered top street names (by cumulative length, keeping up to 3 primary street names)
        name_lens: dict[str, float] = defaultdict(float)
        name_first_pos: dict[str, int] = {}
        for pos, e in enumerate(e_arr):
            nm = names[e]
            if nm and is_onstreet_calm[e]:
                name_lens[nm] += float(length_m[e])
                if nm not in name_first_pos:
                    name_first_pos[nm] = pos
        top_names = sorted(name_lens.items(), key=lambda kv: -kv[1])
        primary_names = [nm for nm, lm in top_names if lm >= max(160.0, tot_m * 0.14)][:3]
        if not primary_names and top_names:
            primary_names = [top_names[0][0]]
        primary_names.sort(key=lambda nm: name_first_pos.get(nm, 0))
        corridor_name = " / ".join(primary_names) if primary_names else f"Neighborhood Greenway #{idx+1}"

        # Overall orientation & straightness
        c_nodes = [int(u_arr[e_arr[0]])]
        for e in e_arr:
            c_nodes.append(int(v_arr[e]) if int(u_arr[e]) == c_nodes[-1] else int(u_arr[e]))
        p_start = node_xy[c_nodes[0]]
        p_end = node_xy[c_nodes[-1]]
        overall_bearing = math.degrees(math.atan2(p_end[1] - p_start[1], p_end[0] - p_start[0])) % 180.0
        direction = _direction_label(overall_bearing)
        euclid_span = float(math.hypot(p_end[0] - p_start[0], p_end[1] - p_start[1]))
        directness = min(1.0, euclid_span / max(1.0, tot_m))

        # Endpoint cross-streets for clear limits (e.g. "W 45th St to W Anderson Ln")
        def _endpoint_cross_label(nid: int, avoid_set: set[str]) -> str:
            cands = set()
            for nm in node_art_names.get(nid, set()):
                if nm not in avoid_set:
                    cands.add(nm)
            if not cands:
                for e_adj in adj.get(nid, []):
                    nm = names[e_adj]
                    if nm and nm not in avoid_set:
                        cands.add(nm)
            return sorted(cands)[0] if cands else ""

        start_lbl = _endpoint_cross_label(c_nodes[0], set(primary_names))
        end_lbl = _endpoint_cross_label(c_nodes[-1], set(primary_names))
        limits_str = f"{start_lbl} to {end_lbl}" if (start_lbl and end_lbl and start_lbl != end_lbl) else (start_lbl or end_lbl or "")

        # Calmness & grade profile
        pct_local = 100.0 * float(lens[tier[e_arr] == 1].sum()) / tot_m
        pct_coll = 100.0 * float(lens[tier[e_arr] == 3].sum()) / tot_m
        pct_jog = 100.0 * float(lens[tier[e_arr] == 4].sum()) / tot_m
        avg_spd = float(np.average(spd[e_arr], weights=lens))
        pct_flat = 100.0 * float(lens[slope[e_arr] <= 2.0].sum()) / tot_m
        grade_lbl = "Flat / Gentle" if pct_flat >= 90 else ("Moderate" if pct_flat >= 70 else "Hilly")

        # Arterial crossings along internal nodes of the chain
        sig_cross_arts: set[str] = set()
        unsig_cross_arts: set[str] = set()
        cross_pts_by_art: dict[str, tuple[float, float, int]] = {}
        for nid in c_nodes[1:-1]:
            if is_art_node[nid]:
                art_nms = node_art_names.get(nid, set())
                art_label = sorted(art_nms)[0] if art_nms else f"Arterial@{nid}"
                is_s = 1 if is_sig[nid] else 0
                if is_s:
                    sig_cross_arts.add(art_label)
                else:
                    unsig_cross_arts.add(art_label)
                prev_pt = cross_pts_by_art.get(art_label)
                if prev_pt is None or is_s > prev_pt[2]:
                    cross_pts_by_art[art_label] = (float(node_xy[nid, 0]), float(node_xy[nid, 1]), is_s)
        # Don't double-count an arterial as unsignalized if crossed at a signal right next to it
        unsig_cross_arts -= sig_cross_arts
        n_sig_cross = len(sig_cross_arts)
        n_unsig_cross = len(unsig_cross_arts)
        unsig_list = ", ".join(sorted([x for x in unsig_cross_arts if not x.startswith("Arterial@")])[:5])
        sig_list = ", ".join(sorted([x for x in sig_cross_arts if not x.startswith("Arterial@")])[:5])
        crossing_pts_list = [
            [round(px, 1), round(py, 1), int(ps), ("" if nm.startswith("Arterial@") else nm[:32])]
            for nm, (px, py, ps) in cross_pts_by_art.items()
        ]

        # Plan Coverage Audit (exact edge-length share)
        on_built_nb = (fac_ex[e_arr] == "neighborhood_bikeway") | (fac_ex[e_arr] == "separated")
        on_built_any = (fac_ex[e_arr] != "none")
        on_planned_any = (fac_pl[e_arr] != "none") | is_planned_aaa[e_arr] | on_built_any
        pct_built = 100.0 * float(lens[on_built_any].sum()) / tot_m
        pct_built_nb = 100.0 * float(lens[on_built_nb].sum()) / tot_m
        pct_on_plan = 100.0 * float(lens[on_planned_any].sum()) / tot_m
        pct_off_plan = max(0.0, 100.0 - pct_on_plan)

        if pct_on_plan < 20.0:
            plan_status = "Off the Map (New Discovery)"
        elif pct_built_nb >= 40.0 or pct_built >= 55.0:
            plan_status = "Existing / Active Bikeway"
        elif pct_on_plan < 65.0:
            plan_status = "Partial Plan (Missing Extensions)"
        else:
            plan_status = "Planned / Unfunded Bikeway"

        # Parallel Major Corridor(s) Relieved!
        # Buffer greenway by 750m, exclude edges within 55m (crossings), keep major L3-4 arterials within ±32° of greenway bearing
        buf_outer = geom_out.buffer(750.0)
        cand_art_i = art_tree.query(buf_outer, predicate="intersects")
        own_names = set(primary_names)
        rel_len_by_name: dict[str, float] = defaultdict(float)
        rel_spds, rel_lanes_l, rel_lens_l = [], [], []
        rel_crashes = 0.0
        rel_ksi = 0.0
        for ai in cand_art_i:
            aeid = int(art_eids[ai])
            if _angle_diff_undirected(overall_bearing, float(bearings[aeid])) > 32.0:
                continue
            if geoms[aeid].distance(geom_out) < 55.0:
                continue
            anm = names[aeid]
            if anm and anm not in own_names and "Interstate" not in anm and "Trail" not in anm:
                rel_len_by_name[anm] += float(length_m[aeid])
            rel_spds.append(float(spd[aeid]))
            rel_lanes_l.append(float(lanes[aeid]))
            rel_lens_l.append(float(length_m[aeid]))
            rel_crashes += float(crashes[aeid])
            rel_ksi += float(ksi[aeid])

        top_rel = sorted(rel_len_by_name.items(), key=lambda kv: -kv[1])
        relieved_names = [nm for nm, lm in top_rel if lm >= 250.0][:3]
        relieves_str = ", ".join(relieved_names) if relieved_names else "Nearby Major Arterials"
        par_spd = float(np.average(rel_spds, weights=rel_lens_l)) if rel_lens_l else 35.0
        par_lanes = float(np.average(rel_lanes_l, weights=rel_lens_l)) if rel_lens_l else 4.0

        # Destinations & Trail Hooks within 220m
        buf_220 = geom_out.buffer(220.0)
        # Sample points every 150m along corridor for fast KDTree queries
        n_samp = max(3, int(tot_m // 150.0) + 1)
        samp_pts = np.array([
            [e_mid_xy[e, 0], e_mid_xy[e, 1]] for e in e_arr
        ])
        n_schools = len(set(i for lst in school_tree.query_ball_point(samp_pts, r=300.0) for i in lst))
        n_stops = len(set(i for lst in stop_tree.query_ball_point(samp_pts, r=250.0) for i in lst))
        n_parks = len(park_tree.query(buf_220, predicate="intersects"))
        conn_trails = []
        if trail_tree is not None:
            ti = trail_tree.query(geom_out.buffer(80.0), predicate="intersects")
            tset = sorted({trail_names[trail_eids[k]] for k in ti if trail_names[trail_eids[k]]})
            conn_trails = tset[:3]

        # Demand & Propensity & District
        w_flow = float(np.average(edge_flow[e_arr], weights=lens))
        max_flow = float(edge_flow[e_arr].max())
        eq_zero_veh = float(np.average(zero_veh[e_arr], weights=lens))
        _, p_idx = prop_tree.query(samp_pts, k=1)
        area_prop = float(np.mean(prop_scores[p_idx]))

        d_vals = dist_arr[e_arr]
        d_vals = d_vals[d_vals > 0]
        district = int(pd.Series(d_vals).mode().iloc[0]) if len(d_vals) else 0

        records.append({
            "bikeway_id": f"GW_{idx+1:03d}",
            "corridor_name": corridor_name,
            "limits": limits_str,
            "direction": direction,
            "council_district": district,
            "plan_status": plan_status,
            "length_mi": round(tot_mi, 2),
            "length_m": int(round(tot_m)),
            "directness": round(directness, 2),
            "pct_local_calm": round(pct_local, 1),
            "pct_collector": round(pct_coll, 1),
            "pct_arterial_jog": round(pct_jog, 1),
            "avg_speed_mph": round(avg_spd, 1),
            "grade_profile": grade_lbl,
            "pct_off_plan": round(pct_off_plan, 1),
            "pct_on_plan": round(pct_on_plan, 1),
            "pct_built": round(pct_built, 1),
            "n_sig_crossings": n_sig_cross,
            "n_unsig_crossings": n_unsig_cross,
            "sig_crossings": sig_list,
            "unsig_crossings": unsig_list,
            "crossing_pts_json": __import__("json").dumps(crossing_pts_list, separators=(",", ":")),
            "relieves_corridors": relieves_str,
            "parallel_arterial_mph": round(par_spd, 1),
            "parallel_arterial_lanes": round(par_lanes, 1),
            "parallel_arterial_crashes": int(round(rel_crashes)),
            "parallel_arterial_ksi": int(round(rel_ksi)),
            "n_schools": int(n_schools),
            "n_parks": int(n_parks),
            "n_transit_stops": int(n_stops),
            "connects_trails": ", ".join(conn_trails),
            "greenway_flow": round(w_flow, 1),
            "max_flow": round(max_flow, 1),
            "zero_veh_share": round(eq_zero_veh, 4),
            "area_cycling_propensity": round(area_prop, 1),
            "geometry": geom_out,
        })

    gdf = gpd.GeoDataFrame(records, crs=edges.crs)

    # Deduplicate near-identical overlapping names/corridors & keep top max_corridors
    # Score on 5 transparent pillars:
    #   30% Calm-Street Trip Demand (log-damped flow so cross-city spines across ALL districts shine)
    #   25% Major Corridor Relief (parallel arterial speed + lanes + crashes/KSI)
    #   20% Continuity & Comfort (length up to 3.5 mi + directness + % calm local street)
    #   15% Destinations & Network Hooks (schools + parks + transit + urban trails)
    #   10% Readiness & Equity (signalized crossing ratio + zero-car share)
    p_demand = _pct_rank(np.log1p(gdf["greenway_flow"].to_numpy()))
    relief_raw = (
        np.log1p(gdf["parallel_arterial_crashes"].to_numpy()) * 0.50
        + np.log1p(gdf["parallel_arterial_ksi"].to_numpy()) * 0.30
        + np.maximum(0.0, gdf["parallel_arterial_mph"].to_numpy() - gdf["avg_speed_mph"].to_numpy()) * 0.20
    )
    p_relief = _pct_rank(relief_raw)
    cont_raw = (
        np.minimum(gdf["length_mi"].to_numpy(), 3.5) / 3.5 * 0.45
        + gdf["directness"].to_numpy() * 0.25
        + (gdf["pct_local_calm"].to_numpy() / 100.0) * 0.30
    )
    p_cont = _pct_rank(cont_raw)
    dest_raw = (
        np.minimum(gdf["n_schools"].to_numpy(), 6) * 2.0
        + np.minimum(gdf["n_parks"].to_numpy(), 6) * 1.5
        + np.log1p(gdf["n_transit_stops"].to_numpy()) * 1.2
        + (gdf["connects_trails"].str.len() > 0).astype(float).to_numpy() * 3.0
    )
    p_dest = _pct_rank(dest_raw)
    tot_cross = gdf["n_sig_crossings"].to_numpy() + gdf["n_unsig_crossings"].to_numpy()
    sig_ratio = np.where(tot_cross > 0, gdf["n_sig_crossings"].to_numpy() / np.maximum(tot_cross, 1), 1.0)
    ready_raw = sig_ratio * 0.45 + _pct_rank(gdf["zero_veh_share"].to_numpy()) / 100.0 * 0.55
    p_ready = _pct_rank(ready_raw)

    gdf["score_demand"] = np.round(p_demand, 1)
    gdf["score_relief"] = np.round(p_relief, 1)
    gdf["score_continuity"] = np.round(p_cont, 1)
    gdf["score_destinations"] = np.round(p_dest, 1)
    gdf["score_readiness_equity"] = np.round(p_ready, 1)

    main_score = 0.30 * p_demand + 0.25 * p_relief + 0.20 * p_cont + 0.15 * p_dest + 0.10 * p_ready
    prop_mult = 0.65 + 0.70 * (gdf["area_cycling_propensity"].to_numpy() / 100.0)
    prop_score = np.minimum(100.0, main_score * prop_mult / 1.15)

    gdf["bikeway_main_score"] = np.round(main_score, 1)
    gdf["bikeway_prop_score"] = np.round(prop_score, 1)

    gdf = gdf.sort_values("bikeway_prop_score", ascending=False).head(max_corridors).reset_index(drop=True)
    gdf["bikeway_id"] = [f"GW_{i+1:03d}" for i in range(len(gdf))]
    gdf["prop_rank"] = np.arange(1, len(gdf) + 1)
    gdf["main_rank"] = gdf["bikeway_main_score"].rank(ascending=False, method="min").astype(int)

    # Save outputs
    pq_out = out_dir / "austin_neighborhood_bikeways.parquet"
    csv_out = out_dir / "austin_neighborhood_bikeways.csv"
    gj_out = cfg.outputs_dir / "public_map/austin_neighborhood_bikeways.geojson"
    gj_out.parent.mkdir(parents=True, exist_ok=True)

    gdf.to_parquet(pq_out, index=False)
    gdf.drop(columns=["geometry"]).to_csv(csv_out, index=False)
    gdf.to_crs("EPSG:4326").to_file(gj_out, driver="GeoJSON")

    print(f"\n[Bikeways] Saved {len(gdf)} Neighborhood Bikeway corridors ({gdf['length_mi'].sum():.1f} total miles) in {time.time()-t0:.1f}s!")
    print("\nBreakdown by Plan Status:")
    print(gdf.groupby("plan_status").agg(count=("bikeway_id", "count"), miles=("length_mi", "sum")).to_string())
    print("\nTOP 25 DISCOVERED NEIGHBORHOOD BIKEWAYS (Area Demand Ranked):")
    cols_show = ["prop_rank", "corridor_name", "council_district", "length_mi", "plan_status", "pct_off_plan", "relieves_corridors", "n_sig_crossings", "n_unsig_crossings", "bikeway_prop_score"]
    print(gdf[cols_show].head(25).to_string(index=False))

    print("\nTOP 20 COMPLETELY OFF-THE-MAP NEW DISCOVERIES (<20% on Bike Plan / AAA):")
    off_map = gdf[gdf["plan_status"] == "Off the Map (New Discovery)"]
    print(off_map[cols_show].head(20).to_string(index=False))

    return {"parquet": pq_out, "csv": csv_out, "geojson": gj_out}


if __name__ == "__main__":
    from atx_bike.config import load_config

    run_neighborhood_bikeway_discovery(load_config())
