"""Module 4: High-Speed / Vision Zero Safety Overlay & Empirical Planning-Bias Audit.

1. Snaps 73,364 Austin Vision Zero crashes (2021-2026) to the unified network and combines with
   TxDOT 2024 Observed Operating Speeds + Vision Zero HIN + ACS 2024 equity indicators.
2. Flags roads missed in planning that show either a severe high-speed/safety problem (including
   pedestrian & motor-vehicle KSI where zero bike crashes occur due to suppression) or high equity need.
3. Directly tests the "convenience / path-dependence" hypothesis by comparing high-stress Austin
   streets UPGRADED by the Bike Plan vs. those LEFT UN-UPGRADED across prior bike facility presence,
   TxDOT vs. City jurisdiction, latent demand, observed speed, KSI crash density, and zero-car equity.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from atx_bike.config import StudyConfig


def run_safety_and_bias_analysis(cfg: StudyConfig) -> dict[str, Path]:
    """Attach Vision Zero crashes + ACS equity to latent-flow network and run planning-bias audit."""
    print("\n[Module 4] Running Vision Zero Safety, Observed Speed & Planning-Bias Audit...")
    edges_path = cfg.outputs_dir / "missing_links" / "austin_edges_with_latent_flow.parquet"
    edges = gpd.read_parquet(edges_path)

    # --- 1. Snap Vision Zero Crashes (2021-2026) to nearest network edge within 35 m ---
    vz = gpd.read_parquet(cfg.raw_dir / "coa" / "vision_zero_crashes.parquet").to_crs(cfg.metric_crs)
    if "is_deleted" in vz.columns:
        vz = vz[vz["is_deleted"].astype(str).str.lower() != "true"].copy()
    vz = vz[vz.geometry.notna() & (~vz.geometry.is_empty)].copy()
    # A crash record with a missing longitude or latitude survives the emptiness test and crashes the nearest join
    vz = vz[np.isfinite(vz.geometry.x) & np.isfinite(vz.geometry.y)].copy()

    num_cols = [
        "bicycle_death_count",
        "bicycle_serious_injury_count",
        "pedestrian_death_count",
        "pedestrian_serious_injury_count",
        "micromobility_death_count",
        "micromobility_serious_injury_count",
        "motor_vehicle_death_count",
        "motor_vehicle_serious_injury_count",
        "crash_speed_limit",
    ]
    for col in num_cols:
        if col in vz.columns:
            vz[col] = pd.to_numeric(vz[col], errors="coerce").fillna(0.0)

    vz["bike_micro_ksi"] = (
        vz["bicycle_death_count"]
        + vz["bicycle_serious_injury_count"]
        + vz["micromobility_death_count"]
        + vz["micromobility_serious_injury_count"]
    )
    vz["ped_ksi"] = vz["pedestrian_death_count"] + vz["pedestrian_serious_injury_count"]
    vz["mv_ksi"] = vz["motor_vehicle_death_count"] + vz["motor_vehicle_serious_injury_count"]
    vz["total_ksi"] = vz["bike_micro_ksi"] + vz["ped_ksi"] + vz["mv_ksi"]
    vz["is_high_speed_crash"] = (vz["crash_speed_limit"] >= 40).astype(int)

    # Spatial nearest join to traversable edges within 35m
    traversable = edges[edges["is_traversable_ideal"]][["edge_id", "geometry"]].copy()
    snapped = gpd.sjoin_nearest(
        vz[["bike_micro_ksi", "ped_ksi", "mv_ksi", "total_ksi", "is_high_speed_crash", "geometry"]],
        traversable,
        how="inner",
        max_distance=35.0,
    )
    # If a crash snapped equidistantly to multiple edges, keep first
    snapped = snapped[~snapped.index.duplicated(keep="first")]
    crash_agg = (
        snapped.groupby("edge_id")
        .agg(
            vz_crashes=("total_ksi", "count"),
            vz_bike_micro_ksi=("bike_micro_ksi", "sum"),
            vz_ped_ksi=("ped_ksi", "sum"),
            vz_mv_ksi=("mv_ksi", "sum"),
            vz_total_ksi=("total_ksi", "sum"),
            vz_high_speed_crashes=("is_high_speed_crash", "sum"),
        )
    )
    for col in crash_agg.columns:
        edges[col] = edges["edge_id"].map(crash_agg[col]).fillna(0.0)

    len_miles = (edges["length_m"] / 1609.344).clip(lower=0.05)
    edges["vz_ksi_per_mile"] = edges["vz_total_ksi"] / len_miles
    edges["vz_ped_bike_ksi_per_mile"] = (edges["vz_ped_ksi"] + edges["vz_bike_micro_ksi"]) / len_miles

    # --- 2. Speed Excess (TxDOT 2024 Observed Operating Speed vs. Posted Speed Limit) ---
    obs_ref = pd.to_numeric(edges.get("obs_allrefspeed"), errors="coerce")
    obs_all = pd.to_numeric(edges.get("obs_allspeed"), errors="coerce")
    edges["obs_speed_excess_mph"] = obs_ref - edges["effective_speed_mph"]
    edges["has_high_speed_problem"] = (
        (edges["effective_speed_mph"] >= 40)
        | (obs_all >= 40)
        | (edges["obs_speed_excess_mph"] >= 5.0)
        | (edges["vz_high_speed_crashes"] >= 5)
    )

    # --- 3. Attach ACS 2024 Equity Context via 2020 Census Blocks -> Block Groups ---
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    blocks["bg_geoid"] = blocks["GEOID20"].astype(str).str[:12]
    acs_year = int(cfg.datasets["census"]["acs_year"])
    acs = pd.read_parquet(cfg.raw_dir / "census" / f"acs5_{acs_year}_block_groups_austin.parquet")
    bg_blocks = blocks[["bg_geoid", "geometry"]].merge(
        acs[["bg_geoid", "median_hh_income", "zero_veh_share", "bike_commute_share"]],
        on="bg_geoid",
        how="left",
    )
    edge_mids = gpd.GeoDataFrame(geometry=edges.geometry.centroid, crs=cfg.metric_crs)
    j_eq = gpd.sjoin(edge_mids, bg_blocks, how="left", predicate="intersects")
    for col in ("median_hh_income", "zero_veh_share", "bike_commute_share"):
        edges[col] = pd.Series(edges.index).map(j_eq.groupby(level=0)[col].first())

    # --- 4. Unified High-Speed & Safety Blind-Spot Corridors ---
    fp_hs = edges[
        edges["in_austin_fp"]
        & edges["is_traversable_ideal"]
        & (edges["lts_existing"] >= 3)
    ].copy()
    fp_hs["is_upgraded_in_plan"] = fp_hs["lts_planned"] <= 2
    fp_hs["had_existing_facility"] = fp_hs["facility_existing"] != "none"
    fp_hs["is_txdot"] = (
        fp_hs["ctn_maintenance_agency"].fillna("").astype(str).str.contains("TXDOT", case=False)
        | fp_hs["txdot_hwy"].notna()
    )
    fp_hs["len_miles"] = fp_hs["length_m"] / 1609.344

    # High-speed / safety blind spot score on UNPLANNED high-stress roads
    unplanned = fp_hs[~fp_hs["is_upgraded_in_plan"]].copy()
    unplanned["corridor_name"] = (
        unplanned["name"]
        .fillna(unplanned["ctn_full_street_name"])
        .fillna(unplanned["coa_full_street_name"])
        .fillna(unplanned["ref"])
        .fillna("(unnamed)")
    )
    safety_corridors = (
        unplanned.groupby(["corridor_name", "council_district"], dropna=False)
        .agg(
            unplanned_miles=("len_miles", "sum"),
            total_crashes=("vz_crashes", "sum"),
            total_ksi=("vz_total_ksi", "sum"),
            ped_ksi=("vz_ped_ksi", "sum"),
            bike_micro_ksi=("vz_bike_micro_ksi", "sum"),
            mv_ksi=("vz_mv_ksi", "sum"),
            high_speed_crashes=("vz_high_speed_crashes", "sum"),
            max_obs_speed=("obs_allspeed", "max"),
            max_obs_ref_speed=("obs_allrefspeed", "max"),
            median_posted_speed=("effective_speed_mph", "median"),
            mean_latent_score=("latent_demand_score", "mean"),
            any_hin=("is_hin_combined", "any"),
            any_ped_hin=("is_hin_pedestrian", "any"),
            pct_txdot=("is_txdot", "mean"),
            mean_zero_veh_share=("zero_veh_share", "mean"),
            median_income=("median_hh_income", "median"),
        )
        .reset_index()
    )
    safety_corridors = safety_corridors[safety_corridors["unplanned_miles"] >= 0.15].copy()
    safety_corridors["ksi_per_mile"] = safety_corridors["total_ksi"] / safety_corridors["unplanned_miles"]
    safety_corridors["safety_blindspot_score"] = (
        safety_corridors["total_ksi"] * 3.0
        + safety_corridors["ped_ksi"] * 5.0
        + safety_corridors["bike_micro_ksi"] * 5.0
        + safety_corridors["any_hin"].astype(float) * 15.0
        + (safety_corridors["mean_latent_score"] / 5.0)
    )
    safety_corridors = safety_corridors.sort_values("safety_blindspot_score", ascending=False).reset_index(drop=True)
    safety_corridors["rank"] = np.arange(1, len(safety_corridors) + 1)

    # --- 5. Direct Empirical Planning-Bias Audit Table (Upgraded vs. Left High-Stress) ---
    def _weighted_mean(df: pd.DataFrame, col: str) -> float:
        sub = df[[col, "len_miles"]].dropna()
        if sub.empty or sub["len_miles"].sum() == 0:
            return float("nan")
        return float(np.average(sub[col], weights=sub["len_miles"]))

    bias_rows = []
    for label, grp in [
        ("Upgraded to Low-Stress in Plan (LTS 3-4 -> 1-2)", fp_hs[fp_hs["is_upgraded_in_plan"]]),
        ("Left High-Stress in Plan (Stays LTS 3-4)", fp_hs[~fp_hs["is_upgraded_in_plan"]]),
        ("  └─ Left High-Stress (City/Local Owned)", fp_hs[(~fp_hs["is_upgraded_in_plan"]) & (~fp_hs["is_txdot"])]),
        ("  └─ Left High-Stress (TxDOT Owned)", fp_hs[(~fp_hs["is_upgraded_in_plan"]) & fp_hs["is_txdot"]]),
    ]:
        mi = float(grp["len_miles"].sum())
        bias_rows.append(
            {
                "group": label,
                "miles": round(mi, 1),
                "pct_had_prior_bike_fac": round(100.0 * _weighted_mean(grp, "had_existing_facility"), 1),
                "pct_txdot_owned": round(100.0 * _weighted_mean(grp, "is_txdot"), 1),
                "mean_latent_demand": round(_weighted_mean(grp, "latent_demand_score"), 1),
                "mean_posted_mph": round(_weighted_mean(grp, "effective_speed_mph"), 1),
                "mean_obs_speed_mph": round(_weighted_mean(grp, "obs_allspeed"), 1),
                "total_ksi": int(grp["vz_total_ksi"].sum()),
                "ped_bike_ksi": int((grp["vz_ped_ksi"] + grp["vz_bike_micro_ksi"]).sum()),
                "ksi_per_mile": round(float(grp["vz_total_ksi"].sum()) / max(mi, 0.1), 2),
                "pct_on_hin": round(100.0 * _weighted_mean(grp, "is_hin_combined"), 1),
                "mean_zero_veh_pct": round(100.0 * _weighted_mean(grp, "zero_veh_share"), 1),
                "median_hh_income": int(grp["median_hh_income"].median()) if grp["median_hh_income"].notna().any() else None,
            }
        )
    bias_df = pd.DataFrame(bias_rows)

    out_dir = cfg.outputs_dir / "missing_links"
    master_out = out_dir / "austin_master_scored_edges.parquet"
    safety_csv = out_dir / "safety_speed_blindspots_ranked.csv"
    bias_csv = out_dir / "planning_bias_audit.csv"

    edges.to_parquet(master_out, index=False)
    safety_corridors.to_csv(safety_csv, index=False)
    bias_df.to_csv(bias_csv, index=False)

    print("\n=== Open-Data Planning-Bias Audit (High-Stress Austin Streets, LTS 3-4) ===")
    print(bias_df.to_string(index=False))
    print(f"\n  [saved] {master_out.name}, {safety_csv.name}, {bias_csv.name}")
    return {"master_edges": master_out, "safety_csv": safety_csv, "bias_csv": bias_csv}
