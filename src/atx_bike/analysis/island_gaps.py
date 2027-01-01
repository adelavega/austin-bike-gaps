"""Module 2: Small High-Leverage Gaps & Low-Stress Island Bottlenecks.

Finds short high-stress (LTS 3-4) roadway chains (<= 600 m) whose conversion to low-stress
bridges two distinct populated/job-bearing low-stress islands. Computes this for BOTH:
1. Remaining gaps even AFTER Austin's planned network (Graph B) -> true missing small links.
2. Existing network gaps (Graph A) -> highest-ROI quick wins per 100 meters.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import igraph as ig
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree
from shapely.ops import linemerge

from atx_bike.config import StudyConfig
from atx_bike.network.graphs import NetworkBundle, calm_edges
from atx_bike.spatial import load_austin_boundary


def _node_activity_weights(cfg: StudyConfig, bundle: NetworkBundle) -> tuple[np.ndarray, np.ndarray]:
    """Return arrays (pop_per_node, jobs_per_node) aligned to bundle.nodes index."""
    austin = load_austin_boundary(cfg, include_limited_purpose=False)
    austin_geom = austin.geometry.iloc[0]
    shapely.prepare(austin_geom)

    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    blocks = blocks[shapely.within(blocks.geometry.centroid.to_numpy(), austin_geom)].copy()
    blocks["geoid20"] = blocks["GEOID20"].astype(str)
    wac_path = cfg.raw_dir / "census" / f"lodes_wac_{cfg.datasets['census']['lodes_year']}_austin.parquet"
    wac = pd.read_parquet(wac_path, columns=["geoid20", "workplace_jobs"])
    blocks = blocks.merge(wac, on="geoid20", how="left")
    blocks["workplace_jobs"] = blocks["workplace_jobs"].fillna(0.0)

    n_idx, _ = bundle.snap_points(blocks, max_dist_m=400.0)
    valid = n_idx >= 0
    n_nodes = len(bundle.nodes)
    pop_node = np.zeros(n_nodes, dtype=np.float64)
    jobs_node = np.zeros(n_nodes, dtype=np.float64)
    np.add.at(pop_node, n_idx[valid], blocks["POP20"].fillna(0.0).to_numpy()[valid])
    np.add.at(jobs_node, n_idx[valid], blocks["workplace_jobs"].to_numpy()[valid])
    return pop_node, jobs_node


def _find_short_island_bridges(
    cfg: StudyConfig,
    bundle: NetworkBundle,
    *,
    lts_col: str,
    pop_node: np.ndarray,
    jobs_node: np.ndarray,
    max_gap_length_m: float = 600.0,
    min_smaller_island_activity: float = 200.0,
) -> gpd.GeoDataFrame:
    """Identify short contiguous high-stress edge chains connecting >= 2 distinct populated low-stress islands."""
    edges = bundle.edges
    low_mask = calm_edges(edges, lts_col)
    g_low = bundle.build_igraph(low_mask, enforce_signalized_arterial_crossings=False)
    comps = g_low.connected_components()
    comp_id = np.asarray(comps.membership)

    # Compute total pop & jobs in each low-stress island
    comp_pop = pd.Series(pop_node).groupby(comp_id).sum().to_dict()
    comp_jobs = pd.Series(jobs_node).groupby(comp_id).sum().to_dict()
    comp_act = {k: comp_pop.get(k, 0.0) + comp_jobs.get(k, 0.0) for k in comp_pop}

    # Nodes that belong to a meaningful low-stress island (activity >= min_smaller_island_activity)
    # Also allow nodes on any low-stress edge so boundary junctions are accurately detected
    low_edge_nodes = set(edges.loc[low_mask, "u"]).union(set(edges.loc[low_mask, "v"]))
    low_node_indices = {bundle.node_id_to_idx[n] for n in low_edge_nodes if n in bundle.node_id_to_idx}

    # Extract high-stress non-freeway edges inside Austin Full Purpose
    hs_mask = (
        (edges[lts_col] >= 3)
        & edges["is_traversable_ideal"]
        & edges["in_austin_fp"]
    )
    hs_edges = edges.loc[hs_mask].copy()
    hs_edges["u_idx"] = hs_edges["u"].map(bundle.node_id_to_idx)
    hs_edges["v_idx"] = hs_edges["v"].map(bundle.node_id_to_idx)
    hs_edges = hs_edges.dropna(subset=["u_idx", "v_idx"]).copy()
    hs_edges["u_idx"] = hs_edges["u_idx"].astype(int)
    hs_edges["v_idx"] = hs_edges["v_idx"].astype(int)

    # First: direct 1-edge bridges (single high-stress edge whose endpoints sit in two different islands!)
    direct_rows = []
    # Also build a graph of short high-stress segments (<= max_gap_length_m) to detect 2-3 edge short gaps
    # where intermediate nodes are purely high-stress intersections
    hs_short = hs_edges[hs_edges["length_m"] <= max_gap_length_m].copy()

    # Build adjacency of high-stress edges ONLY through non-low-stress interior nodes so gaps terminate at low-stress junctions
    # First inspect every individual high-stress edge whose two endpoints belong to different populated islands
    for row in hs_short.itertuples(index=False):
        cu = int(comp_id[row.u_idx])
        cv = int(comp_id[row.v_idx])
        if cu == cv:
            continue
        act_u = comp_act.get(cu, 0.0)
        act_v = comp_act.get(cv, 0.0)
        smaller = min(act_u, act_v)
        if smaller < min_smaller_island_activity:
            continue
        larger = max(act_u, act_v)
        # Bridging value: unlocking the smaller island into the larger island (harmonic-like / geometric synergy)
        unlock_score = np.sqrt(act_u * act_v) / max(row.length_m / 100.0, 0.5)
        street = row.name or row.ctn_full_street_name or row.coa_full_street_name or row.ref or "(unnamed)"
        agency = row.ctn_maintenance_agency or row.txdot_rdway_maint_agcy or ("TxDOT" if pd.notna(row.txdot_hwy) else "City/Local")
        direct_rows.append(
            {
                "gap_type": "single_segment_bridge",
                "edge_id": row.edge_id,
                "osm_id": row.osm_id,
                "street_name": str(street),
                "highway": row.highway,
                "length_m": float(row.length_m),
                "lts_existing": int(row.lts_existing),
                "lts_planned": int(row.lts_planned),
                "is_planned_aaa": bool(row.is_planned_aaa),
                "facility_existing": row.facility_existing,
                "facility_planned": row.facility_planned,
                "effective_speed_mph": float(row.effective_speed_mph),
                "obs_allspeed": float(row.obs_allspeed) if pd.notna(row.obs_allspeed) else np.nan,
                "effective_lanes": float(row.effective_lanes),
                "aadt": float(row.aadt) if pd.notna(row.aadt) else np.nan,
                "maintenance_agency": str(agency),
                "is_hin_combined": bool(row.is_hin_combined),
                "island_a_id": min(cu, cv),
                "island_b_id": max(cu, cv),
                "island_a_pop": float(comp_pop.get(min(cu, cv), 0.0)),
                "island_b_pop": float(comp_pop.get(max(cu, cv), 0.0)),
                "island_a_jobs": float(comp_jobs.get(min(cu, cv), 0.0)),
                "island_b_jobs": float(comp_jobs.get(max(cu, cv), 0.0)),
                "smaller_island_activity": float(smaller),
                "larger_island_activity": float(larger),
                "unlock_score_per_100m": float(unlock_score),
                "geometry": row.geometry,
            }
        )

    # Second: multi-edge short high-stress chains (up to max_gap_length_m) connecting two islands across 1-3 intermediate arterial nodes
    # Find shortest path between distinct low-stress islands over high-stress edges ONLY
    hs_graph = ig.Graph(
        n=len(bundle.nodes),
        edges=list(zip(hs_edges["u_idx"].tolist(), hs_edges["v_idx"].tolist())),
        directed=False,
    )
    hs_graph.es["weight"] = hs_edges["length_m"].tolist()
    hs_graph.es["edge_id"] = hs_edges["edge_id"].tolist()
    edge_lookup = hs_edges.set_index("edge_id")

    # Nodes touching both a high-stress edge AND a populated low-stress island
    hs_nodes = set(hs_edges["u_idx"]).union(set(hs_edges["v_idx"]))
    portal_nodes = [
        n for n in hs_nodes
        if n in low_node_indices and comp_act.get(int(comp_id[n]), 0.0) >= min_smaller_island_activity
    ]
    # Use multi-source bounded search: for each high-stress connected component, check shortest bridges between portal islands
    seen_island_pairs = {(r["island_a_id"], r["island_b_id"]) for r in direct_rows}

    # Build fast spatial neighbor lookup among portal nodes within max_gap_length_m
    if portal_nodes:
        p_arr = np.array(portal_nodes, dtype=np.int64)
        p_xy = bundle.node_xy[p_arr]
        p_tree = cKDTree(p_xy)
        cand_pairs = p_tree.query_pairs(r=max_gap_length_m)
        # Group by source portal node for island pairs not already directly bridged
        best_chain: dict[tuple[int, int], tuple[float, int, int]] = {}
        for i, j in cand_pairs:
            nu, nv = int(p_arr[i]), int(p_arr[j])
            cu, cv = int(comp_id[nu]), int(comp_id[nv])
            if cu == cv:
                continue
            key = (min(cu, cv), max(cu, cv))
            if key in seen_island_pairs:
                continue
            eu = float(np.hypot(*(p_xy[i] - p_xy[j])))
            if key not in best_chain or eu < best_chain[key][0]:
                best_chain[key] = (eu, nu, nv)

        for (ca, cb), (_, nu, nv) in best_chain.items():
            path_e = hs_graph.get_shortest_paths(nu, to=nv, weights="weight", output="epath")[0]
            if not path_e or len(path_e) <= 1:
                continue
            eids = [hs_graph.es[e]["edge_id"] for e in path_e]
            sub = edge_lookup.loc[eids]
            total_len = float(sub["length_m"].sum())
            if total_len > max_gap_length_m:
                continue
            act_a = comp_act.get(ca, 0.0)
            act_b = comp_act.get(cb, 0.0)
            smaller = min(act_a, act_b)
            unlock_score = np.sqrt(act_a * act_b) / max(total_len / 100.0, 0.5)
            names = [str(x) for x in sub["name"].dropna().unique()][:2]
            street = " / ".join(names) if names else "(unnamed)"
            agencies = [str(x) for x in sub["ctn_maintenance_agency"].dropna().unique()]
            agency = agencies[0] if agencies else ("TxDOT" if sub["txdot_hwy"].notna().any() else "City/Local")
            geom = linemerge(list(sub.geometry))
            direct_rows.append(
                {
                    "gap_type": f"multi_segment_chain ({len(eids)} segs)",
                    "edge_id": int(eids[0]),
                    "osm_id": int(sub["osm_id"].iloc[0]),
                    "street_name": street,
                    "highway": str(sub["highway"].iloc[0]),
                    "length_m": total_len,
                    "lts_existing": int(sub["lts_existing"].max()),
                    "lts_planned": int(sub["lts_planned"].max()),
                    "is_planned_aaa": bool(sub["is_planned_aaa"].all()),
                    "facility_existing": str(sub["facility_existing"].iloc[0]),
                    "facility_planned": str(sub["facility_planned"].iloc[0]),
                    "effective_speed_mph": float(sub["effective_speed_mph"].max()),
                    "obs_allspeed": float(sub["obs_allspeed"].max()) if sub["obs_allspeed"].notna().any() else np.nan,
                    "effective_lanes": float(sub["effective_lanes"].max()),
                    "aadt": float(sub["aadt"].max()) if sub["aadt"].notna().any() else np.nan,
                    "maintenance_agency": agency,
                    "is_hin_combined": bool(sub["is_hin_combined"].any()),
                    "island_a_id": ca,
                    "island_b_id": cb,
                    "island_a_pop": float(comp_pop.get(ca, 0.0)),
                    "island_b_pop": float(comp_pop.get(cb, 0.0)),
                    "island_a_jobs": float(comp_jobs.get(ca, 0.0)),
                    "island_b_jobs": float(comp_jobs.get(cb, 0.0)),
                    "smaller_island_activity": float(smaller),
                    "larger_island_activity": float(max(act_a, act_b)),
                    "unlock_score_per_100m": float(unlock_score),
                    "geometry": geom,
                }
            )

    if not direct_rows:
        return gpd.GeoDataFrame(geometry=[], crs=cfg.metric_crs)

    gdf = gpd.GeoDataFrame(direct_rows, crs=cfg.metric_crs)
    # Keep best bridge per unique island pair (avoids listing 5 parallel short connectors for the exact same pair)
    gdf = (
        gdf.sort_values(["unlock_score_per_100m", "length_m"], ascending=[False, True])
        .drop_duplicates(subset=["island_a_id", "island_b_id"], keep="first")
        .reset_index(drop=True)
    )

    # Tag Council District
    cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs(cfg.metric_crs)
    mids = gpd.GeoDataFrame(geometry=gdf.geometry.centroid, crs=cfg.metric_crs)
    j_cd = gpd.sjoin(mids, cd[["COUNCIL_DISTRICT", "geometry"]], how="left", predicate="intersects")
    gdf["council_district"] = pd.Series(gdf.index).map(j_cd.groupby(level=0)["COUNCIL_DISTRICT"].first())
    gdf["rank"] = np.arange(1, len(gdf) + 1)
    return gdf


def run_island_gaps_analysis(cfg: StudyConfig, bundle: NetworkBundle) -> dict[str, Path]:
    """Run island-bridging short gap analysis for both Graph B (remaining gaps) and Graph A (existing priority)."""
    print("\n[Module 2] Running Small High-Leverage Links & Island Bottlenecks Analysis...")
    pop_node, jobs_node = _node_activity_weights(cfg, bundle)

    gaps_b = _find_short_island_bridges(
        cfg, bundle, lts_col="lts_planned", pop_node=pop_node, jobs_node=jobs_node, max_gap_length_m=600.0
    )
    gaps_a = _find_short_island_bridges(
        cfg, bundle, lts_col="lts_existing", pop_node=pop_node, jobs_node=jobs_node, max_gap_length_m=600.0
    )

    out_dir = cfg.outputs_dir / "missing_links"
    out_dir.mkdir(parents=True, exist_ok=True)
    b_pq = out_dir / "island_gaps_remaining_after_plan.parquet"
    b_csv = out_dir / "island_gaps_remaining_after_plan.csv"
    a_pq = out_dir / "island_gaps_existing_priority.parquet"
    a_csv = out_dir / "island_gaps_existing_priority.csv"

    gaps_b.to_parquet(b_pq, index=False)
    gaps_b.drop(columns=["geometry"]).to_csv(b_csv, index=False)
    gaps_a.to_parquet(a_pq, index=False)
    gaps_a.drop(columns=["geometry"]).to_csv(a_csv, index=False)

    print(f"  [saved] Remaining post-plan short island gaps (Graph B): {len(gaps_b):,}")
    print(f"  [saved] Existing short island gaps (Graph A): {len(gaps_a):,} (planned AAA: {int(gaps_a['is_planned_aaa'].sum()) if len(gaps_a) else 0})")
    return {"remaining_b": b_pq, "remaining_b_csv": b_csv, "existing_a": a_pq, "existing_a_csv": a_csv}
