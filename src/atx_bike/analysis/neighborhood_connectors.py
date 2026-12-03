"""Low-Stress Neighborhood Connector & Cut-Through Gap Discovery Engine (v2).

Works backward from real high-leverage Austin grid shortcuts like:
  - Belfast Dr / Broadmoor Dr -> E 51st St / Mueller (137 m creek bridge saving 2.1 km bike / 1.3 km car detour,
    avoiding high-stress Berkman Dr & Cameron Rd).

Key methodological innovation:
  - Requires BOTH a huge Built-Today low-stress bike detour (>= 1,000 m saved, >= 4x ratio)
    AND a genuine physical street-grid discontinuity (all-streets car distance >= 600 m and >= 3.5x gap),
    which cleanly eliminates mid-block unsignalized arterial crosswalks (where car distance is 30-90 m)
    and isolates true cul-de-sac cut-throughs, creek/greenbelt bridges, rail crossings, and highway barriers!
"""

from __future__ import annotations

import math
import re
import time
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point

from atx_bike.config import StudyConfig
from atx_bike.analysis.segment_grid_scorer import (
    _build_built_today_low_stress_graph,
    _build_node_cross_streets,
    _short_street,
)


def _pct_rank_pos(series: pd.Series) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce").fillna(0.0)
    pos = s > 0
    out = pd.Series(0.0, index=s.index)
    if pos.any():
        out.loc[pos] = s.loc[pos].rank(pct=True) * 100.0
    return out


def _build_all_streets_graph(all_edges: gpd.GeoDataFrame):
    """Build traversable all-streets graph (excluding motorways) to detect true grid discontinuities."""
    in_fp = all_edges[
        all_edges["in_austin_fp"]
        & (~all_edges["highway"].isin({"motorway", "motorway_link"}))
    ]
    u = in_fp["u"].to_numpy(dtype=np.int64)
    v = in_fp["v"].to_numpy(dtype=np.int64)
    w = in_fp["length_m"].to_numpy(dtype=np.float64).clip(min=1.0)
    nodes = np.unique(np.concatenate([u, v]))
    ui = np.searchsorted(nodes, u)
    vi = np.searchsorted(nodes, v)
    df = pd.DataFrame({"a": np.minimum(ui, vi), "b": np.maximum(ui, vi), "w": w})
    df = df[df["a"] != df["b"]].groupby(["a", "b"], as_index=False)["w"].min()
    a = df["a"].to_numpy(dtype=np.int32)
    b = df["b"].to_numpy(dtype=np.int32)
    wt = df["w"].to_numpy(dtype=np.float64)
    mat = csr_matrix(
        (np.concatenate([wt, wt]), (np.concatenate([a, b]), np.concatenate([b, a]))),
        shape=(len(nodes), len(nodes)),
    )
    node_to_idx = {int(nid): int(i) for i, nid in enumerate(nodes)}
    return mat, node_to_idx


def _pick_distinct_endpoint_labels(
    nid_a: int,
    xy_a: tuple[float, float],
    nid_b: int,
    xy_b: tuple[float, float],
    node_cross: dict[int, list[tuple[int, str]]],
    ne_tree: cKDTree,
    ne_names: list[str],
) -> tuple[str, str]:
    """Return clean, distinct human-readable street/trail names for End A and End B."""

    def _cands(nid: int, xy: tuple[float, float]) -> list[str]:
        out: list[str] = []
        # Prefer local/residential/tertiary/named streets attached directly to node
        for _, nm in reversed(node_cross.get(int(nid), [])):
            if nm and nm not in out:
                out.append(nm)
        # Fallback: nearest named streets within 180m
        dists, idxs = ne_tree.query(xy, k=6, distance_upper_bound=180.0)
        for d, i in zip(np.atleast_1d(dists), np.atleast_1d(idxs)):
            if np.isfinite(d) and int(i) < len(ne_names):
                nm = ne_names[int(i)]
                if nm and nm not in out:
                    out.append(nm)
        return out or ["Trail / Path"]

    ca = _cands(nid_a, xy_a)
    cb = _cands(nid_b, xy_b)
    la = ca[0]
    lb = next((x for x in cb if x != la), None)
    if lb is None:
        # Try second candidate on A
        la2 = next((x for x in ca if x != cb[0]), None)
        if la2 is not None:
            la, lb = la2, cb[0]
        else:
            lb = cb[0]
    return la, lb


