"""Secondary Variant: Neighborhood / Multi-Mile Cycling Propensity & Demand Surface.

Addresses a key realism insight: while street-level cyclist counts suffer from survivorship
bias (scary roads have zero cyclists), broad multi-mile / neighborhood-scale cycling demand
varies dramatically across Austin (e.g., dense, flat, mixed-use Central/East/North-Central
Austin vs. steep, ultra-low-density outer-ring suburban pockets).

Computes a smooth ~1.5-mile (2,400 m) catchment Cycling Propensity Index (0-100) for every
Austin block group from 5 transparent open-data pillars:
  1. Short-Trip Density (30%): 2024 Census LODES8 workers/jobs whose commute is <= 3 miles
  2. Urban & Destination Density (25%): Population + schools, groceries, parks, high-freq transit
  3. Regional Active-Travel Culture (20%): 1.5-mi smoothed ACS 2024 bike + walk + transit commute share
  4. Zero-Car / Utilitarian Need (15%): 1.5-mi smoothed ACS 2024 zero-car household share
  5. Terrain Friendliness (10%): 1.5-mi smoothed City of Austin CTN slope class (1=flat .. 5=steep)

Produces a side-by-side Secondary Variant (leaving all Main Analysis outputs untouched) for:
  - Unfunded All Ages and Abilities (AAA) Bicycle Priority Network Project Prioritization (with rank_shift vs. Main Ranking)
  - Missed Off-Limits Arterial Corridors
  - Physical Barrier Crossing Hotspots
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree

from atx_bike.config import StudyConfig
from atx_bike.spatial import load_austin_boundary


def _pct_rank_0_100(values: np.ndarray) -> np.ndarray:
    s = pd.Series(values, dtype="float64")
    return (s.rank(pct=True).fillna(0.0) * 100.0).to_numpy()


def build_neighborhood_propensity_surface(
    cfg: StudyConfig,
    *,
    catchment_radius_m: float = 2400.0,  # ~1.5 miles (multi-mile neighborhood scale)
    decay_sigma_m: float = 1200.0,       # Gaussian spatial smoothing bandwidth
) -> gpd.GeoDataFrame:
    """Build block-group level multi-mile Cycling Propensity surface across Austin Full Purpose."""
    print(f"\n[Propensity] Building {catchment_radius_m/1609.344:.1f}-mile catchment Cycling Propensity surface...")
    austin = load_austin_boundary(cfg, include_limited_purpose=False)
    austin_geom = austin.geometry.iloc[0]
    shapely.prepare(austin_geom)

    # 1. Build Austin Block Groups by dissolving 2020 Census Blocks
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    blocks["bg_geoid"] = blocks["GEOID20"].astype(str).str[:12]
    blocks["in_austin"] = shapely.within(blocks.geometry.centroid.to_numpy(), austin_geom)

    # Keep block groups intersecting/within Austin Full Purpose (plus immediate 2km halo for clean edge smoothing)
    austin_halo = austin_geom.buffer(catchment_radius_m)
    shapely.prepare(austin_halo)
    blk_halo = blocks[shapely.within(blocks.geometry.centroid.to_numpy(), austin_halo)].copy()

    # Aggregate block population and geometry to block groups
    bg_pop = blk_halo.groupby("bg_geoid", as_index=False).agg(
        pop20=("POP20", "sum"),
        in_austin=("in_austin", "any"),
    )
    bg_geom = blk_halo.dissolve(by="bg_geoid")[["geometry"]].reset_index()
    bg = gpd.GeoDataFrame(bg_pop.merge(bg_geom, on="bg_geoid"), crs=cfg.metric_crs)
    bg_cent = bg.geometry.centroid
    bg["x"] = bg_cent.x.to_numpy()
    bg["y"] = bg_cent.y.to_numpy()
    bg_xy = bg[["x", "y"]].to_numpy()

    # 2. Merge ACS 2024 5-year demographics (bike + walk + transit share, zero-car HH share)
    acs_year = int(cfg.datasets["census"]["acs_year"])
    acs = pd.read_parquet(cfg.raw_dir / "census" / f"acs5_{acs_year}_block_groups_austin.parquet")
    acs["active_transit_commuters"] = (
        acs["commute_bike"].fillna(0.0)
        + acs["commute_walk"].fillna(0.0)
        + acs["commute_transit"].fillna(0.0)
    )
    acs["active_transit_share"] = acs["active_transit_commuters"] / acs["commuters_total"].replace(0, np.nan)
    bg = bg.merge(
        acs[
            [
                "bg_geoid",
                "total_pop",
                "commuters_total",
                "commute_bike",
                "active_transit_commuters",
                "active_transit_share",
                "zero_veh_hu",
                "total_occ_hu",
                "zero_veh_share",
                "median_hh_income",
            ]
        ],
        on="bg_geoid",
        how="left",
    )

    # 3. Pillar 1: Short-Trip Density (2024 LODES8 commutes <= 3 mi — BOTH home & work ends!)
    lodes = pd.read_parquet(cfg.processed_dir / "lodes_short_od_austin.parquet")
    lodes_3mi = lodes[lodes["euclid_m"] <= 4828.03].copy()
    # Combine home ends and work ends of <=3mi commutes as spatial point demand
    pts_xy = np.vstack([lodes_3mi[["h_x", "h_y"]].to_numpy(), lodes_3mi[["w_x", "w_y"]].to_numpy()])
    pts_w = np.concatenate([lodes_3mi["total_jobs"].to_numpy(dtype=np.float64), lodes_3mi["total_jobs"].to_numpy(dtype=np.float64)])
    # Snap/aggregate to 150m grid cells for instant Gaussian kernel evaluation
    grid_x = np.round(pts_xy[:, 0] / 150.0) * 150.0
    grid_y = np.round(pts_xy[:, 1] / 150.0) * 150.0
    st_df = pd.DataFrame({"gx": grid_x, "gy": grid_y, "w": pts_w}).groupby(["gx", "gy"], as_index=False)["w"].sum()
    st_xy = st_df[["gx", "gy"]].to_numpy()
    st_w = st_df["w"].to_numpy()
    st_tree = cKDTree(st_xy)

    # 4. Pillar 2: Everyday Destination Density (Schools, Groceries, Parks, Transit Stops)
    dests = gpd.read_parquet(cfg.processed_dir / "austin_destinations.parquet").to_crs(cfg.metric_crs)
    d_xy = np.column_stack([dests.geometry.x.to_numpy(), dests.geometry.y.to_numpy()])
    d_w = dests["weight"].to_numpy(dtype=np.float64)
    d_tree = cKDTree(d_xy)

    # 5. Pillar 5: Terrain / Slope Friendliness (CoA CTN ordinal slope 1=flat .. 5=steep)
    edges = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet")
    slp_e = edges[edges["ctn_slope"].notna()][["ctn_slope", "geometry"]].copy()
    slp_c = slp_e.geometry.centroid
    slp_xy = np.column_stack([slp_c.x.to_numpy(), slp_c.y.to_numpy()])
    slp_val = pd.to_numeric(slp_e["ctn_slope"], errors="coerce").to_numpy()
    slp_tree = cKDTree(slp_xy)

    # Gaussian-weighted multi-mile catchment evaluation around every block group centroid
    bg_tree = cKDTree(bg_xy)
    bg_pop_arr = bg["pop20"].fillna(0.0).to_numpy(dtype=np.float64)
    bg_comm_arr = bg["commuters_total"].fillna(0.0).to_numpy(dtype=np.float64)
    bg_act_arr = bg["active_transit_commuters"].fillna(0.0).to_numpy(dtype=np.float64)
    bg_bike_arr = bg["commute_bike"].fillna(0.0).to_numpy(dtype=np.float64)
    bg_zveh_arr = bg["zero_veh_hu"].fillna(0.0).to_numpy(dtype=np.float64)
    bg_hu_arr = bg["total_occ_hu"].fillna(0.0).to_numpy(dtype=np.float64)

    short_trip_15mi = np.zeros(len(bg), dtype=np.float64)
    pop_dest_15mi = np.zeros(len(bg), dtype=np.float64)
    active_share_15mi = np.zeros(len(bg), dtype=np.float64)
    bike_share_15mi = np.zeros(len(bg), dtype=np.float64)
    zveh_share_15mi = np.zeros(len(bg), dtype=np.float64)
    mean_slope_15mi = np.full(len(bg), 1.38, dtype=np.float64)

    inv_2sig2 = 1.0 / (2.0 * decay_sigma_m * decay_sigma_m)

    for i in range(len(bg)):
        pt = bg_xy[i]

        # Short-trip density (Gaussian weighted <= 3mi commute ends)
        idx_st = st_tree.query_ball_point(pt, r=catchment_radius_m)
        if idx_st:
            dd2 = np.sum((st_xy[idx_st] - pt) ** 2, axis=1)
            short_trip_15mi[i] = float(np.sum(st_w[idx_st] * np.exp(-dd2 * inv_2sig2)))

        # Everyday destinations + residential pop in 1.5-mi catchment
        idx_d = d_tree.query_ball_point(pt, r=catchment_radius_m)
        dest_val = 0.0
        if idx_d:
            dd2 = np.sum((d_xy[idx_d] - pt) ** 2, axis=1)
            dest_val = float(np.sum(d_w[idx_d] * np.exp(-dd2 * inv_2sig2)))

        idx_bg = bg_tree.query_ball_point(pt, r=catchment_radius_m)
        if idx_bg:
            dd2 = np.sum((bg_xy[idx_bg] - pt) ** 2, axis=1)
            kw = np.exp(-dd2 * inv_2sig2)
            pop_val = float(np.sum(bg_pop_arr[idx_bg] * kw))
            pop_dest_15mi[i] = pop_val + dest_val * 25.0

            denom_c = float(np.sum(bg_comm_arr[idx_bg] * kw))
            if denom_c > 0:
                active_share_15mi[i] = float(np.sum(bg_act_arr[idx_bg] * kw)) / denom_c
                bike_share_15mi[i] = float(np.sum(bg_bike_arr[idx_bg] * kw)) / denom_c

            denom_h = float(np.sum(bg_hu_arr[idx_bg] * kw))
            if denom_h > 0:
                zveh_share_15mi[i] = float(np.sum(bg_zveh_arr[idx_bg] * kw)) / denom_h

        idx_sl = slp_tree.query_ball_point(pt, r=catchment_radius_m)
        if idx_sl:
            dd2 = np.sum((slp_xy[idx_sl] - pt) ** 2, axis=1)
            kw = np.exp(-dd2 * inv_2sig2)
            mean_slope_15mi[i] = float(np.sum(slp_val[idx_sl] * kw) / np.sum(kw))

    bg["short_trip_density_15mi"] = short_trip_15mi
    bg["pop_dest_density_15mi"] = pop_dest_15mi
    bg["active_transit_share_15mi"] = active_share_15mi
    bg["bike_share_15mi"] = bike_share_15mi
    bg["zero_veh_share_15mi"] = zveh_share_15mi
    bg["mean_slope_15mi"] = mean_slope_15mi

    # Restrict ranking normalization to Austin Full Purpose block groups so percentiles reflect Austin cleanly
    au_bg = bg[bg["in_austin"]].copy().reset_index(drop=True)
    au_bg["p_short_trips"] = _pct_rank_0_100(au_bg["short_trip_density_15mi"].to_numpy())
    au_bg["p_pop_dest"] = _pct_rank_0_100(au_bg["pop_dest_density_15mi"].to_numpy())
    au_bg["p_active_culture"] = _pct_rank_0_100(au_bg["active_transit_share_15mi"].to_numpy())
    au_bg["p_zero_car"] = _pct_rank_0_100(au_bg["zero_veh_share_15mi"].to_numpy())
    # Flatter terrain -> higher percentile
    au_bg["p_terrain_flat"] = _pct_rank_0_100(-au_bg["mean_slope_15mi"].to_numpy())

    # Structural (mode-agnostic) vs Combined Multi-Mile Propensity (0-100)
    au_bg["structural_propensity"] = (
        0.40 * au_bg["p_short_trips"]
        + 0.35 * au_bg["p_pop_dest"]
        + 0.15 * au_bg["p_zero_car"]
        + 0.10 * au_bg["p_terrain_flat"]
    ).round(1)

    au_bg["area_cycling_propensity"] = (
        0.30 * au_bg["p_short_trips"]
        + 0.25 * au_bg["p_pop_dest"]
        + 0.20 * au_bg["p_active_culture"]
        + 0.15 * au_bg["p_zero_car"]
        + 0.10 * au_bg["p_terrain_flat"]
    ).round(1)

    # Smooth multiplicative demand factor (0.35x in lowest-demand exurbs -> 1.35x in highest-demand urban core)
    # Ensures low-demand areas are damped meaningfully without zeroing out legitimate safety emergencies
    au_bg["propensity_multiplier"] = (0.35 + (au_bg["area_cycling_propensity"] / 100.0) * 1.00).round(3)

    # Assign Austin Council District to each block group for district-level propensity overview
    cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs(cfg.metric_crs)
    bg_pts = gpd.GeoDataFrame(geometry=au_bg.geometry.centroid, crs=cfg.metric_crs)
    j_cd = gpd.sjoin(bg_pts, cd[["COUNCIL_DISTRICT", "geometry"]], how="left", predicate="intersects")
    au_bg["council_district"] = pd.Series(au_bg.index).map(j_cd.groupby(level=0)["COUNCIL_DISTRICT"].first())

    # Tier labels in plain English
    au_bg["propensity_tier"] = pd.cut(
        au_bg["area_cycling_propensity"],
        bins=[-1, 25, 50, 75, 101],
        labels=["Low Propensity (Outer/Suburban)", "Moderate Propensity", "High Propensity", "Very High Propensity (Core/Dense)"],
    ).astype(str)

    print(f"  [propensity] Scored {len(au_bg):,} Austin block groups (1.5-mi smoothed multi-mile catchments)")
    return au_bg


def _attach_propensity(
    gdf: gpd.GeoDataFrame,
    bg_prop: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    """Attach area_cycling_propensity, propensity_multiplier, and propensity_tier via spatial join on centroids."""
    out = gdf.copy().reset_index(drop=True)
    pts = gpd.GeoDataFrame(geometry=out.geometry.centroid, crs=gdf.crs)
    cols = [
        "area_cycling_propensity",
        "structural_propensity",
        "propensity_multiplier",
        "propensity_tier",
        "short_trip_density_15mi",
        "active_transit_share_15mi",
        "mean_slope_15mi",
        "geometry",
    ]
    j = gpd.sjoin_nearest(pts, bg_prop[cols], how="left", max_distance=1500.0)
    j = j[~j.index.duplicated(keep="first")]
    for c in cols[:-1]:
        out[c] = j[c].to_numpy()
    out["area_cycling_propensity"] = out["area_cycling_propensity"].fillna(50.0)
    out["propensity_multiplier"] = out["propensity_multiplier"].fillna(0.85)
    out["propensity_tier"] = out["propensity_tier"].fillna("Moderate Propensity")
    return out


def run_propensity_secondary_variant(cfg: StudyConfig) -> dict[str, Path]:
    """Run the full Secondary Variant weighting Unfunded AAA Projects, Missed Arterials, and Barriers by Area Cycling Propensity."""
    pv_dir = cfg.outputs_dir / "propensity_variant"
    pv_dir.mkdir(parents=True, exist_ok=True)
    pub_dir = cfg.outputs_dir / "public_map"
    pub_dir.mkdir(parents=True, exist_ok=True)

    bg_prop = build_neighborhood_propensity_surface(cfg)
    bg_pq = pv_dir / "neighborhood_cycling_propensity.parquet"
    bg_gj = pub_dir / "neighborhood_cycling_propensity.geojson"
    bg_prop.to_parquet(bg_pq, index=False)

    bg_wgs = bg_prop[
        [
            "bg_geoid",
            "council_district",
            "pop20",
            "area_cycling_propensity",
            "structural_propensity",
            "propensity_multiplier",
            "propensity_tier",
            "p_short_trips",
            "p_pop_dest",
            "p_active_culture",
            "p_zero_car",
            "p_terrain_flat",
            "mean_slope_15mi",
            "geometry",
        ]
    ].to_crs("EPSG:4326")
    bg_wgs["geometry"] = bg_wgs.geometry.simplify(0.0002, preserve_topology=True)
    bg_wgs.to_file(bg_gj, driver="GeoJSON")

    # District-level propensity summary
    dist_prop = (
        bg_prop.groupby("council_district", dropna=True)
        .agg(
            block_groups=("bg_geoid", "count"),
            pop=("pop20", "sum"),
            mean_propensity=("area_cycling_propensity", "mean"),
            pop_weighted_propensity=("area_cycling_propensity", lambda s: np.average(s, weights=bg_prop.loc[s.index, "pop20"].clip(lower=1))),
            mean_short_trip_pct=("p_short_trips", "mean"),
            mean_active_culture_pct=("active_transit_share_15mi", lambda s: 100.0 * s.mean()),
            mean_slope=("mean_slope_15mi", "mean"),
        )
        .reset_index()
        .sort_values("pop_weighted_propensity", ascending=False)
    )
    dist_prop_csv = pv_dir / "district_cycling_propensity.csv"
    dist_prop.to_csv(dist_prop_csv, index=False)

    # --- 1. ALL Unbuilt AAA Bicycle Priority Network Projects (Potential + Active + Construction + On Hold) ---
    proj = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "unbuilt_aaa_projects_prioritized.parquet")
    proj = _attach_propensity(proj, bg_prop)
    proj["is_umbrella_package"] = (proj["length_miles"] >= 25.0) | proj["project_name"].astype(str).str.contains(
        "ATXWBR AAA Network|ATXWBR New AAA|Post ATXWBR AAA|ATXWBR Local Trail", case=False, na=False
    )
    status_map = {
        "Potential": "Unfunded (Potential)",
        "Active": "In Design / Theoretically Funded (Active)",
        "Construction": "Under Construction",
        "On hold": "On Hold",
    }
    proj["delivery_status"] = proj["phase"].map(status_map).fillna(proj["phase"].astype(str))

    # Multiplicative propensity-weighted score (normalized to 0-100 scale)
    proj["propensity_weighted_score"] = (
        (proj["data_priority_score"] * proj["propensity_multiplier"]) / 1.35
    ).clip(0.0, 100.0).round(1)
    proj["propensity_roi_per_mile"] = (
        proj["propensity_weighted_score"] / np.sqrt(proj["length_miles"].clip(lower=0.15))
    ).round(1)

    # A. All specific unbuilt projects (including Active / Construction / On Hold, clearly badged!)
    all_spec = proj[~proj["is_umbrella_package"]].copy()
    all_spec["all_unbuilt_main_rank"] = all_spec["data_priority_score"].rank(ascending=False, method="min").astype(int)
    all_spec["all_unbuilt_propensity_rank"] = all_spec["propensity_weighted_score"].rank(ascending=False, method="min").astype(int)
    all_spec["all_unbuilt_rank_shift"] = all_spec["all_unbuilt_main_rank"] - all_spec["all_unbuilt_propensity_rank"]

    # B. Strictly Unfunded (Potential) specific projects (preserved for unfunded-only prioritization)
    pot_mask = all_spec["phase"] == "Potential"
    all_spec["unfunded_main_rank"] = pd.NA
    all_spec["unfunded_propensity_rank"] = pd.NA
    all_spec.loc[pot_mask, "unfunded_main_rank"] = (
        all_spec.loc[pot_mask, "data_priority_score"].rank(ascending=False, method="min").astype(int)
    )
    all_spec.loc[pot_mask, "unfunded_propensity_rank"] = (
        all_spec.loc[pot_mask, "propensity_weighted_score"].rank(ascending=False, method="min").astype(int)
    )

    all_sorted = all_spec.sort_values("propensity_weighted_score", ascending=False).reset_index(drop=True)
    all_pq = pv_dir / "all_unbuilt_aaa_propensity_variant.parquet"
    all_csv = pv_dir / "all_unbuilt_aaa_propensity_variant.csv"
    all_sorted.to_parquet(all_pq, index=False)
    all_sorted.drop(columns=["geometry"]).to_csv(all_csv, index=False)

    # Backward-compatible unfunded-only table
    pot = all_spec[pot_mask].copy()
    pot["main_rank_specific"] = pot["unfunded_main_rank"].astype(int)
    pot["propensity_rank_specific"] = pot["unfunded_propensity_rank"].astype(int)
    pot["rank_shift"] = pot["main_rank_specific"] - pot["propensity_rank_specific"]

    pot_sorted = pot.sort_values("propensity_weighted_score", ascending=False).reset_index(drop=True)
    proj_pq = pv_dir / "unfunded_aaa_propensity_variant.parquet"
    proj_csv = pv_dir / "unfunded_aaa_propensity_variant.csv"
    pot_sorted.to_parquet(proj_pq, index=False)
    pot_sorted.drop(columns=["geometry"]).to_csv(proj_csv, index=False)

    # --- 2. Physical Barriers: Main vs. Propensity-Weighted Secondary Variant ---
    hot = gpd.read_parquet(cfg.outputs_dir / "missing_links" / "barrier_crossing_hotspots.parquet")
    hot = _attach_propensity(hot, bg_prop)
    hot["main_rank"] = hot["rank"]
    hot["propensity_weighted_impact"] = (hot["total_impact_score"] * hot["propensity_multiplier"]).round(1)
    hot = hot.sort_values("propensity_weighted_impact", ascending=False).reset_index(drop=True)
    hot["propensity_rank"] = np.arange(1, len(hot) + 1)
    hot["rank_shift"] = hot["main_rank"] - hot["propensity_rank"]
    hot_csv = pv_dir / "barriers_propensity_variant.csv"
    hot.drop(columns=["geometry"]).to_csv(hot_csv, index=False)

    # --- 3. Missed Off-Limits Arterials: Main vs. Propensity-Weighted Secondary Variant ---
    missed_e = gpd.read_parquet(cfg.outputs_dir / "missing_links" / "missed_offlimits_arterial_edges.parquet")
    missed_e = _attach_propensity(missed_e, bg_prop)
    missed_e["corridor_name"] = (
        missed_e["name"]
        .fillna(missed_e["ctn_full_street_name"])
        .fillna(missed_e["coa_full_street_name"])
        .fillna(missed_e["ref"])
        .fillna("(unnamed)")
    )
    art = (
        missed_e[missed_e["corridor_name"] != "(unnamed)"]
        .groupby(["corridor_name", "council_district"], dropna=False)
        .agg(
            unplanned_miles=("length_m", lambda s: s.sum() / 1609.344),
            mean_latent_score=("latent_demand_score", "mean"),
            area_propensity=("area_cycling_propensity", "mean"),
            propensity_mult=("propensity_multiplier", "mean"),
            propensity_tier=("propensity_tier", lambda s: s.mode().iloc[0] if len(s.mode()) else ""),
            median_speed_mph=("effective_speed_mph", "median"),
            any_hin=("is_hin_combined", "any"),
        )
        .reset_index()
    )
    art = art[art["unplanned_miles"] >= 0.15].copy()
    art["main_priority"] = art["mean_latent_score"] * np.sqrt(art["unplanned_miles"])
    art["propensity_priority"] = art["main_priority"] * art["propensity_mult"]
    art["main_rank"] = art["main_priority"].rank(ascending=False, method="min").astype(int)
    art["propensity_rank"] = art["propensity_priority"].rank(ascending=False, method="min").astype(int)
    art["rank_shift"] = art["main_rank"] - art["propensity_rank"]
    art = art.sort_values("propensity_priority", ascending=False).reset_index(drop=True)
    art_csv = pv_dir / "missed_arterials_propensity_variant.csv"
    art.to_csv(art_csv, index=False)

    # Print crystal-clear side-by-side results!
    print("\n=== 1. Multi-Mile Cycling Propensity by Austin Council District (1.5-mi Catchment) ===")
    print(dist_prop.round(1).to_string(index=False))

    print("\n=== 2. TOP 15 UNFUNDED AAA PROJECTS — PROPENSITY-WEIGHTED SECONDARY VARIANT ===")
    cols = [
        "propensity_rank_specific",
        "main_rank_specific",
        "rank_shift",
        "project_name",
        "council_district",
        "length_miles",
        "area_cycling_propensity",
        "propensity_weighted_score",
        "data_priority_score",
        "city_scenario3_score",
    ]
    print(pot_sorted[cols].head(15).round(1).to_string(index=False))

    print("\n=== 3. BIGGEST DROPPERS (High in Main Model, Damped Down by Low Area Cycling Propensity) ===")
    droppers = pot_sorted[pot_sorted["main_rank_specific"] <= 40].sort_values("rank_shift", ascending=True)
    print(droppers[cols].head(10).round(1).to_string(index=False))

    print("\n=== 4. BIGGEST RISERS (Jump Up Once Multi-Mile Area Cycling Demand Is Weighted) ===")
    risers = pot_sorted[pot_sorted["propensity_rank_specific"] <= 40].sort_values("rank_shift", ascending=False)
    print(risers[cols].head(10).round(1).to_string(index=False))

    print("\n=== 5. TOP 12 MISSED 'OFF-LIMITS' ARTERIALS — PROPENSITY-WEIGHTED VARIANT ===")
    print(art[["propensity_rank", "main_rank", "rank_shift", "corridor_name", "council_district", "unplanned_miles", "area_propensity", "mean_latent_score", "any_hin"]].head(12).round(1).to_string(index=False))

    return {
        "bg_propensity": bg_pq,
        "bg_geojson": bg_gj,
        "district_propensity": dist_prop_csv,
        "projects_variant": proj_csv,
        "barriers_variant": hot_csv,
        "arterials_variant": art_csv,
    }
