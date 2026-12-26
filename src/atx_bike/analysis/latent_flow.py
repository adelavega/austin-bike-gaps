"""Module 3: Mode-Agnostic Latent Demand Routing & "Off-Limits" Arterial Discovery.

Routes two survivorship-bias-free short-trip demand layers on Graph C (Unconstrained Ideal):
1. Census 2024 LEHD LODES8 short commutes (<= 3 mi standard bike, <= 5 mi e-bike).
2. Gravity-modeled everyday non-work trips from populated Austin blocks to schools, groceries,
   parks, healthcare, civic centers, and high-frequency CapMetro stops within 3 miles.

Also evaluates the Graph B (Planned Low-Stress) detour penalty on those same short trips, and
ranks high-stress unplanned arterial corridors ("off-limits" roads) carrying heavy latent flow.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree

from atx_bike.config import StudyConfig, is_current
from atx_bike.network.graphs import NetworkBundle, calm_edges
from atx_bike.spatial import load_austin_boundary


def _accumulate_shortest_path_flows(
    mat,
    pair_to_eid: dict[tuple[int, int], int],
    src_nodes: np.ndarray,
    tgt_nodes: np.ndarray,
    weights: np.ndarray,
    n_master_edges: int,
    *,
    limit_m: float = 14000.0,
    max_dist_m: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Route batched (src, tgt, weight) trips via bounded scipy Dijkstra and accumulate edge flows.

    ``max_dist_m`` optionally caps each trip: a trip whose route is longer than its cap keeps its distance
    in the result but adds nothing to the edge flows (used to count only reasonably direct routes).

    Returns ``(edge_flow_array, trip_network_distances_m)``.
    """
    from scipy.sparse.csgraph import dijkstra

    # Route from whichever endpoint set (src vs tgt) has fewer unique nodes — identical on undirected graph, 2-3x faster
    n_u_src = len(np.unique(src_nodes))
    n_u_tgt = len(np.unique(tgt_nodes))
    if n_u_tgt < n_u_src:
        src_nodes, tgt_nodes = tgt_nodes, src_nodes

    by_src: dict[int, list[int]] = defaultdict(list)
    for i, s in enumerate(src_nodes):
        by_src[int(s)].append(i)

    edge_flow = np.zeros(n_master_edges, dtype=np.float64)
    trip_dist = np.full(len(src_nodes), np.inf, dtype=np.float64)
    unique_srcs = list(by_src.keys())

    for start in range(0, len(unique_srcs), 128):
        chunk = unique_srcs[start : start + 128]
        d_mat, pred_mat = dijkstra(
            mat, directed=False, indices=chunk, limit=limit_m, return_predecessors=True
        )
        for row_i, src in enumerate(chunk):
            preds = pred_mat[row_i]
            d_row = d_mat[row_i]
            for r_idx in by_src[src]:
                tgt = int(tgt_nodes[r_idx])
                d_val = float(d_row[tgt])
                if not np.isfinite(d_val):
                    continue
                trip_dist[r_idx] = d_val
                if max_dist_m is not None and d_val > float(max_dist_m[r_idx]):
                    continue
                w = float(weights[r_idx])
                cur = tgt
                while cur != src and cur >= 0:
                    prev = int(preds[cur])
                    if prev < 0:
                        break
                    eid = pair_to_eid.get((prev, cur) if prev < cur else (cur, prev))
                    if eid is not None:
                        edge_flow[eid] += w
                    cur = prev

    return edge_flow, trip_dist