def run_neighborhood_connectors(
    cfg: StudyConfig,
    *,
    min_gap_m: float = 20.0,
    max_gap_m: float = 320.0,
    min_detour_saved_m: float = 1000.0,
    min_detour_ratio: float = 4.5,
    min_car_dist_m: float = 600.0,
    min_car_ratio: float = 3.5,
    cluster_radius_m: float = 260.0,
    max_connectors: int = 250,
) -> dict[str, Path]:
    """Discover, classify, and score short low-stress grid connector gaps across Austin."""
    t0 = time.time()
    out_dir = cfg.outputs_dir / "connectors"
    out_dir.mkdir(parents=True, exist_ok=True)
    pub_dir = cfg.outputs_dir / "public_map"
    pub_dir.mkdir(parents=True, exist_ok=True)

    print("\n[Connectors v2] Loading Austin network, barriers, destinations & propensity...")
    all_edges = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet").to_crs(cfg.metric_crs)
    nodes_gdf = gpd.read_parquet(cfg.processed_dir / "austin_network_nodes.parquet").to_crs(cfg.metric_crs)

    graph_bypass, _, _, _, _, bp_tree, bp_valid_dense = _build_built_today_low_stress_graph(all_edges, nodes_gdf, cfg)
    node_cross = _build_node_cross_streets(all_edges)
    mat_car, car_n2i = _build_all_streets_graph(all_edges)

    # Reconstruct bypass node IDs aligned with bp_valid_dense
    in_fp = all_edges[all_edges["in_austin_fp"]].copy()
    sig_set = set(nodes_gdf.loc[nodes_gdf["is_signalized"].fillna(False), "node_id"].astype(np.int64).tolist())
    u_all = in_fp["u"].to_numpy(dtype=np.int64)
    v_all = in_fp["v"].to_numpy(dtype=np.int64)
    len_all = in_fp["length_m"].to_numpy(dtype=np.float64).clip(min=1.0)
    is_ls = (in_fp["lts_built_today"] <= 2).to_numpy()
    touches_sig = np.array([(int(u) in sig_set or int(v) in sig_set) for u, v in zip(u_all, v_all)], dtype=bool)
    is_sig_cross = (~is_ls) & touches_sig & (len_all <= 65.0) & (~in_fp["highway"].isin({"motorway", "motorway_link"}))
    keep_bp = is_ls | is_sig_cross
    bp_nodes = np.unique(np.concatenate([u_all[keep_bp], v_all[keep_bp]]))

    # Keep all substantial low-stress component nodes (>=15 nodes, already enforced by bp_tree!),
    # prioritizing dead-ends (degree==1) & named streets/trails when thinning to 55m cells
    deg_arr = np.diff(graph_bypass.indptr)
    bp_xy = bp_tree.data
    bp_orig_ids = bp_nodes[bp_valid_dense]
    bp_degs = deg_arr[bp_valid_dense]
    has_name = np.array([len(node_cross.get(int(nid), [])) > 0 for nid in bp_orig_ids], dtype=bool)
    in_car = np.array([int(nid) in car_n2i for nid in bp_orig_ids], dtype=bool)

    priority = (
        in_car.astype(np.int32) * 4
        + (bp_degs == 1).astype(np.int32) * 2
        + has_name.astype(np.int32) * 1
    )
    order = np.argsort(-priority, kind="stable")
    cell_x = np.floor(bp_xy[order, 0] / 55.0).astype(np.int64)
    cell_y = np.floor(bp_xy[order, 1] / 55.0).astype(np.int64)
    cell_keys = cell_x * 10_000_000 + cell_y
    _, first_idx = np.unique(cell_keys, return_index=True)
    keep_i = order[first_idx]
    keep_i = keep_i[in_car[keep_i]]

    cand_xy = bp_xy[keep_i]
    cand_dense = bp_valid_dense[keep_i]
    cand_orig = bp_orig_ids[keep_i]
    cand_car = np.array([car_n2i[int(nid)] for nid in cand_orig], dtype=np.int32)
    cand_tree = cKDTree(cand_xy)

    print(f"  [1/6] Thinned {len(bp_xy):,} bypass nodes -> {len(keep_i):,} 55m cells in {time.time()-t0:.1f}s")

    # All candidate pairs within [min_gap_m, max_gap_m]
    raw_pairs = cand_tree.query_pairs(r=max_gap_m, output_type="ndarray")
    gap_m = np.hypot(
        cand_xy[raw_pairs[:, 0], 0] - cand_xy[raw_pairs[:, 1], 0],
        cand_xy[raw_pairs[:, 0], 1] - cand_xy[raw_pairs[:, 1], 1],
    )
    ok_gap = gap_m >= min_gap_m
    raw_pairs = raw_pairs[ok_gap]
    gap_m = gap_m[ok_gap]
    print(f"  [2/6] Filtering {len(raw_pairs):,} close pairs ({min_gap_m:.0f}m-{max_gap_m:.0f}m) by car-network grid discontinuity (d_car >= {min_car_dist_m:.0f}m)...")

    # STEP A: Ultra-fast bounded Dijkstra on ALL-STREETS car graph (limit = 1,400 m!)
    # Immediately drops 90%+ of pairs (including ALL 30-90m unsignalized arterial crosswalks!)
    pairs_by_u: dict[int, list[int]] = defaultdict(list)
    for pidx, (ia, ib) in enumerate(raw_pairs):
        pairs_by_u[int(ia)].append(pidx)
    u_keys = sorted(pairs_by_u.keys())
    u_car_arr = np.array([int(cand_car[k]) for k in u_keys], dtype=np.int32)

    d_car_raw = np.full(len(raw_pairs), np.inf, dtype=np.float64)
    for start in range(0, len(u_keys), 256):
        sub_k = u_keys[start : start + 256]
        sub_c = u_car_arr[start : start + 256]
        dm = dijkstra(mat_car, directed=False, indices=sub_c, limit=1800.0)
        for row_i, uk in enumerate(sub_k):
            pidxs = pairs_by_u[uk]
            d_car_raw[pidxs] = dm[row_i, cand_car[raw_pairs[pidxs, 1]]]

    d_car_cap = np.where(np.isfinite(d_car_raw), d_car_raw, 2000.0)
    grid_disc_mask = (d_car_cap >= min_car_dist_m) & ((d_car_cap / np.maximum(gap_m, 40.0)) >= min_car_ratio)
    grid_pairs = raw_pairs[grid_disc_mask]
    grid_gap = gap_m[grid_disc_mask]
    grid_dcar = d_car_cap[grid_disc_mask]
    print(f"        {len(grid_pairs):,} true physical grid discontinuities survived (in {time.time()-t0:.1f}s) -> measuring low-stress bike detour...")

    # STEP B: Exact Built-Today low-stress bike detour (limit = 4,200 m) ONLY on true grid discontinuities!
    _, bp_comp = connected_components(graph_bypass, directed=False)
    gp_by_u: dict[int, list[int]] = defaultdict(list)
    for pidx, (ia, ib) in enumerate(grid_pairs):
        gp_by_u[int(ia)].append(pidx)
    gu_keys = sorted(gp_by_u.keys())
    gu_dense = np.array([int(cand_dense[k]) for k in gu_keys], dtype=np.int32)

    d_low = np.full(len(grid_pairs), np.inf, dtype=np.float64)
    for start in range(0, len(gu_keys), 256):
        sub_k = gu_keys[start : start + 256]
        sub_d = gu_dense[start : start + 256]
        dm = dijkstra(graph_bypass, directed=False, indices=sub_d, limit=4200.0)
        for row_i, uk in enumerate(sub_k):
            pidxs = gp_by_u[uk]
            d_low[pidxs] = dm[row_i, cand_dense[grid_pairs[pidxs, 1]]]

    d_low_cap = np.where(np.isfinite(d_low), np.minimum(d_low, 4200.0), 4200.0)
    is_disc = ~np.isfinite(d_low)
    saved = d_low_cap - 1.2 * grid_gap
    ratio = d_low_cap / np.maximum(grid_gap, 40.0)
    keep_m = (saved >= min_detour_saved_m) & (ratio >= min_detour_ratio)

    hit_pairs = grid_pairs[keep_m]
    hit_gap = grid_gap[keep_m]
    hit_dcar = grid_dcar[keep_m]
    hit_dlow = d_low_cap[keep_m]
    hit_disc = is_disc[keep_m]
    hit_saved = saved[keep_m]
    hit_ratio = ratio[keep_m]
    hit_diff_comp = bp_comp[cand_dense[hit_pairs[:, 0]]] != bp_comp[cand_dense[hit_pairs[:, 1]]]
    print(f"  [3/6] {len(hit_pairs):,} high-leverage grid shortcut pairs survived in {time.time()-t0:.1f}s")

    # Exclude cross-lake / major open-water bridges (> 35m over lake polygon) using fast STRtree
    lakes = gpd.read_parquet(cfg.raw_dir / "coa" / "lakes.parquet").to_crs(cfg.metric_crs)
    lake_geoms = lakes.geometry.to_numpy()
    lake_tree = shapely.STRtree(lake_geoms)
    lines_arr = np.array([LineString([tuple(cand_xy[ia]), tuple(cand_xy[ib])]) for ia, ib in hit_pairs], dtype=object)

    cross_lake = np.zeros(len(lines_arr), dtype=bool)
    l_pairs = lake_tree.query(lines_arr, predicate="intersects")
    if l_pairs.shape[1] > 0:
        for li, gi in zip(l_pairs[0], l_pairs[1]):
            if not cross_lake[li]:
                if lines_arr[li].intersection(lake_geoms[gi]).length > 35.0:
                    cross_lake[li] = True

    ok_l = ~cross_lake
    hit_pairs, hit_gap, hit_dcar, hit_dlow, hit_disc, hit_saved, hit_ratio, hit_diff_comp = (
        hit_pairs[ok_l], hit_gap[ok_l], hit_dcar[ok_l], hit_dlow[ok_l], hit_disc[ok_l], hit_saved[ok_l], hit_ratio[ok_l], hit_diff_comp[ok_l]
    )
    lines_arr = lines_arr[ok_l]

    # Classify barrier BEFORE clustering using vectorized STRtree (<0.2s!)
    creeks = gpd.read_parquet(cfg.raw_dir / "coa" / "creeks.parquet").to_crs(cfg.metric_crs)
    rails = gpd.read_parquet(cfg.raw_dir / "coa" / "railroads.parquet").to_crs(cfg.metric_crs)
    freeways = in_fp[in_fp["highway"].isin({"motorway", "motorway_link", "trunk", "trunk_link"})]
    hs_arterials = in_fp[(in_fp["lts_built_today"] >= 3) & (~in_fp["highway"].isin({"motorway", "motorway_link"}))]

    def _fast_intersects(geom_arr) -> np.ndarray:
        out = np.zeros(len(lines_arr), dtype=bool)
        if len(geom_arr) == 0 or len(lines_arr) == 0:
            return out
        st = shapely.STRtree(geom_arr)
        hits = st.query(lines_arr, predicate="intersects")
        if hits.shape[1] > 0:
            out[np.unique(hits[0])] = True
        return out

    is_fwy = _fast_intersects(freeways.geometry.to_numpy())
    is_rail = _fast_intersects(rails.geometry.to_numpy())
    is_creek = _fast_intersects(creeks.geometry.to_numpy())

    # Exclude major limited-access freeway crossings (I-35/MoPac/US 183 mega-bridges) from neighborhood cut-throughs!
    keep_nbhd = ~is_fwy
    hit_pairs, hit_gap, hit_dcar, hit_dlow, hit_disc, hit_saved, hit_ratio, hit_diff_comp, is_rail, is_creek = (
        hit_pairs[keep_nbhd], hit_gap[keep_nbhd], hit_dcar[keep_nbhd], hit_dlow[keep_nbhd],
        hit_disc[keep_nbhd], hit_saved[keep_nbhd], hit_ratio[keep_nbhd], hit_diff_comp[keep_nbhd],
        is_rail[keep_nbhd], is_creek[keep_nbhd],
    )
    lines = lines_arr[keep_nbhd].tolist()
    print(f"        Excluded {int(cross_lake.sum())} lake & {int(is_fwy.sum())} freeway mega-bridges -> {len(lines):,} true neighborhood/creek/rail shortcut pairs (in {time.time()-t0:.1f}s)")

    # --- 4/6 Two-Sided Local Activity (750m radius around End A & End B) + Area Propensity ---
    print("  [4/6] Scoring two-sided activity unlocked & 1.5-mi Area Cycling Propensity...")
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    b_pos = blocks[blocks["POP20"] > 0]
    bc = b_pos.geometry.centroid
    pop_tree = cKDTree(np.column_stack([bc.x.to_numpy(), bc.y.to_numpy()]))
    pop_w = b_pos["POP20"].to_numpy(dtype=np.float64)

    wac = pd.read_parquet(cfg.raw_dir / "census" / "lodes_wac_2024_austin.parquet")
    blk_jobs = blocks[["GEOID20", "geometry"]].merge(wac[["geoid20", "workplace_jobs"]], left_on="GEOID20", right_on="geoid20", how="inner")
    jc = blk_jobs.geometry.centroid
    job_tree = cKDTree(np.column_stack([jc.x.to_numpy(), jc.y.to_numpy()]))
    job_w = blk_jobs["workplace_jobs"].to_numpy(dtype=np.float64)

    dests = gpd.read_parquet(cfg.processed_dir / "austin_destinations.parquet").to_crs(cfg.metric_crs)
    dest_tree = cKDTree(np.column_stack([dests.geometry.x.to_numpy(), dests.geometry.y.to_numpy()]))
    dest_w = dests["weight"].to_numpy(dtype=np.float64)

    uniq_ci = np.unique(hit_pairs)
    pts_u = cand_xy[uniq_ci]
    p_hits = pop_tree.query_ball_point(pts_u, r=750.0)
    j_hits = job_tree.query_ball_point(pts_u, r=750.0)
    d_hits = dest_tree.query_ball_point(pts_u, r=750.0)
    act_cache: dict[int, tuple[float, float, float]] = {}
    for k, ci in enumerate(uniq_ci):
        act_cache[int(ci)] = (
            float(pop_w[p_hits[k]].sum()) if p_hits[k] else 0.0,
            float(job_w[j_hits[k]].sum()) if j_hits[k] else 0.0,
            float(dest_w[d_hits[k]].sum()) if d_hits[k] else 0.0,
        )

    bg_prop = gpd.read_parquet(cfg.outputs_dir / "propensity_variant" / "neighborhood_cycling_propensity.parquet").to_crs(cfg.metric_crs)
    mids = np.array([[(cand_xy[ia, 0] + cand_xy[ib, 0]) * 0.5, (cand_xy[ia, 1] + cand_xy[ib, 1]) * 0.5] for ia, ib in hit_pairs])
    mid_gdf = gpd.GeoDataFrame(geometry=[Point(x, y) for x, y in mids], crs=cfg.metric_crs)
    j_bg = gpd.sjoin_nearest(mid_gdf, bg_prop[["area_cycling_propensity", "propensity_multiplier", "zero_veh_share", "geometry"]], how="left", max_distance=1500.0)
    j_bg = j_bg[~j_bg.index.duplicated(keep="first")]
    prop_sc = j_bg["area_cycling_propensity"].fillna(50.0).to_numpy(dtype=np.float64)
    prop_mult = j_bg["propensity_multiplier"].fillna(0.85).to_numpy(dtype=np.float64)
    zveh = j_bg["zero_veh_share"].fillna(0.0).to_numpy(dtype=np.float64)

    geom_act = np.zeros(len(hit_pairs), dtype=np.float64)
    for idx, (ia, ib) in enumerate(hit_pairs):
        pa, ja, da = act_cache[int(ia)]
        pb, jb, db = act_cache[int(ib)]
        geom_act[idx] = math.sqrt(max(0.0, pa + ja + 40.0 * da) * max(0.0, pb + jb + 40.0 * db))

    gap_eff = np.clip((380.0 - hit_gap) / 280.0, 0.30, 1.15)
    pre_score = (hit_saved * gap_eff) * np.log1p(geom_act) * prop_mult
    valid_act = geom_act >= 400.0

    # Greedy 260m spatial non-maximum suppression -> distinct Austin shortcut locations!
    order_nms = np.argsort(-pre_score)
    kept_indices, kept_mids = [], []
    r2 = cluster_radius_m ** 2
    for idx in order_nms:
        if not valid_act[idx]:
            continue
        mx, my = float(mids[idx, 0]), float(mids[idx, 1])
        if all((mx - kx) ** 2 + (my - ky) ** 2 >= r2 for kx, ky in kept_mids):
            kept_indices.append(int(idx))
            kept_mids.append((mx, my))
            if len(kept_indices) >= max_connectors:
                break

    print(f"  [5/6] Clustered -> {len(kept_indices)} distinct neighborhood connectors! Attaching names, arterials avoided & plan status...")

    # Clean street/trail lookup tree (prefer residential & trail names)
    named_edges = in_fp[in_fp["name"].notna() & (in_fp["name"].astype(str).str.len() > 1) & (~in_fp["highway"].isin({"motorway", "motorway_link"}))].copy()
    ne_c = named_edges.geometry.centroid
    ne_tree = cKDTree(np.column_stack([ne_c.x.to_numpy(), ne_c.y.to_numpy()]))
    ne_names = [_short_street(x) for x in named_edges["name"].astype(str)]

    hs_named = hs_arterials[hs_arterials["name"].notna() & (hs_arterials["name"].astype(str).str.len() > 1)].copy()
    hs_c = hs_named.geometry.centroid
    hs_tree = cKDTree(np.column_stack([hs_c.x.to_numpy(), hs_c.y.to_numpy()]))
    hs_names = [_short_street(x) for x in hs_named["name"].astype(str)]
    hs_blk = hs_named["today_blocked_commute_3mi"].fillna(0.0).to_numpy(dtype=np.float64)

    moped = gpd.read_parquet(cfg.raw_dir / "coa" / "aaa_moped_lines.parquet").to_crs(cfg.metric_crs)
    moped_unbuilt = moped[moped["current_phase_name_simple"].isin(["Active", "Construction", "Potential"])].copy()
    trails = gpd.read_parquet(cfg.raw_dir / "coa" / "urban_trails.parquet").to_crs(cfg.metric_crs)
    cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs(cfg.metric_crs)

    records, geoms = [], []
    for rank_i, kidx in enumerate(kept_indices):
        ia, ib = int(hit_pairs[kidx, 0]), int(hit_pairs[kidx, 1])
        ln = lines[kidx]
        mid_pt = Point(float(mids[kidx, 0]), float(mids[kidx, 1]))

        lbl_a, lbl_b = _pick_distinct_endpoint_labels(
            int(cand_orig[ia]), tuple(cand_xy[ia]),
            int(cand_orig[ib]), tuple(cand_xy[ib]),
            node_cross, ne_tree, ne_names,
        )
        conn_label = f"{lbl_a} \u2194 {lbl_b}" if lbl_a != lbl_b else f"{lbl_a} Shortcut"

        if is_rail[kidx]:
            gap_type = "Rail Crossing"
        elif is_creek[kidx]:
            gap_type = "Creek / Greenbelt Bridge"
        else:
            gap_type = "Grid / Cul-de-Sac Cut-Through"

        # Nearby high-stress arterials avoided (within 650m of midpoint)
        hs_hits = hs_tree.query_ball_point([mid_pt.x, mid_pt.y], r=650.0)
        avoided_str = ""
        nearby_blk = 0.0
        if hs_hits:
            by_nm: dict[str, float] = defaultdict(float)
            for hi in hs_hits:
                nm = hs_names[hi]
                if nm and nm not in {lbl_a, lbl_b} and not re.search(r"I-35|Interstate|Mopac|Svrd|Frontage", nm, re.I):
                    by_nm[nm] = max(by_nm[nm], float(hs_blk[hi]))
            top_art = sorted(by_nm.items(), key=lambda x: -x[1])[:2]
            avoided_str = ", ".join(nm for nm, _ in top_art)
            nearby_blk = float(np.percentile(hs_blk[hs_hits], 85))

        # Plan status match (check unbuilt AAA lines intersecting 75m buffer — prefer Active/Bridge/Trail matches!)
        m_hits = moped_unbuilt[moped_unbuilt.intersects(ln.buffer(75.0))]
        plan_status = "Unplanned Discovery"
        plan_proj = ""
        if len(m_hits):
            # Prioritize bridge/trail/connector projects first, then Construction -> Active -> Potential
            is_bridge_trail = m_hits["component_name_full"].fillna("").str.contains("Bridge|Trail|Crossing|Cut", case=False)
            m_sorted = m_hits.assign(_bt=is_bridge_trail.astype(int)).sort_values("_bt", ascending=False)
            phases = m_sorted["current_phase_name_simple"].tolist()
            if "Construction" in phases:
                plan_status = "Under Construction"
                plan_proj = str(m_sorted[m_sorted["current_phase_name_simple"] == "Construction"]["project_name"].iloc[0])
            elif "Active" in phases:
                plan_status = "Planned / Active"
                plan_proj = str(m_sorted[m_sorted["current_phase_name_simple"] == "Active"]["project_name"].iloc[0])
            else:
                plan_status = "Unfunded in Plan"
                plan_proj = str(m_sorted["project_name"].iloc[0])
        else:
            t_hits = trails[trails.intersects(ln.buffer(60.0))]
            if len(t_hits):
                plan_status = "Unfunded in Plan"
                t0_row = t_hits.iloc[0]
                for col in ("URBAN_TRAIL_NAME", "TRAIL_NAME", "NAME"):
                    if col in t0_row.index and pd.notna(t0_row[col]):
                        plan_proj = str(t0_row[col])
                        break

        cd_hit = cd[cd.contains(mid_pt)]
        dist_num = int(cd_hit["COUNCIL_DISTRICT"].iloc[0]) if len(cd_hit) else 0
        pa, ja, da = act_cache[ia]
        pb, jb, db = act_cache[ib]

        geoms.append(ln)
        records.append({
            "connector_id": f"CON-{rank_i+1:03d}",
            "connector_label": conn_label,
            "end_a": lbl_a,
            "end_b": lbl_b,
            "gap_type": gap_type,
            "plan_status": plan_status,
            "plan_project": plan_proj,
            "council_district": dist_num,
            "gap_m": int(round(float(hit_gap[kidx]))),
            "detour_today_m": int(round(float(hit_dlow[kidx]))),
            "detour_saved_m": int(round(float(hit_saved[kidx]))),
            "detour_ratio": round(float(hit_ratio[kidx]), 1),
            "car_dist_m": int(round(float(hit_dcar[kidx]))),
            "is_cutoff_today": bool(hit_disc[kidx]),
            "bridges_islands": bool(hit_diff_comp[kidx]),
            "avoids_arterials": avoided_str,
            "geom_activity": round(float(geom_act[kidx]), 0),
            "pop_jobs_both_sides": int(round(pa + ja + pb + jb)),
            "min_side_pop_jobs": int(round(min(pa + ja, pb + jb))),
            "dest_weight_both": round(float(da + db), 1),
            "nearby_blocked_commutes": round(nearby_blk, 1),
            "zero_veh_share": round(float(zveh[kidx]), 4),
            "area_cycling_propensity": round(float(prop_sc[kidx]), 1),
            "propensity_multiplier": round(float(prop_mult[kidx]), 3),
        })

    gdf = gpd.GeoDataFrame(records, geometry=geoms, crs=cfg.metric_crs)

    # 4-Pillar Connector Priority Score (0-100)
    t_sav = np.clip((gdf["detour_saved_m"].to_numpy(dtype=float) - 900.0) / 2300.0, 0.0, 1.0)
    s_sav = np.where(gdf["is_cutoff_today"], 100.0, (t_sav ** 1.3) * 100.0)
    s_short = np.clip((340.0 - gdf["gap_m"].to_numpy(dtype=float)) / 300.0, 0.0, 1.0) * 100.0
    gdf["score_shortcut"] = (0.70 * s_sav + 0.30 * s_short).round(1)
    gdf["score_activity"] = _pct_rank_pos(gdf["geom_activity"]).round(1)
    p_blk = _pct_rank_pos(gdf["nearby_blocked_commutes"])
    car_gap = np.clip((gdf["detour_today_m"] - gdf["car_dist_m"]) / 1800.0, 0.0, 1.0) * 100.0
    gdf["score_arterial_relief"] = (0.65 * p_blk + 0.35 * car_gap).round(1)
    gdf["score_equity"] = _pct_rank_pos(gdf["zero_veh_share"]).round(1)

    gdf["connector_main_score"] = (
        0.35 * gdf["score_shortcut"]
        + 0.35 * gdf["score_activity"]
        + 0.20 * gdf["score_arterial_relief"]
        + 0.10 * gdf["score_equity"]
    ).round(1)
    gdf["connector_prop_score"] = (
        (gdf["connector_main_score"] * gdf["propensity_multiplier"]) / 1.35
    ).clip(0.0, 100.0).round(1)
    gdf["main_rank"] = gdf["connector_main_score"].rank(ascending=False, method="min").astype(int)
    gdf["prop_rank"] = gdf["connector_prop_score"].rank(ascending=False, method="min").astype(int)
    gdf = gdf.sort_values("prop_rank").reset_index(drop=True)
    gdf["connector_id"] = [f"CON-{i+1:03d}" for i in range(len(gdf))]

    pq_out = out_dir / "austin_neighborhood_connectors.parquet"
    csv_out = out_dir / "austin_neighborhood_connectors.csv"
    gj_out = pub_dir / "austin_neighborhood_connectors.geojson"
    gdf.to_parquet(pq_out, index=False)
    gdf.drop(columns=["geometry"]).to_csv(csv_out, index=False)
    gdf.to_crs("EPSG:4326").to_file(gj_out, driver="GeoJSON")

    print(f"  [6/6] Saved {len(gdf)} true neighborhood connectors in {time.time()-t0:.1f}s -> {csv_out.name}")
    print("\n=== GAP TYPE BREAKDOWN ===")
    print(gdf["gap_type"].value_counts().to_string())
    print("\n=== PLAN STATUS BREAKDOWN ===")
    print(gdf["plan_status"].value_counts().to_string())

    cols = ["prop_rank", "connector_label", "gap_type", "plan_status", "plan_project", "gap_m", "car_dist_m", "detour_saved_m", "avoids_arterials", "connector_prop_score"]
    print("\n=== VALIDATION CHECK: BELFAST / BROADMOOR / MUELLER MATCH ===")
    bm_chk = gdf[
        gdf["connector_label"].str.contains("Belfast|Broadmoor|51st|Mueller", case=False, na=False)
        | gdf["plan_project"].str.contains("Belfast|Broadmoor|Mueller", case=False, na=False)
    ]
    print(bm_chk[cols].to_string(index=False))

    print("\n=== TOP 25 NEIGHBORHOOD CONNECTORS ACROSS AUSTIN (v2 TRUE GRID GAPS) ===")
    print(gdf[cols].head(25).to_string(index=False))

    print("\n=== TOP 15 UNPLANNED DISCOVERIES (v2 TRUE GRID GAPS) ===")
    print(gdf[gdf["plan_status"] == "Unplanned Discovery"][cols].head(15).to_string(index=False))
    return {"parquet": pq_out, "csv": csv_out, "geojson": gj_out}


if __name__ == "__main__":
    import re
    from atx_bike.config import load_config
    run_neighborhood_connectors(load_config())
