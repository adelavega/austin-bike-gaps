"""Plan-Blind Uniform Street-Segment (~3-4 Block / ~0.3 mi) Prioritization Engine.

Solves three core limitations of project-level & car-crash-heavy prioritization:
  1. Arbitrary city project lengths (e.g., 11-mile trail packages vs. 0.2-mile gaps).
  2. Plan-centric blind spots — high-stress streets omitted from the Bike Plan OR recommended
     in the 2023 Bike Plan yet missing from Austin's AAA Priority Network delivery tracker.
  3. Parallel-alternative & car-crash bias — empirically computes each ~3-block segment's
     Built-Today low-stress bypass detour (Graph A Dijkstra) to distinguish true irreplaceable
     chokepoints (no nearby calm parallel street) from big arterials that already have a
     connected parallel low-stress alternative 1-2 blocks away, AND separates Bike/Ped-only
     crashes from all motor-vehicle crashes.

Preserves ALL 6 normalized 0-100 pillar sub-scores so users can switch cleanly between:
  - Original Balanced (preserved exact formula)
  - No-Alternative Gaps (Bike-First)
  - Safety & Stroad Urgency
  - Live Custom Weights + Area Cycling Propensity weighting
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.ops import linemerge

from atx_bike.config import StudyConfig


_ABBREV_RULES = [
    (r"\bBoulevard\b", "Blvd"),
    (r"\bStreet\b", "St"),
    (r"\bAvenue\b", "Ave"),
    (r"\bDrive\b", "Dr"),
    (r"\bRoad\b", "Rd"),
    (r"\bLane\b", "Ln"),
    (r"\bParkway\b", "Pkwy"),
    (r"\bExpressway\b", "Expy"),
    (r"\bHighway\b", "Hwy"),
    (r"\bFrontage\b", "Frntg"),
    (r"\bCircle\b", "Cir"),
    (r"\bCourt\b", "Ct"),
    (r"\bTrail\b", "Trl"),
    (r"\bPlace\b", "Pl"),
    (r"\bTerrace\b", "Ter"),
    (r"\bNorth\b", "N"),
    (r"\bSouth\b", "S"),
    (r"\bEast\b", "E"),
    (r"\bWest\b", "W"),
    (r"\bMartin Luther King Junior\b", "MLK Jr"),
    (r"\bMartin Luther King Jr\.?\b", "MLK Jr"),
]

# TxDOT freeway frontage / service road name patterns to exclude
_FRONTAGE_RE = re.compile(
    r"(\bInterstate\s*35\b|\bIH\s*35\b|\bI-35\b"
    r"|\bMopac\b|\bLoop\s*1\b"
    r"|\bBen\s*White\b"
    r"|\bResearch\s*Blvd\b"
    r"|\bUS\s*(Hwy\s*)?(183|290)\b"
    r"|\bState\s*Hwy\s*(71|45|130)\b|\bHwy\s*71\b|\bBastrop\s*Hwy\b"
    r"|\bService\s*Rd\b|\bSvrd\b|\bFrntg\b|\bFrontage\b|\bRamp\b|\bTurnaround\b)",
    flags=re.IGNORECASE,
)


def _short_street(name: str) -> str:
    s = str(name).strip()
    if not s:
        return ""
    if s.isupper() and len(s) > 3:
        s = s.title()
        for a, b in [
            ("Mlk", "MLK"), ("Fm ", "FM "), ("Rm ", "RM "), ("Us ", "US "),
            ("Sh ", "SH "), ("Ih ", "I-"), ("1St", "1st"), ("2Nd", "2nd"),
            ("3Rd", "3rd"), ("4Th", "4th"), ("5Th", "5th"), ("6Th", "6th"),
            ("7Th", "7th"), ("8Th", "8th"), ("9Th", "9th"), ("0Th", "0th"),
        ]:
            s = s.replace(a, b)
    for pat, rep in _ABBREV_RULES:
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", s).strip()


def _canonical_corridor_key(name: str) -> str:
    """Normalize street name so 'North Lamar Boulevard' & 'N LAMAR BLVD' group together."""
    s = _short_street(name).lower()
    s = re.sub(r"\b(northbound|southbound|eastbound|westbound|nb|sb|eb|wb|svrd|frntg)\b", "", s)
    s = re.sub(r"[^a-z0-9 ]+", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _pct_rank_pos(series: pd.Series) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce").fillna(0.0)
    pos = s > 0
    out = pd.Series(0.0, index=s.index)
    if pos.any():
        out.loc[pos] = s.loc[pos].rank(pct=True) * 100.0
    return out


def _build_node_cross_streets(all_edges: gpd.GeoDataFrame) -> dict[int, list[tuple[int, str]]]:
    """Map every graph node_id -> sorted list of (road_class_rank, short_street_name)."""
    cls_rank = {
        "primary": 1, "trunk": 1, "secondary": 2, "tertiary": 3,
        "unclassified": 4, "residential": 5, "living_street": 6,
    }
    node_streets: dict[int, dict[str, int]] = defaultdict(dict)
    names = (
        all_edges["name"]
        .fillna(all_edges["ctn_full_street_name"])
        .fillna(all_edges["coa_full_street_name"])
        .fillna("")
        .astype(str)
    )
    hwys = all_edges["highway"].fillna("").astype(str)
    us = all_edges["u"].to_numpy()
    vs = all_edges["v"].to_numpy()

    for u, v, nm, hw in zip(us, vs, names, hwys):
        if not nm or nm == "nan" or hw in {"service", "footway", "path", "cycleway", "track", "motorway", "motorway_link"}:
            continue
        sn = _short_street(nm)
        if not sn:
            continue
        rk = cls_rank.get(hw, 7)
        if rk < node_streets[int(u)].get(sn, 99):
            node_streets[int(u)][sn] = rk
        if rk < node_streets[int(v)].get(sn, 99):
            node_streets[int(v)][sn] = rk

    return {
        nid: sorted([(rk, nm) for nm, rk in d.items()], key=lambda x: (x[0], x[1]))
        for nid, d in node_streets.items()
    }


def _build_built_today_low_stress_graph(
    all_edges: gpd.GeoDataFrame,
    nodes_gdf: gpd.GeoDataFrame,
    cfg: StudyConfig,
):
    """Build Built-Today strict island graph (LTS <= 2) AND signalized-crossing bypass graph."""
    in_fp = all_edges[all_edges["in_austin_fp"]].copy()
    sig_set = set(nodes_gdf.loc[nodes_gdf["is_signalized"].fillna(False), "node_id"].astype(np.int64).tolist())

    # 1. Strict Built-Today LTS <= 2 graph for island-bridging count
    ls = in_fp[in_fp["lts_built_today"] <= 2].copy()
    u_raw = ls["u"].to_numpy(dtype=np.int64)
    v_raw = ls["v"].to_numpy(dtype=np.int64)
    ls_nodes = np.unique(np.concatenate([u_raw, v_raw]))
    u_idx = np.searchsorted(ls_nodes, u_raw)
    v_idx = np.searchsorted(ls_nodes, v_raw)
    n_ls = len(ls_nodes)
    adj_isl = csr_matrix((np.ones(len(u_idx), dtype=np.int8), (u_idx, v_idx)), shape=(n_ls, n_ls))
    adj_isl = adj_isl + adj_isl.T
    _, labels = connected_components(adj_isl, directed=False)
    node_to_island = {int(nid): int(lbl) for nid, lbl in zip(ls_nodes, labels)}

    # KDTree for island activity & segment-to-island proximity
    nd = nodes_gdf.set_index("node_id")
    valid_mask = np.isin(ls_nodes, nd.index.to_numpy())
    ls_valid_ids = ls_nodes[valid_mask]
    ls_valid_dense = np.where(valid_mask)[0].astype(np.int32)
    ls_nd = nd.loc[ls_valid_ids]
    ls_xy = np.column_stack([ls_nd.geometry.x.to_numpy(), ls_nd.geometry.y.to_numpy()])
    ls_isl = labels[ls_valid_dense].astype(np.int64)
    ls_tree = cKDTree(ls_xy)

    # Attribute Census block pop + LODES jobs to nearest low-stress node (within 250 m)
    island_activity: dict[int, float] = defaultdict(float)
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    b_pos = blocks[blocks["POP20"] > 0]
    bc = b_pos.geometry.centroid
    b_xy = np.column_stack([bc.x.to_numpy(), bc.y.to_numpy()])
    dist_b, idx_b = ls_tree.query(b_xy, distance_upper_bound=250.0)
    ok_b = np.isfinite(dist_b)
    for isl, pop in zip(ls_isl[idx_b[ok_b]], b_pos["POP20"].to_numpy()[ok_b]):
        island_activity[int(isl)] += float(pop)

    wac = pd.read_parquet(cfg.raw_dir / "census" / "lodes_wac_2024_austin.parquet")
    blk_jobs = blocks[["GEOID20", "geometry"]].merge(
        wac[["geoid20", "workplace_jobs"]], left_on="GEOID20", right_on="geoid20", how="inner"
    )
    if len(blk_jobs) > 0:
        jc = blk_jobs.geometry.centroid
        j_xy = np.column_stack([jc.x.to_numpy(), jc.y.to_numpy()])
        dist_j, idx_j = ls_tree.query(j_xy, distance_upper_bound=250.0)
        ok_j = np.isfinite(dist_j)
        for isl, jobs in zip(ls_isl[idx_j[ok_j]], blk_jobs["workplace_jobs"].to_numpy()[ok_j]):
            island_activity[int(isl)] += float(jobs)

    # 2. Realistic Parallel-Bypass Graph: Built-Today LTS <= 2 PLUS short signalized intersection crossings (<= 65m)
    # so calm parallel bikeways like Guadalupe / Shoal Creek / Woodrow aren't severed by single traffic signals!
    u_all = in_fp["u"].to_numpy(dtype=np.int64)
    v_all = in_fp["v"].to_numpy(dtype=np.int64)
    len_all = in_fp["length_m"].to_numpy(dtype=np.float64).clip(min=1.0)
    is_ls = (in_fp["lts_built_today"] <= 2).to_numpy()
    touches_sig = np.array([(int(u) in sig_set or int(v) in sig_set) for u, v in zip(u_all, v_all)], dtype=bool)
    is_sig_cross = (~is_ls) & touches_sig & (len_all <= 65.0) & (~in_fp["highway"].isin({"motorway", "motorway_link"}))

    keep_bp = is_ls | is_sig_cross
    bp_u = u_all[keep_bp]
    bp_v = v_all[keep_bp]
    bp_w = np.where(is_ls[keep_bp], len_all[keep_bp], len_all[keep_bp] + 55.0)

    bp_nodes = np.unique(np.concatenate([bp_u, bp_v]))
    bpu_i = np.searchsorted(bp_nodes, bp_u)
    bpv_i = np.searchsorted(bp_nodes, bp_v)
    n_bp = len(bp_nodes)

    pairs_df = pd.DataFrame({
        "a": np.minimum(bpu_i, bpv_i),
        "b": np.maximum(bpu_i, bpv_i),
        "w": bp_w,
    })
    pairs_df = pairs_df[pairs_df["a"] != pairs_df["b"]].groupby(["a", "b"], as_index=False)["w"].min()
    a = pairs_df["a"].to_numpy(dtype=np.int32)
    b = pairs_df["b"].to_numpy(dtype=np.int32)
    w = pairs_df["w"].to_numpy(dtype=np.float64)
    graph_bypass = csr_matrix(
        (np.concatenate([w, w]), (np.concatenate([a, b]), np.concatenate([b, a]))),
        shape=(n_bp, n_bp),
    )

    # Filter KDTree candidate snap points to connected bypass components with >= 15 nodes (skip tiny dead-end stubs!)
    _, bp_comp = connected_components(graph_bypass, directed=False)
    comp_sizes = np.bincount(bp_comp)
    good_bp_mask = (comp_sizes[bp_comp] >= 15) & np.isin(bp_nodes, nd.index.to_numpy())
    bp_valid_ids = bp_nodes[good_bp_mask]
    bp_valid_dense = np.where(good_bp_mask)[0].astype(np.int32)
    bp_nd = nd.loc[bp_valid_ids]
    bp_xy = np.column_stack([bp_nd.geometry.x.to_numpy(), bp_nd.geometry.y.to_numpy()])
    bp_tree = cKDTree(bp_xy)

    return graph_bypass, node_to_island, dict(island_activity), ls_tree, ls_isl, bp_tree, bp_valid_dense


def _compute_parallel_alternative_detours(
    endpoints: list[tuple[float, float, float, float, float]],
    graph_bypass: csr_matrix,
    bp_tree: cKDTree,
    bp_valid_dense: np.ndarray,
    *,
    snap_radius_m: float = 450.0,   # ~2-3 Austin blocks parallel bikeway search radius
    max_detour_m: float = 3200.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For every ~3-block segment (start_xy, end_xy, direct_m), find the shortest Built-Today
    low-stress bypass route (with signalized arterial crossings) within a 450m (~3-block) corridor!"""
    n = len(endpoints)
    s_xy = np.array([[e[0], e[1]] for e in endpoints], dtype=np.float64)
    e_xy = np.array([[e[2], e[3]] for e in endpoints], dtype=np.float64)
    direct_m = np.array([max(e[4], 180.0) for e in endpoints], dtype=np.float64)

    K = 8
    d_s, i_s = bp_tree.query(s_xy, k=K, distance_upper_bound=snap_radius_m)
    d_e, i_e = bp_tree.query(e_xy, k=K, distance_upper_bound=snap_radius_m)

    valid_starts = set()
    for row in range(n):
        for k in range(K):
            if np.isfinite(d_s[row, k]):
                valid_starts.add(int(bp_valid_dense[i_s[row, k]]))

    unique_starts = np.array(sorted(valid_starts), dtype=np.int32)
    start_pos = {int(u): idx for idx, u in enumerate(unique_starts)}

    dist_mat = dijkstra(graph_bypass, directed=False, indices=unique_starts, limit=max_detour_m)

    alt_route_m = np.full(n, max_detour_m, dtype=np.float64)
    for row in range(n):
        best = max_detour_m
        for ks in range(K):
            ds = d_s[row, ks]
            if not np.isfinite(ds):
                continue
            u_d = int(bp_valid_dense[i_s[row, ks]])
            u_row = start_pos[u_d]
            for ke in range(K):
                de = d_e[row, ke]
                if not np.isfinite(de):
                    continue
                v_d = int(bp_valid_dense[i_e[row, ke]])
                d_net = float(dist_mat[u_row, v_d])
                if np.isfinite(d_net):
                    # Realistic total bypass distance = calm parallel ride + 1.15x lateral offset to reach it
                    tot = d_net + 1.15 * (float(ds) + float(de))
                    if tot < best:
                        best = tot
        alt_route_m[row] = min(max_detour_m, max(best, direct_m[row]))

    alt_extra_m = np.maximum(0.0, alt_route_m - direct_m)
    alt_detour_ratio = np.clip(alt_route_m / direct_m, 1.0, 8.0)
    return alt_route_m, alt_extra_m, alt_detour_ratio