def build_everyday_gravity_pairs(
    cfg: StudyConfig,
    bundle: NetworkBundle,
    austin_geom,
    *,
    everyday_max_m: float = 4828.03,
) -> tuple[list[int], list[int], list[float]]:
    """Gravity-modelled everyday trips from populated blocks to nearby destinations.

    Returns ``(origin_node_idx, destination_node_idx, trips)``: each populated block (30+ residents) sends
    its residents to up to 12 of the 1,500 heaviest destinations within ``everyday_max_m``, in proportion
    to destination weight and exp(-distance / 1.8 km).
    """
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    blocks = blocks[shapely.within(blocks.geometry.centroid.to_numpy(), austin_geom)].copy()
    blocks = blocks[blocks["POP20"] >= 30].reset_index(drop=True)
    b_nidx, _ = bundle.snap_points(blocks, max_dist_m=350.0)
    blocks["node_idx"] = b_nidx
    blocks = blocks[blocks["node_idx"] >= 0]
    b_cent = blocks.geometry.centroid
    blocks["x"] = b_cent.x.to_numpy()
    blocks["y"] = b_cent.y.to_numpy()
    orig = blocks.groupby("node_idx", as_index=False).agg(pop=("POP20", "sum"), x=("x", "mean"), y=("y", "mean"))

    dests = gpd.read_parquet(cfg.processed_dir / "austin_destinations.parquet").to_crs(cfg.metric_crs)
    dests = dests[shapely.within(dests.geometry.to_numpy(), austin_geom)].copy()
    d_nidx, _ = bundle.snap_points(dests, max_dist_m=350.0)
    dests["node_idx"] = d_nidx
    dests = dests[dests["node_idx"] >= 0]
    dests["x"] = dests.geometry.x.to_numpy()
    dests["y"] = dests.geometry.y.to_numpy()
    d_agg = (
        dests.groupby("node_idx", as_index=False)
        .agg(weight=("weight", "sum"), x=("x", "mean"), y=("y", "mean"))
        .sort_values("weight", ascending=False)
        .head(1500)
        .reset_index(drop=True)
    )

    d_tree = cKDTree(d_agg[["x", "y"]].to_numpy())
    o_xy = orig[["x", "y"]].to_numpy()
    o_nodes = orig["node_idx"].to_numpy()
    o_pop = orig["pop"].to_numpy(dtype=np.float64)
    d_nodes = d_agg["node_idx"].to_numpy()
    d_wt = d_agg["weight"].to_numpy(dtype=np.float64)

    dists_k, idxs_k = d_tree.query(o_xy, k=min(12, len(d_agg)), distance_upper_bound=everyday_max_m, workers=-1)
    ev_src, ev_tgt, ev_w = [], [], []
    for i in range(len(orig)):
        row_d = dists_k[i]
        row_idx = idxs_k[i]
        valid = np.isfinite(row_d) & (row_idx < len(d_agg)) & (row_d >= 150.0)
        if not valid.any():
            continue
        dd = row_d[valid]
        ii = row_idx[valid]
        raw_g = d_wt[ii] * np.exp(-dd / 1800.0)
        probs = raw_g / raw_g.sum()
        trips = o_pop[i] * probs
        for t_idx, tr in zip(ii, trips):
            if d_nodes[t_idx] != o_nodes[i]:
                ev_src.append(int(o_nodes[i]))
                ev_tgt.append(int(d_nodes[t_idx]))
                ev_w.append(float(tr))
    return ev_src, ev_tgt, ev_w


