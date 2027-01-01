"""Module 1: Physical Barrier & Circuity Analysis (creeks, highways, rail, cul-de-sacs).

Finds nearby populated/job-bearing Austin blocks (120m - 800m straight-line) that suffer
extreme detours or complete disconnection even AFTER Austin's planned AAA bike network (Graph B).
Distinguishes true physical barriers (no direct road/bridge even on Graph C) from stress-only
barriers (a direct road exists, but stays LTS 3-4 in the plan), and clusters desire lines into
distinct candidate crossing hotspots tagged by barrier type, Council District, and plan status.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point
from sklearn.cluster import DBSCAN

from atx_bike.config import StudyConfig
from atx_bike.network.graphs import NetworkBundle, calm_edges
from atx_bike.spatial import load_austin_boundary


def _tag_barriers_and_plans(
    cfg: StudyConfig,
    lines_gdf: gpd.GeoDataFrame,
    edges: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    """Tag each candidate crossing line with intersected barriers and nearby planned trails/AAA."""
    out = lines_gdf.copy()
    idx_series = pd.Series(out.index, index=out.index)

    # 1. Creeks (prefer named streams for clear labels)
    creeks = gpd.read_parquet(cfg.raw_dir / "coa" / "creeks.parquet").to_crs(cfg.metric_crs)
    named_creeks = creeks[creeks["STREAM_NAME"].notna()].copy()
    j_creek = gpd.sjoin(out[["geometry"]], named_creeks[["STREAM_NAME", "WATERSHED_NAME", "geometry"]], how="left", predicate="intersects")
    creek_name = j_creek.groupby(level=0)["STREAM_NAME"].first()
    watershed = j_creek.groupby(level=0)["WATERSHED_NAME"].first()
    out["crosses_creek"] = idx_series.map(creek_name).notna()
    out["creek_name"] = idx_series.map(creek_name)
    out["watershed_name"] = idx_series.map(watershed)

    # 2. Lakes / Colorado River
    lakes = gpd.read_parquet(cfg.raw_dir / "coa" / "lakes.parquet").to_crs(cfg.metric_crs)
    j_lake = gpd.sjoin(out[["geometry"]], lakes[["NAME", "geometry"]], how="left", predicate="intersects")
    lake_name = j_lake.groupby(level=0)["NAME"].first()
    out["crosses_lake_river"] = idx_series.map(lake_name).notna()
    out["lake_name"] = idx_series.map(lake_name)

    # 3. Railroads
    rails = gpd.read_parquet(cfg.raw_dir / "coa" / "railroads.parquet").to_crs(cfg.metric_crs)
    j_rail = gpd.sjoin(out[["geometry"]], rails[["geometry"]], how="left", predicate="intersects")
    out["crosses_railroad"] = idx_series.isin(set(j_rail.index[j_rail["index_right"].notna()]))

    # 4. Limited-access highways (motorway / trunk)
    hwys = edges[edges["highway"].isin({"motorway", "motorway_link", "trunk", "trunk_link"})][["name", "ref", "geometry"]].copy()
    hwys["hwy_label"] = hwys["ref"].fillna(hwys["name"]).fillna("Highway")
    j_hwy = gpd.sjoin(out[["geometry"]], hwys[["hwy_label", "geometry"]], how="left", predicate="intersects")
    hwy_label = j_hwy.groupby(level=0)["hwy_label"].first()
    out["crosses_highway"] = idx_series.map(hwy_label).notna()
    out["highway_name"] = idx_series.map(hwy_label)

    # Primary barrier classification
    def _primary_barrier(r) -> str:
        if r["crosses_lake_river"]:
            return f"river_lake ({r['lake_name'] or 'Water'})"
        if r["crosses_highway"]:
            return f"highway ({r['highway_name']})"
        if r["crosses_railroad"] and r["crosses_creek"]:
            return f"rail+creek ({r['creek_name']})"
        if r["crosses_railroad"]:
            return "railroad"
        if r["crosses_creek"]:
            return f"creek ({r['creek_name']})"
        return "street_grid_or_culdesac"

    out["primary_barrier"] = out.apply(_primary_barrier, axis=1)

    # 5. Check if a PROPOSED/DESIGN/CONSTRUCTION Urban Trail or Planned AAA already crosses within 150m of midpoint
    mid_gdf = gpd.GeoDataFrame(geometry=out.geometry.interpolate(0.5, normalized=True), crs=cfg.metric_crs)

    ut = gpd.read_parquet(cfg.raw_dir / "coa" / "urban_trails.parquet").to_crs(cfg.metric_crs)
    ut_plan = ut[ut["BUILD_STATUS"].isin({"PROPOSED", "PROPOSED_NEEDS_UPGRADE", "DESIGN", "PRELIMINARY_ENGINEERING", "CONSTRUCTION"})].copy()
    ut_buf = gpd.GeoDataFrame({"trail_name": ut_plan["URBAN_TRAIL_NAME"], "status": ut_plan["BUILD_STATUS"]}, geometry=ut_plan.geometry.buffer(150.0), crs=cfg.metric_crs)
    j_ut = gpd.sjoin(mid_gdf, ut_buf, how="left", predicate="intersects")
    ut_hit = j_ut.groupby(level=0)["trail_name"].first()
    out["near_planned_urban_trail"] = idx_series.isin(set(j_ut.index[j_ut["index_right"].notna()]))
    out["nearby_planned_trail_name"] = idx_series.map(ut_hit)

    aaa_edges = edges[edges["is_planned_aaa"]][["geometry"]].copy()
    aaa_buf = gpd.GeoDataFrame(geometry=aaa_edges.geometry.buffer(150.0), crs=cfg.metric_crs)
    j_aaa = gpd.sjoin(mid_gdf, aaa_buf, how="left", predicate="intersects")
    out["near_planned_aaa"] = idx_series.isin(set(j_aaa.index[j_aaa["index_right"].notna()]))

    # 6. Council District
    cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs(cfg.metric_crs)
    j_cd = gpd.sjoin(mid_gdf, cd[["COUNCIL_DISTRICT", "geometry"]], how="left", predicate="intersects")
    out["council_district"] = idx_series.map(j_cd.groupby(level=0)["COUNCIL_DISTRICT"].first())

    return out


def run_barrier_circuity_analysis(
    cfg: StudyConfig,
    bundle: NetworkBundle,
    *,
    min_euclid_m: float = 120.0,
    max_euclid_m: float = 800.0,
    min_block_activity: float = 75.0,
    min_detour_ratio_planned: float = 2.5,
    cluster_eps_m: float = 250.0,
) -> dict[str, Path]:
    """Identify and cluster Austin's highest-impact physical and low-stress barrier gaps."""
    print("\n[Module 1] Running Barrier & Circuity Analysis (creeks, highways, rail, cul-de-sacs)...")
    austin = load_austin_boundary(cfg, include_limited_purpose=False)
    austin_geom = austin.geometry.iloc[0]
    shapely.prepare(austin_geom)

    # Build activity-weighted Census blocks inside Austin Full Purpose
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    blocks = blocks[shapely.within(blocks.geometry.centroid.to_numpy(), austin_geom)].copy()
    blocks["geoid20"] = blocks["GEOID20"].astype(str)

    wac_path = cfg.raw_dir / "census" / f"lodes_wac_{cfg.datasets['census']['lodes_year']}_austin.parquet"
    wac = pd.read_parquet(wac_path, columns=["geoid20", "workplace_jobs"])
    blocks = blocks.merge(wac, on="geoid20", how="left")
    blocks["workplace_jobs"] = blocks["workplace_jobs"].fillna(0.0)
    blocks["activity"] = blocks["POP20"].fillna(0.0) + blocks["workplace_jobs"]

    active = blocks[blocks["activity"] >= min_block_activity].reset_index(drop=True)
    node_idx, snap_dist = bundle.snap_points(active, max_dist_m=300.0)
    active["node_idx"] = node_idx
    active = active[active["node_idx"] >= 0].reset_index(drop=True)

    # Deduplicate blocks snapping to the same network node by summing activity
    cent = active.geometry.centroid
    active["x"] = cent.x.to_numpy()
    active["y"] = cent.y.to_numpy()
    nodes_act = (
        active.groupby("node_idx", as_index=False)
        .agg(
            pop=("POP20", "sum"),
            jobs=("workplace_jobs", "sum"),
            activity=("activity", "sum"),
            x=("x", "mean"),
            y=("y", "mean"),
        )
    )
    print(f"  Active Austin activity nodes (>={int(min_block_activity)} pop+jobs): {len(nodes_act):,}")

    # Find all nearby pairs within [min_euclid_m, max_euclid_m]
    xy = nodes_act[["x", "y"]].to_numpy()
    tree = cKDTree(xy)
    raw_pairs = np.array(list(tree.query_pairs(r=max_euclid_m)), dtype=np.int64)
    dx = xy[raw_pairs[:, 0], 0] - xy[raw_pairs[:, 1], 0]
    dy = xy[raw_pairs[:, 0], 1] - xy[raw_pairs[:, 1], 1]
    euclid = np.hypot(dx, dy)
    keep = euclid >= min_euclid_m
    pairs = raw_pairs[keep]
    euclid = euclid[keep]
    print(f"  Candidate nearby block pairs ({int(min_euclid_m)}m-{int(max_euclid_m)}m): {len(pairs):,}")

    # Group target indices by source index for super-fast batched igraph Dijkstra queries
    by_src: dict[int, list[int]] = defaultdict(list)
    for pair_i, (a, b) in enumerate(pairs):
        by_src[int(a)].append(pair_i)

    from scipy.sparse.csgraph import dijkstra

    mat_a, _ = bundle.build_csr_matrix(calm_edges(bundle.edges, "lts_existing"))
    mat_b, _ = bundle.build_csr_matrix(calm_edges(bundle.edges, "lts_planned"))
    mat_c, _ = bundle.build_csr_matrix(bundle.edges["is_traversable_ideal"])

    n_idx_arr = nodes_act["node_idx"].to_numpy()
    src_locals = list(by_src.keys())

    def _batch_distances(mat, limit_m: float = 6000.0) -> np.ndarray:
        dists = np.full(len(pairs), np.inf, dtype=np.float64)
        # Process in chunks of 256 sources to keep peak RAM tiny while maximizing C speed
        for start in range(0, len(src_locals), 256):
            chunk_srcs = src_locals[start : start + 256]
            src_nodes = [int(n_idx_arr[s]) for s in chunk_srcs]
            d_mat = dijkstra(mat, directed=False, indices=src_nodes, limit=limit_m)
            for row_i, s_loc in enumerate(chunk_srcs):
                p_idxs = by_src[s_loc]
                tgt_nodes = n_idx_arr[pairs[p_idxs, 1]]
                dists[p_idxs] = d_mat[row_i, tgt_nodes]
        return dists

    dist_a = _batch_distances(mat_a, limit_m=6000.0)
    dist_b = _batch_distances(mat_b, limit_m=6000.0)
    dist_c = _batch_distances(mat_c, limit_m=6000.0)

    ratio_a = dist_a / euclid
    ratio_b = dist_b / euclid
    ratio_c = dist_c / euclid

    severe_mask = (ratio_b >= min_detour_ratio_planned) | np.isinf(dist_b)
    idx_sel = np.where(severe_mask)[0]
    print(f"  Severe post-plan circuity pairs (ratio_B >= {min_detour_ratio_planned}x or disconnected): {len(idx_sel):,}")

    a_loc = pairs[idx_sel, 0]
    b_loc = pairs[idx_sel, 1]
    act_a = nodes_act["activity"].to_numpy()[a_loc]
    act_b = nodes_act["activity"].to_numpy()[b_loc]
    # Geometric mean of both endpoints avoids one giant downtown block dominating quiet edges
    pair_gravity = np.sqrt(act_a * act_b)
    # Cap infinite detour at 5,000 m for scoring stability
    detour_added_b = np.where(np.isinf(dist_b[idx_sel]), 5000.0, np.clip(dist_b[idx_sel] - euclid[idx_sel], 0.0, 5000.0))
    impact_score = pair_gravity * (detour_added_b / 1000.0)

    lines = [
        LineString([(xy[i, 0], xy[i, 1]), (xy[j, 0], xy[j, 1])])
        for i, j in zip(a_loc, b_loc)
    ]
    pair_gdf = gpd.GeoDataFrame(
        {
            "src_node_idx": n_idx_arr[a_loc],
            "tgt_node_idx": n_idx_arr[b_loc],
            "activity_a": act_a,
            "activity_b": act_b,
            "pair_gravity": pair_gravity,
            "euclid_m": euclid[idx_sel],
            "dist_a_m": np.where(np.isinf(dist_a[idx_sel]), np.nan, dist_a[idx_sel]),
            "dist_b_m": np.where(np.isinf(dist_b[idx_sel]), np.nan, dist_b[idx_sel]),
            "dist_c_m": np.where(np.isinf(dist_c[idx_sel]), np.nan, dist_c[idx_sel]),
            "ratio_b": np.where(np.isinf(ratio_b[idx_sel]), 99.0, ratio_b[idx_sel]),
            "ratio_c": np.where(np.isinf(ratio_c[idx_sel]), 99.0, ratio_c[idx_sel]),
            "disconnected_b": np.isinf(dist_b[idx_sel]),
            "is_physical_barrier": (ratio_c[idx_sel] >= 2.2) | np.isinf(dist_c[idx_sel]),
            "impact_score": impact_score,
        },
        geometry=lines,
        crs=cfg.metric_crs,
    )

    # Cluster overlapping desire-line midpoints into distinct missing crossing locations
    mids = pair_gdf.geometry.interpolate(0.5, normalized=True)
    mid_xy = np.column_stack([mids.x.to_numpy(), mids.y.to_numpy()])
    labels = DBSCAN(eps=cluster_eps_m, min_samples=1).fit_predict(mid_xy)
    pair_gdf["cluster_id"] = labels

    # Pick representative line (highest impact_score) per cluster and aggregate cluster metrics
    rep_idx = pair_gdf.groupby("cluster_id")["impact_score"].idxmax()
    reps = pair_gdf.loc[rep_idx].copy().set_index("cluster_id")
    agg = pair_gdf.groupby("cluster_id").agg(
        n_severed_pairs=("impact_score", "count"),
        total_impact_score=("impact_score", "sum"),
        median_euclid_m=("euclid_m", "median"),
        median_dist_b_m=("dist_b_m", "median"),
        median_ratio_b=("ratio_b", "median"),
        median_ratio_c=("ratio_c", "median"),
        pct_physical_barrier=("is_physical_barrier", "mean"),
        pct_disconnected_b=("disconnected_b", "mean"),
    )
    hotspots = gpd.GeoDataFrame(reps[["euclid_m", "dist_b_m", "dist_c_m", "activity_a", "activity_b", "geometry"]].join(agg), crs=cfg.metric_crs).reset_index()
    hotspots["barrier_mechanism"] = np.where(
        hotspots["pct_physical_barrier"] >= 0.5,
        "physical_no_connection",
        "stress_only_unplanned_bridge_or_arterial",
    )

    hotspots = _tag_barriers_and_plans(cfg, hotspots, bundle.edges)
    hotspots["is_planning_blind_spot"] = (~hotspots["near_planned_urban_trail"]) & (~hotspots["near_planned_aaa"])
    hotspots = hotspots.sort_values("total_impact_score", ascending=False).reset_index(drop=True)
    hotspots["rank"] = np.arange(1, len(hotspots) + 1)

    out_dir = cfg.outputs_dir / "missing_links"
    out_dir.mkdir(parents=True, exist_ok=True)
    pairs_out = out_dir / "barrier_circuity_pairs.parquet"
    hotspots_out = out_dir / "barrier_crossing_hotspots.parquet"
    hotspots_csv = out_dir / "barrier_crossing_hotspots.csv"

    pair_gdf.to_parquet(pairs_out, index=False)
    hotspots.to_parquet(hotspots_out, index=False)
    hotspots.drop(columns=["geometry"]).to_csv(hotspots_csv, index=False)

    n_phys = int((hotspots["barrier_mechanism"] == "physical_no_connection").sum())
    n_blind = int(hotspots["is_planning_blind_spot"].sum())
    print(f"  [saved] {len(hotspots):,} distinct barrier hotspots ({n_phys:,} physical non-existent links; {n_blind:,} outside planned trails/AAA)")
    return {"pairs": pairs_out, "hotspots": hotspots_out, "csv": hotspots_csv}