def run_segment_grid_scoring(
    cfg: StudyConfig,
    *,
    target_bin_m: float = 500.0,
    min_tail_m: float = 140.0,
    comp_break_m: float = 400.0,
) -> dict[str, Path]:
    """Build and score uniform ~3-4 block high-stress city street segments across ALL of Austin."""
    out_dir = cfg.outputs_dir / "segment_grid"
    out_dir.mkdir(parents=True, exist_ok=True)
    pub_dir = cfg.outputs_dir / "public_map"
    pub_dir.mkdir(parents=True, exist_ok=True)

    print("\n[SegmentGrid] Loading master Austin network & Built-Today status...")
    all_edges = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet").to_crs(cfg.metric_crs)
    nodes_gdf = gpd.read_parquet(cfg.processed_dir / "austin_network_nodes.parquet").to_crs(cfg.metric_crs)

    print("  [1/6] Indexing cross-streets & Built-Today low-stress Graph A (islands + detour graph)...")
    node_cross = _build_node_cross_streets(all_edges)
    graph_bypass, node_to_island, island_activity, ls_tree, ls_isl, bp_tree, bp_valid_dense = _build_built_today_low_stress_graph(
        all_edges, nodes_gdf, cfg
    )
    node_xy_map = {
        int(nid): (float(x), float(y))
        for nid, x, y in zip(nodes_gdf["node_id"], nodes_gdf.geometry.x, nodes_gdf.geometry.y)
    }

    # Filter to ALL Austin Full Purpose HIGH-STRESS TODAY city streets (EXCLUDING freeways & highway frontage roads!)
    exclude_hwy = {
        "motorway", "motorway_link", "trunk", "trunk_link",
        "service", "footway", "path", "cycleway", "track", "steps", "pedestrian",
    }
    hs = all_edges[
        (all_edges["in_austin_fp"])
        & (all_edges["lts_built_today"] >= 3)
        & (~all_edges["highway"].isin(exclude_hwy))
    ].copy()

    hs["raw_name"] = (
        hs["name"]
        .fillna(hs["ctn_full_street_name"])
        .fillna(hs["coa_full_street_name"])
        .fillna(hs["ref"])
        .fillna("")
        .astype(str)
    )
    hs["short_name"] = hs["raw_name"].map(_short_street)
    hs["corridor_key"] = hs["raw_name"].map(_canonical_corridor_key)
    hs = hs[hs["corridor_key"].str.len() >= 2].copy()

    # Remove ALL TxDOT freeway frontage / service roads cleanly!
    is_frontage = hs["short_name"].map(lambda s: bool(_FRONTAGE_RE.search(s)))
    n_dropped_frontage = int(is_frontage.sum())
    hs = hs[~is_frontage].copy().reset_index(drop=True)
    print(f"  [2/6] Excluded {n_dropped_frontage:,} highway frontage/service road edges -> slicing {len(hs):,} city street edges into ~{target_bin_m:.0f}m segments...")

    cent = hs.geometry.centroid
    hs["mx"] = cent.x.to_numpy()
    hs["my"] = cent.y.to_numpy()

    barriers = gpd.read_parquet(cfg.outputs_dir / "missing_links" / "barrier_crossing_hotspots.parquet").to_crs(cfg.metric_crs)
    bar_xy = np.column_stack([barriers.geometry.centroid.x.to_numpy(), barriers.geometry.centroid.y.to_numpy()])
    bar_pairs = barriers["n_severed_pairs"].to_numpy(dtype=np.float64)
    bar_tree = cKDTree(bar_xy)

    bg_prop = gpd.read_parquet(cfg.outputs_dir / "propensity_variant" / "neighborhood_cycling_propensity.parquet").to_crs(cfg.metric_crs)

    segment_records = []
    seg_geoms = []
    seg_endpoints: list[tuple[float, float, float, float, float]] = []
    seg_counter = 0

    for ckey, grp in hs.groupby("corridor_key", sort=False):
        if grp["corridor_miles"].sum() < 0.04:
            continue
        display_name = grp["short_name"].mode().iloc[0]
        pts = grp[["mx", "my"]].to_numpy()
        n_g = len(grp)

        if n_g == 1:
            comp_labels = np.array([0])
        else:
            tree = cKDTree(pts)
            pairs = tree.query_pairs(r=comp_break_m, output_type="ndarray")
            if len(pairs) == 0:
                comp_labels = np.arange(n_g)
            else:
                adj = csr_matrix(
                    (np.ones(len(pairs), dtype=np.int8), (pairs[:, 0], pairs[:, 1])),
                    shape=(n_g, n_g),
                )
                adj = adj + adj.T
                _, comp_labels = connected_components(adj, directed=False)

        for comp_id in np.unique(comp_labels):
            sub = grp.iloc[np.where(comp_labels == comp_id)[0]].copy()
            if sub["corridor_miles"].sum() < 0.04:
                continue

            sub_pts = sub[["mx", "my"]].to_numpy()
            if len(sub) == 1:
                proj_t = np.array([0.0])
                axis_vec = np.array([1.0, 0.0])
            else:
                centered = sub_pts - sub_pts.mean(axis=0)
                _, _, vt = np.linalg.svd(centered, full_matrices=False)
                axis_vec = vt[0]
                if abs(axis_vec[1]) >= abs(axis_vec[0]):
                    if axis_vec[1] < 0:
                        axis_vec = -axis_vec
                else:
                    if axis_vec[0] < 0:
                        axis_vec = -axis_vec
                proj_t = centered @ axis_vec

            t_min = float(proj_t.min())
            t_rel = proj_t - t_min
            span_m = float(t_rel.max())

            n_bins = max(1, int(math.ceil((span_m + 1.0) / target_bin_m)))
            bins = np.floor(t_rel / target_bin_m).astype(int)
            bins = np.clip(bins, 0, n_bins - 1)
            if n_bins >= 2:
                last_mask = bins == (n_bins - 1)
                if last_mask.any():
                    tail_span = float(t_rel[last_mask].max() - t_rel[last_mask].min())
                    if tail_span < min_tail_m and sub.iloc[np.where(last_mask)[0]]["corridor_miles"].sum() < 0.12:
                        bins[last_mask] = n_bins - 2

            sub["bin_id"] = bins
            sub["t_rel"] = t_rel

            for b_id, bgrp in sub.groupby("bin_id", sort=True):
                c_miles = float(bgrp["corridor_miles"].sum())
                if c_miles < 0.04:
                    continue

                seg_counter += 1
                b_nodes = np.unique(np.concatenate([bgrp["u"].to_numpy(dtype=np.int64), bgrp["v"].to_numpy(dtype=np.int64)]))
                node_t = []
                for nid in b_nodes:
                    xy = node_xy_map.get(int(nid))
                    if xy is None:
                        continue
                    t_val = float((np.array(xy) - sub_pts.mean(axis=0)) @ axis_vec)
                    cands = [nm for _, nm in node_cross.get(int(nid), []) if _canonical_corridor_key(nm) != ckey]
                    best_x = cands[0] if cands else ""
                    node_t.append((t_val, int(nid), best_x, xy[0], xy[1]))
                node_t.sort(key=lambda x: x[0])

                start_cross = next((x[2] for x in node_t if x[2]), "")
                end_cross = next((x[2] for x in reversed(node_t) if x[2] and x[2] != start_cross), "")

                if start_cross and end_cross:
                    seg_label = f"{display_name} ({start_cross} to {end_cross})"
                elif start_cross:
                    seg_label = f"{display_name} (near {start_cross})"
                else:
                    seg_label = f"{display_name} (Segment {int(b_id)+1})"

                # Start/End coordinates for empirical Parallel Low-Stress Bypass Detour test!
                if len(node_t) >= 2:
                    sx, sy = node_t[0][3], node_t[0][4]
                    ex, ey = node_t[-1][3], node_t[-1][4]
                    direct_span = max(math.hypot(ex - sx, ey - sy), c_miles * 1609.344)
                else:
                    sx, sy = float(bgrp["mx"].iloc[0]), float(bgrp["my"].iloc[0])
                    ex, ey = sx, sy
                    direct_span = c_miles * 1609.344
                seg_endpoints.append((sx, sy, ex, ey, direct_span))

                # 5 Mutually Exclusive Plan/Delivery Categories
                w_len = bgrp["length_m"].to_numpy(dtype=np.float64)
                w_tot = max(1.0, float(w_len.sum()))
                ph_s = bgrp["moped_phase"].fillna("").astype(str)
                frac_const = float(w_len[ph_s == "Construction"].sum()) / w_tot
                frac_active = float(w_len[ph_s == "Active"].sum()) / w_tot
                frac_pot = float(w_len[(ph_s == "Potential") | (bgrp["is_planned_aaa"].fillna(False))].sum()) / w_tot
                frac_plan_ls = float(w_len[bgrp["lts_planned"] <= 2].sum()) / w_tot

                if frac_const >= 0.35:
                    plan_status = "Under Construction"
                elif frac_active >= 0.35:
                    plan_status = "Active / In Design"
                elif frac_pot >= 0.35:
                    plan_status = "Unfunded AAA Priority"
                elif frac_plan_ls >= 0.35:
                    plan_status = "In Bike Plan (Not on AAA List)"
                else:
                    plan_status = "Not in Bike Plan"

                pnames = bgrp["moped_project_name"].dropna().astype(str)
                pnames = pnames[pnames.str.len() > 0]
                proj_nm = pnames.mode().iloc[0] if len(pnames) else ""
                rec_f = bgrp["ctn_rec_bicycle_facility"].dropna().astype(str)
                rec_f = rec_f[rec_f.str.len() > 0]
                rec_fac = rec_f.mode().iloc[0] if len(rec_f) else ""
                fac_today = bgrp["prior_facility_clean"].mode().iloc[0] if len(bgrp["prior_facility_clean"].dropna()) else "No Bike Facility"
                agency_s = bgrp["ctn_maintenance_agency"].fillna("City of Austin").astype(str)
                is_txdot = bool(agency_s.str.contains("TXDOT", case=False).any())
                dist_s = bgrp["council_district"].dropna()
                dist_num = int(dist_s.mode().iloc[0]) if len(dist_s) else 0

                # Built-Today Island Bridging
                touched_islands = set()
                for nid in b_nodes:
                    if int(nid) in node_to_island:
                        touched_islands.add(node_to_island[int(nid)])
                seg_pts = np.array([node_xy_map[int(nid)] for nid in b_nodes if int(nid) in node_xy_map])
                if len(seg_pts) > 0:
                    for idxs in ls_tree.query_ball_point(seg_pts, r=35.0):
                        for idx in idxs:
                            touched_islands.add(int(ls_isl[idx]))

                n_islands = len(touched_islands)
                if n_islands >= 2:
                    acts = sorted([island_activity.get(i, 0.0) for i in touched_islands], reverse=True)
                    unlocked_act = float(sum(acts[1:]))
                else:
                    unlocked_act = 0.0

                geom_u = bgrp.geometry.union_all()
                if isinstance(geom_u, shapely.MultiLineString):
                    geom_u = linemerge(geom_u)
                gc = geom_u.centroid
                b_hits = bar_tree.query_ball_point([gc.x, gc.y], r=250.0)
                bar_relieved = float(bar_pairs[b_hits].sum()) if b_hits else 0.0

                # Demand, Safety (Bike/Ped-Only vs. All-Crash), Speed & Equity
                blk_commute = float(bgrp["today_blocked_commute_3mi"].quantile(0.85))
                all_commute = float(bgrp["latent_commute_3mi"].quantile(0.85))
                everyday_3mi = float(bgrp["latent_everyday_3mi"].quantile(0.85))
                latent_sc = float(bgrp["latent_demand_score"].quantile(0.85))

                vz_ksi = float(bgrp["vz_total_ksi"].sum())
                ped_bike_ksi = float(bgrp["vz_bike_micro_ksi"].sum() + bgrp["vz_ped_ksi"].sum())
                ksi_per_mi = vz_ksi / max(0.15, c_miles)
                pb_ksi_per_mi = ped_bike_ksi / max(0.15, c_miles)
                any_hin = bool(bgrp["is_hin_combined"].fillna(False).any())
                any_hin_bp = bool((bgrp["is_hin_bicycle"].fillna(False) | bgrp["is_hin_pedestrian"].fillna(False)).any())
                max_mph = float(bgrp["effective_speed_mph"].max()) if bgrp["effective_speed_mph"].notna().any() else 35.0
                obs_mph = float(bgrp["obs_allspeed"].max()) if bgrp["obs_allspeed"].notna().any() else np.nan
                zveh = float(bgrp["zero_veh_share"].mean()) if bgrp["zero_veh_share"].notna().any() else 0.0
                med_inc = float(bgrp["median_hh_income"].median()) if bgrp["median_hh_income"].notna().any() else np.nan
                lts_med = int(round(float(bgrp["lts_built_today"].median())))

                seg_geoms.append(geom_u)
                segment_records.append({
                    "segment_id": f"SEG-{seg_counter:04d}",
                    "segment_label": seg_label,
                    "street_name": display_name,
                    "start_cross": start_cross,
                    "end_cross": end_cross,
                    "council_district": dist_num,
                    "corridor_miles": round(c_miles, 2),
                    "n_edges": int(len(bgrp)),
                    "plan_status": plan_status,
                    "project_name": proj_nm,
                    "rec_facility": rec_fac,
                    "facility_today": str(fac_today),
                    "lts_today": lts_med,
                    "is_txdot": is_txdot,
                    "islands_bridged_today": int(max(0, n_islands - 1)) if n_islands >= 2 else 0,
                    "unlocked_pop_jobs_today": round(unlocked_act, 0),
                    "barrier_pairs_relieved": round(bar_relieved, 0),
                    "blocked_commute_3mi": round(blk_commute, 1),
                    "latent_commute_3mi": round(all_commute, 1),
                    "everyday_3mi": round(everyday_3mi, 1),
                    "latent_demand_score": round(latent_sc, 1),
                    "vz_ksi": int(round(vz_ksi)),
                    "ped_bike_ksi": int(round(ped_bike_ksi)),
                    "ksi_per_mile": round(ksi_per_mi, 1),
                    "ped_bike_ksi_per_mile": round(pb_ksi_per_mi, 1),
                    "any_hin": any_hin,
                    "any_hin_bikeped": any_hin_bp,
                    "posted_mph": round(max_mph, 0),
                    "obs_mph": round(obs_mph, 1) if pd.notna(obs_mph) else np.nan,
                    "zero_veh_share": round(zveh, 4),
                    "median_hh_income": round(med_inc, 0) if pd.notna(med_inc) else np.nan,
                })

    seg_gdf = gpd.GeoDataFrame(segment_records, geometry=seg_geoms, crs=cfg.metric_crs)
    print(f"  [3/6] Computing empirical Built-Today parallel low-stress bypass detours for {len(seg_gdf):,} city street segments...")
    alt_route_m, alt_extra_m, alt_ratio = _compute_parallel_alternative_detours(
        seg_endpoints, graph_bypass, bp_tree, bp_valid_dense
    )
    seg_gdf["alt_route_m"] = np.round(alt_route_m, 0).astype(int)
    seg_gdf["alt_extra_m"] = np.round(alt_extra_m, 0).astype(int)
    seg_gdf["alt_detour_ratio"] = np.round(alt_ratio, 2)

    # Human-readable parallel-alternative label (based on absolute extra detour distance, avoiding short-segment ratio traps)
    is_cutoff = seg_gdf["alt_route_m"] >= 3100
    seg_gdf["parallel_alt_class"] = np.select(
        [
            is_cutoff | (seg_gdf["alt_extra_m"] >= 2050),
            seg_gdf["alt_extra_m"] >= 1100,
            seg_gdf["alt_extra_m"] >= 402,
        ],
        [
            "No Low-Stress Bypass (Cut Off / 1.3+ mi)",
            "Large Bypass Detour (0.7-1.3 mi)",
            "Moderate Bypass Detour (0.25-0.7 mi)",
        ],
        default="Easy Parallel Alternative (<=0.25 mi)",
    )

    # --- 4/6 Six Transparent Normalized Sub-Scores (0-100) ---
    print("  [4/6] Scoring 6 transparent pillars & precomputing Original vs. Bike-First No-Alternative lenses...")

    # Pillar 1: No Parallel Low-Stress Alternative (Local Pinch Convex Large-Bypass Curve)
    # 0 pts for easy bypasses <= 0.25 mi (402.3 m), convex (^1.8) ramp so moderate detours stay low
    # and only genuinely large local pinch detours (1.0-1.28+ mi or cut off) score heavily.
    grace_m = 0.25 * 1609.344  # 402.3 m (0.25 mi)
    span_m = 1650.0            # reaches 100 at ~2,052 m (~1.28 mi extra)
    t_alt = np.clip((seg_gdf["alt_extra_m"].to_numpy(dtype=float) - grace_m) / span_m, 0.0, 1.0)
    seg_gdf["score_no_alternative"] = np.where(is_cutoff, 100.0, (t_alt ** 1.8) * 100.0).round(1)

    # Pillar 2: Connectivity & Island Bridging Today
    p_isl = _pct_rank_pos(seg_gdf["islands_bridged_today"])
    p_unl = _pct_rank_pos(seg_gdf["unlocked_pop_jobs_today"])
    p_bar = _pct_rank_pos(seg_gdf["barrier_pairs_relieved"])
    seg_gdf["score_connectivity"] = (0.35 * p_isl + 0.45 * p_unl + 0.20 * p_bar).round(1)

    # Pillar 3: Blocked Short-Trip & Everyday Latent Demand
    p_blk = _pct_rank_pos(seg_gdf["blocked_commute_3mi"])
    p_evd = _pct_rank_pos(seg_gdf["everyday_3mi"])
    p_lat = _pct_rank_pos(seg_gdf["latent_demand_score"])
    seg_gdf["score_demand"] = (0.45 * p_blk + 0.30 * p_evd + 0.25 * p_lat).round(1)

    # Pillar 4: Bike/Ped-Only Safety (ZERO car-on-car crash inflation!)
    p_pb = _pct_rank_pos(seg_gdf["ped_bike_ksi_per_mile"])
    p_hin_bp = seg_gdf["any_hin_bikeped"].astype(float) * 100.0
    seg_gdf["score_safety_bikeped"] = (0.65 * p_pb + 0.35 * p_hin_bp).round(1)

    # Pillar 5: All Vision Zero Crashes + High Speed (preserved for original & stroad-urgency lenses)
    p_ksi = _pct_rank_pos(seg_gdf["ksi_per_mile"])
    p_hin = seg_gdf["any_hin"].astype(float) * 100.0
    p_spd = ((seg_gdf["posted_mph"].clip(25, 55) - 25.0) / 30.0) * 100.0
    seg_gdf["score_safety_all"] = (0.35 * p_ksi + 0.30 * p_pb + 0.20 * p_hin + 0.15 * p_spd).round(1)
    seg_gdf["score_safety"] = seg_gdf["score_safety_all"]  # backward compatibility

    # Pillar 6: Zero-Car Equity
    seg_gdf["score_equity"] = _pct_rank_pos(seg_gdf["zero_veh_share"]).round(1)

    # --- 5/6 Attach 1.5-Mile Area Cycling Propensity ---
    print("  [5/6] Attaching 1.5-mile Area Cycling Propensity surface...")
    pts = gpd.GeoDataFrame(geometry=seg_gdf.geometry.centroid, crs=cfg.metric_crs)
    j = gpd.sjoin_nearest(
        pts,
        bg_prop[["area_cycling_propensity", "propensity_multiplier", "propensity_tier", "geometry"]],
        how="left",
        max_distance=1500.0,
    )
    j = j[~j.index.duplicated(keep="first")]
    seg_gdf["area_cycling_propensity"] = j["area_cycling_propensity"].fillna(50.0).round(1).to_numpy()
    seg_gdf["propensity_multiplier"] = j["propensity_multiplier"].fillna(0.85).round(3).to_numpy()
    seg_gdf["propensity_tier"] = j["propensity_tier"].fillna("Moderate Propensity").to_numpy()

    # Lens A: Original Balanced (PRESERVED!)
    seg_gdf["main_segment_score"] = (
        0.30 * seg_gdf["score_connectivity"]
        + 0.35 * seg_gdf["score_demand"]
        + 0.25 * seg_gdf["score_safety_all"]
        + 0.10 * seg_gdf["score_equity"]
    ).round(1)
    seg_gdf["propensity_segment_score"] = (
        (seg_gdf["main_segment_score"] * seg_gdf["propensity_multiplier"]) / 1.35
    ).clip(0.0, 100.0).round(1)
    seg_gdf["main_rank"] = seg_gdf["main_segment_score"].rank(ascending=False, method="min").astype(int)
    seg_gdf["propensity_rank"] = seg_gdf["propensity_segment_score"].rank(ascending=False, method="min").astype(int)
    seg_gdf["rank_shift"] = seg_gdf["main_rank"] - seg_gdf["propensity_rank"]

    # Lens B: No-Alternative Gaps (Bike-First — rewards irreplaceable chokepoints, drops car-on-car crash bias!)
    seg_gdf["bike_first_main_score"] = (
        0.35 * seg_gdf["score_no_alternative"]
        + 0.20 * seg_gdf["score_connectivity"]
        + 0.25 * seg_gdf["score_demand"]
        + 0.15 * seg_gdf["score_safety_bikeped"]
        + 0.05 * seg_gdf["score_equity"]
    ).round(1)
    seg_gdf["bike_first_prop_score"] = (
        (seg_gdf["bike_first_main_score"] * seg_gdf["propensity_multiplier"]) / 1.35
    ).clip(0.0, 100.0).round(1)
    seg_gdf["bike_first_main_rank"] = seg_gdf["bike_first_main_score"].rank(ascending=False, method="min").astype(int)
    seg_gdf["bike_first_prop_rank"] = seg_gdf["bike_first_prop_score"].rank(ascending=False, method="min").astype(int)

    seg_gdf = seg_gdf.sort_values("propensity_segment_score", ascending=False).reset_index(drop=True)

    # --- 6/6 Save Parquet, CSV, and Public GeoJSON ---
    pq_out = out_dir / "austin_street_segments_scored.parquet"
    csv_out = out_dir / "austin_street_segments_scored.csv"
    gj_out = pub_dir / "austin_street_segments_top300.geojson"

    seg_gdf.to_parquet(pq_out, index=False)
    seg_gdf.drop(columns=["geometry"]).to_csv(csv_out, index=False)

    top_gj = seg_gdf.head(300).to_crs("EPSG:4326").copy()
    top_gj["geometry"] = top_gj.geometry.simplify(0.00012, preserve_topology=False)
    top_gj.to_file(gj_out, driver="GeoJSON")

    # Summary Diagnostics
    print("\n=== PARALLEL LOW-STRESS ALTERNATIVE DISTRIBUTION (ALL CITY STREET SEGMENTS, NO FRONTAGE ROADS) ===")
    print(seg_gdf["parallel_alt_class"].value_counts().to_string())

    cols_cmp = [
        "bike_first_prop_rank", "propensity_rank", "segment_label", "council_district",
        "corridor_miles", "plan_status", "alt_detour_ratio", "alt_extra_m",
        "score_no_alternative", "bike_first_prop_score", "propensity_segment_score",
    ]
    print("\n=== TOP 20 SEGMENTS UNDER NEW 'NO-ALTERNATIVE GAPS (BIKE-FIRST)' LENS (AREA DEMAND VARIANT) ===")
    print(seg_gdf.sort_values("bike_first_prop_rank")[cols_cmp].head(20).round(1).to_string(index=False))

    print("\n=== NORTH LAMAR SPOT-CHECK: 38TH-45TH VS. NORTH OF 51ST (EMPIRICAL PARALLEL-BYPASS TEST!) ===")
    nl = seg_gdf[seg_gdf["street_name"].str.contains("N Lamar", case=False, na=False)].sort_values("bike_first_prop_rank")
    print(nl[cols_cmp].head(15).round(1).to_string(index=False))

    return {"parquet": pq_out, "csv": csv_out, "geojson": gj_out}