def run_latent_flow_analysis(
    cfg: StudyConfig,
    bundle: NetworkBundle,
    *,
    commute_max_m: float = 4828.03,   # 3.0 miles straight-line (standard bike)
    ebike_max_m: float = 8046.72,     # 5.0 miles straight-line (e-bike)
    everyday_max_m: float = 4828.03,  # 3.0 miles everyday non-work trips
    force: bool = False,
) -> dict[str, Path]:
    """Compute edge-level latent demand, Graph B detour penalties, and missed arterial corridors."""
    from scipy.sparse.csgraph import dijkstra

    out_dir = cfg.outputs_dir / "missing_links"
    out_dir.mkdir(parents=True, exist_ok=True)
    edges_out = out_dir / "austin_edges_with_latent_flow.parquet"

    routed_from = ("austin_network_edges.parquet", "austin_destinations.parquet", "lodes_short_od_austin.parquet")
    if not force and is_current(edges_out, *(cfg.processed_dir / f for f in routed_from)):
        print(f"\n[Module 3] Reusing cached routed flows from {edges_out.name} (pass force=True to recompute)...")
        edges = gpd.read_parquet(edges_out)
    else:
        print("\n[Module 3] Running Mode-Agnostic Latent Demand Routing & Missed Arterial Analysis...")
        austin = load_austin_boundary(cfg, include_limited_purpose=False)
        austin_geom = austin.geometry.iloc[0]
        shapely.prepare(austin_geom)

        mat_c, pair_to_eid_c = bundle.build_csr_matrix(bundle.edges["is_traversable_ideal"])
        mat_b, _ = bundle.build_csr_matrix(calm_edges(bundle.edges, "lts_planned"))
        n_master_edges = len(bundle.edges)

        # --- 1. LODES8 2024 Short Commutes ---
        lodes = pd.read_parquet(cfg.processed_dir / "lodes_short_od_austin.parquet")
        h_in = shapely.within(shapely.points(lodes["h_x"].to_numpy(), lodes["h_y"].to_numpy()), austin_geom)
        w_in = shapely.within(shapely.points(lodes["w_x"].to_numpy(), lodes["w_y"].to_numpy()), austin_geom)
        lodes = lodes[h_in | w_in].copy()

        _, h_idx = bundle.kdtree.query(lodes[["h_x", "h_y"]].to_numpy(), workers=-1)
        _, w_idx = bundle.kdtree.query(lodes[["w_x", "w_y"]].to_numpy(), workers=-1)
        lodes["h_node"] = h_idx
        lodes["w_node"] = w_idx
        lodes = lodes[lodes["h_node"] != lodes["w_node"]].copy()

        od_3mi = (
            lodes[lodes["euclid_m"] <= commute_max_m]
            .groupby(["h_node", "w_node"], as_index=False)["total_jobs"]
            .sum()
        )
        od_5mi = (
            lodes[lodes["euclid_m"] <= ebike_max_m]
            .groupby(["h_node", "w_node"], as_index=False)["total_jobs"]
            .sum()
        )
        print(f"  Routing {len(od_3mi):,} unique <=3mi LODES node-pairs ({int(od_3mi['total_jobs'].sum()):,} jobs) on Graph C...")
        flow_commute_3mi, dist_c_3mi = _accumulate_shortest_path_flows(
            mat_c,
            pair_to_eid_c,
            od_3mi["h_node"].to_numpy(),
            od_3mi["w_node"].to_numpy(),
            od_3mi["total_jobs"].to_numpy(dtype=np.float64),
            n_master_edges,
            limit_m=10000.0,
        )

        print(f"  Routing {len(od_5mi):,} unique <=5mi LODES e-bike node-pairs ({int(od_5mi['total_jobs'].sum()):,} jobs) on Graph C...")
        flow_commute_5mi, _ = _accumulate_shortest_path_flows(
            mat_c,
            pair_to_eid_c,
            od_5mi["h_node"].to_numpy(),
            od_5mi["w_node"].to_numpy(),
            od_5mi["total_jobs"].to_numpy(dtype=np.float64),
            n_master_edges,
            limit_m=15000.0,
        )

        print("  Evaluating Graph B (Planned Low-Stress) detour penalties on <=3mi LODES commutes...")
        by_src_3: dict[int, list[int]] = defaultdict(list)
        h3 = od_3mi["h_node"].to_numpy()
        w3 = od_3mi["w_node"].to_numpy()
        for i, s in enumerate(h3):
            by_src_3[int(s)].append(i)
        dist_b_3mi = np.full(len(od_3mi), np.inf, dtype=np.float64)
        srcs_3 = list(by_src_3.keys())
        for start in range(0, len(srcs_3), 128):
            chunk = srcs_3[start : start + 128]
            d_mat = dijkstra(mat_b, directed=False, indices=chunk, limit=12000.0)
            for row_i, src in enumerate(chunk):
                r_idxs = by_src_3[src]
                dist_b_3mi[r_idxs] = d_mat[row_i, w3[r_idxs]]

        od_3mi["dist_c_m"] = dist_c_3mi
        od_3mi["dist_b_m"] = dist_b_3mi
        od_3mi["detour_ratio_b_vs_c"] = np.where(
            (dist_c_3mi > 0) & np.isfinite(dist_b_3mi),
            dist_b_3mi / dist_c_3mi,
            np.inf,
        )
        valid_c = np.isfinite(dist_c_3mi) & (dist_c_3mi > 0)
        tot_j = float(od_3mi.loc[valid_c, "total_jobs"].sum())
        pct_disc_b = 100.0 * float(od_3mi.loc[valid_c & np.isinf(dist_b_3mi), "total_jobs"].sum()) / max(tot_j, 1.0)
        pct_detour_30 = 100.0 * float(od_3mi.loc[valid_c & (od_3mi["detour_ratio_b_vs_c"] >= 1.30), "total_jobs"].sum()) / max(tot_j, 1.0)
        print(f"  [detour stat] <=3mi commutes on Graph B (Planned): {pct_disc_b:.1f}% jobs disconnected (>12km), {pct_detour_30:.1f}% face >=30% detour or disconnection!")

        penalized = od_3mi[valid_c & (od_3mi["detour_ratio_b_vs_c"] >= 1.25)].copy()
        flow_penalized_commute, _ = _accumulate_shortest_path_flows(
            mat_c,
            pair_to_eid_c,
            penalized["h_node"].to_numpy(),
            penalized["w_node"].to_numpy(),
            penalized["total_jobs"].to_numpy(dtype=np.float64),
            n_master_edges,
            limit_m=10000.0,
        )

        ev_src, ev_tgt, ev_w = build_everyday_gravity_pairs(cfg, bundle, austin_geom, everyday_max_m=everyday_max_m)

        print(f"  Routing {len(ev_src):,} everyday origin->destination gravity pairs on Graph C...")
        flow_everyday, _ = _accumulate_shortest_path_flows(
            mat_c,
            pair_to_eid_c,
            np.asarray(ev_src, dtype=np.int64),
            np.asarray(ev_tgt, dtype=np.int64),
            np.asarray(ev_w, dtype=np.float64),
            n_master_edges,
            limit_m=10000.0,
        )

        edges = bundle.edges.copy()
        edges["latent_commute_3mi"] = flow_commute_3mi
        edges["latent_commute_5mi"] = flow_commute_5mi
        edges["latent_penalized_commute_3mi"] = flow_penalized_commute
        edges["latent_everyday_3mi"] = flow_everyday

        fp_mask = edges["in_austin_fp"].to_numpy()
        c_p95 = max(float(np.percentile(flow_commute_3mi[fp_mask & (flow_commute_3mi > 0)], 95)), 1.0)
        e_p95 = max(float(np.percentile(flow_everyday[fp_mask & (flow_everyday > 0)], 95)), 1.0)
        edges["latent_demand_score"] = 50.0 * np.clip(flow_commute_3mi / c_p95, 0.0, 3.0) + 50.0 * np.clip(flow_everyday / e_p95, 0.0, 3.0)

        cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs(cfg.metric_crs)
        edge_mids = gpd.GeoDataFrame(geometry=edges.geometry.centroid, crs=cfg.metric_crs)
        j_cd = gpd.sjoin(edge_mids, cd[["COUNCIL_DISTRICT", "geometry"]], how="left", predicate="intersects")
        edges["council_district"] = pd.Series(edges.index).map(j_cd.groupby(level=0)["COUNCIL_DISTRICT"].first())

        edges.to_parquet(edges_out, index=False)

    # Aggregate "Off-Limits Missed Arterials": high-stress in BOTH existing & planned, high latent flow
    missed = edges[
        edges["in_austin_fp"]
        & edges["is_traversable_ideal"]
        & (edges["lts_existing"] >= 3)
        & (edges["lts_planned"] >= 3)
        & (edges["latent_demand_score"] >= 15.0)
    ].copy()
    missed["corridor_name"] = (
        missed["name"]
        .fillna(missed["ctn_full_street_name"])
        .fillna(missed["coa_full_street_name"])
        .fillna(missed["ref"])
        .fillna("(unnamed)")
    )
    missed["agency"] = (
        missed["ctn_maintenance_agency"]
        .fillna(pd.Series(np.where(missed["txdot_hwy"].notna(), "TxDOT", "City/Local"), index=missed.index))
        .astype(str)
    )

    corridor_summary = (
        missed.groupby(["corridor_name", "council_district"], dropna=False)
        .agg(
            n_edges=("edge_id", "count"),
            unplanned_miles=("length_m", lambda s: s.sum() / 1609.344),
            max_latent_score=("latent_demand_score", "max"),
            mean_latent_score=("latent_demand_score", "mean"),
            max_commute_3mi=("latent_commute_3mi", "max"),
            max_penalized_commute=("latent_penalized_commute_3mi", "max"),
            max_everyday_3mi=("latent_everyday_3mi", "max"),
            median_speed_mph=("effective_speed_mph", "median"),
            max_obs_speed_mph=("obs_allspeed", "max"),
            median_lanes=("effective_lanes", "median"),
            max_aadt=("aadt", "max"),
            any_hin=("is_hin_combined", "any"),
            primary_agency=("agency", lambda s: s.mode().iloc[0] if len(s.mode()) else "Unknown"),
            any_existing_bike_lane=("facility_existing", lambda s: (s != "none").any()),
        )
        .reset_index()
    )
    # Require >= 0.15 mi of unplanned high-stress arterial to focus on meaningful corridors
    corridor_summary = corridor_summary[corridor_summary["unplanned_miles"] >= 0.15].copy()
    corridor_summary["corridor_priority_index"] = corridor_summary["mean_latent_score"] * np.sqrt(corridor_summary["unplanned_miles"])
    corridor_summary = corridor_summary.sort_values("corridor_priority_index", ascending=False).reset_index(drop=True)
    corridor_summary["rank"] = np.arange(1, len(corridor_summary) + 1)

    missed_pq = out_dir / "missed_offlimits_arterial_edges.parquet"
    corridors_csv = out_dir / "missed_offlimits_arterials_ranked.csv"
    missed.to_parquet(missed_pq, index=False)
    corridor_summary.to_csv(corridors_csv, index=False)

    print(f"  [saved] {len(missed):,} unplanned high-stress arterial edges ({missed['length_m'].sum()/1609.344:.1f} mi) across {len(corridor_summary):,} ranked corridors")
    return {
        "edges_latent": edges_out,
        "missed_edges": missed_pq,
        "corridors_csv": corridors_csv,
    }
