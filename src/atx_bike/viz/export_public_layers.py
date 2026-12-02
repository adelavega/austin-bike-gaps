"""Export lightweight public-safe GeoJSON layers (MapLibre/Kepler/Felt) and a compact Canvas dashboard bundle."""

from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from atx_bike.config import StudyConfig
from atx_bike.viz.quickmap import export_web_geojson


def _geom_to_coords_list(geom, precision: int = 4) -> list:
    """Convert LineString / MultiLineString / Polygon / MultiPolygon to compact rounded coordinate arrays."""
    if geom is None or geom.is_empty:
        return []
    gt = geom.geom_type
    if gt == "LineString":
        return [[[round(x, precision), round(y, precision)] for x, y in geom.coords]]
    if gt == "MultiLineString":
        return [[[round(x, precision), round(y, precision)] for x, y in g.coords] for g in geom.geoms]
    if gt == "Polygon":
        return [[[round(x, precision), round(y, precision)] for x, y in geom.exterior.coords]]
    if gt == "MultiPolygon":
        return [[[round(x, precision), round(y, precision)] for x, y in p.exterior.coords] for p in geom.geoms]
    return []


def export_public_map_layers(cfg: StudyConfig) -> dict[str, Path]:
    """Export all 4 missing-link outputs + reference layers as lightweight GeoJSONs and a compact JSON bundle."""
    ml_dir = cfg.outputs_dir / "missing_links"
    pub_dir = cfg.outputs_dir / "public_map"
    pub_dir.mkdir(parents=True, exist_ok=True)

    # 1. GeoJSONs for MapLibre / Felt / Kepler / QGIS
    hot = gpd.read_parquet(ml_dir / "barrier_crossing_hotspots.parquet")
    hot_gj = export_web_geojson(hot.head(150), pub_dir / "type1_barrier_crossings.geojson")

    gb = gpd.read_parquet(ml_dir / "island_gaps_remaining_after_plan.parquet")
    gb_gj = export_web_geojson(gb.head(150), pub_dir / "type2_small_island_gaps_unplanned.geojson")

    ga = gpd.read_parquet(ml_dir / "island_gaps_existing_priority.parquet")
    ga_gj = export_web_geojson(ga.head(200), pub_dir / "type2_small_island_gaps_existing.geojson")

    master = gpd.read_parquet(ml_dir / "austin_master_scored_edges.parquet")
    missed = master[
        master["in_austin_fp"]
        & master["is_traversable_ideal"]
        & (master["lts_existing"] >= 3)
        & (master["lts_planned"] >= 3)
        & (master["latent_demand_score"] >= 15.0)
    ].copy()
    missed_cols = [
        "edge_id",
        "osm_id",
        "name",
        "highway",
        "council_district",
        "length_m",
        "effective_speed_mph",
        "obs_allspeed",
        "obs_allrefspeed",
        "effective_lanes",
        "aadt",
        "ctn_maintenance_agency",
        "latent_demand_score",
        "latent_commute_3mi",
        "latent_everyday_3mi",
        "vz_crashes",
        "vz_total_ksi",
        "vz_ped_ksi",
        "vz_bike_micro_ksi",
        "is_hin_combined",
        "zero_veh_share",
        "median_hh_income",
    ]
    missed_gj = export_web_geojson(
        missed.sort_values("latent_demand_score", ascending=False).head(2500),
        pub_dir / "type3_4_missed_arterials.geojson",
        columns=missed_cols,
        simplify_m=5.0,
    )

    # 2. Compact self-contained JSON bundle for inline/standalone Canvas explorer
    cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs("EPSG:4326")
    cd["geometry"] = cd.geometry.simplify(0.0005, preserve_topology=True)
    lakes = gpd.read_parquet(cfg.raw_dir / "coa" / "lakes.parquet").to_crs("EPSG:4326")
    lakes["geometry"] = lakes.geometry.simplify(0.0005, preserve_topology=True)

    # Major named creeks inside Austin bbox (simplified)
    creeks = gpd.read_parquet(cfg.raw_dir / "coa" / "creeks.parquet")
    creeks = creeks[creeks["STREAM_NAME"].notna()].to_crs(cfg.metric_crs)
    # Keep major named creeks >= 250m segments for clean map background
    creeks = creeks[creeks.geometry.length >= 250.0].copy()
    creeks["geometry"] = creeks.geometry.simplify(25.0, preserve_topology=True)
    creeks_wgs = creeks.to_crs("EPSG:4326")

    # Planned AAA network backbone (simplified)
    aaa = master[master["in_austin_fp"] & master["is_planned_aaa"]].copy()
    aaa["geometry"] = aaa.geometry.simplify(15.0, preserve_topology=True)
    aaa_wgs = aaa.to_crs("EPSG:4326")

    hot_wgs = hot.head(100).to_crs("EPSG:4326")
    gb_wgs = gb.head(100).to_crs("EPSG:4326")
    missed_top = missed.sort_values("latent_demand_score", ascending=False).head(1500).copy()
    missed_top["geometry"] = missed_top.geometry.simplify(10.0, preserve_topology=True)
    missed_wgs = missed_top.to_crs("EPSG:4326")

    def _clean(v):
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return None
        if isinstance(v, (np.integer,)):
            return int(v)
        if isinstance(v, (np.floating,)):
            return round(float(v), 2)
        if isinstance(v, (np.bool_,)):
            return bool(v)
        return v

    bundle = {
        "bounds": [-97.96, 30.12, -97.56, 30.52],
        "districts": [
            {"d": str(r["COUNCIL_DISTRICT"]), "p": _geom_to_coords_list(r.geometry, 4)}
            for _, r in cd.iterrows()
        ],
        "water": [
            {"n": str(r.get("NAME") or ""), "p": _geom_to_coords_list(r.geometry, 4)}
            for _, r in lakes.iterrows()
        ],
        "creeks": [
            _geom_to_coords_list(g, 4)[0]
            for g in creeks_wgs.geometry
            if _geom_to_coords_list(g, 4)
        ],
        "planned_aaa": [
            _geom_to_coords_list(g, 4)[0]
            for g in aaa_wgs.geometry
            if _geom_to_coords_list(g, 4)
        ],
        "barriers": [
            {
                "rank": _clean(r["rank"]),
                "barrier": str(r["primary_barrier"]),
                "mech": str(r["barrier_mechanism"]),
                "blind": bool(r["is_planning_blind_spot"]),
                "trail": _clean(r["nearby_planned_trail_name"]),
                "dist": _clean(r["council_district"]),
                "euclid": _clean(r["median_euclid_m"]),
                "detour": _clean(r["median_dist_b_m"]),
                "ratio": _clean(r["median_ratio_b"]),
                "pairs": _clean(r["n_severed_pairs"]),
                "g": _geom_to_coords_list(r.geometry, 4),
            }
            for _, r in hot_wgs.iterrows()
        ],
        "gaps": [
            {
                "rank": _clean(r["rank"]),
                "name": str(r["street_name"]),
                "agency": str(r["maintenance_agency"]),
                "dist": _clean(r["council_district"]),
                "len": _clean(r["length_m"]),
                "spd": _clean(r["effective_speed_mph"]),
                "iso": _clean(r["smaller_island_activity"]),
                "score": _clean(r["unlock_score_per_100m"]),
                "hin": bool(r["is_hin_combined"]),
                "g": _geom_to_coords_list(r.geometry, 4),
            }
            for _, r in gb_wgs.iterrows()
        ],
        "arterials": [
            {
                "name": str(r["name"] or r.get("ctn_full_street_name") or "(unnamed)"),
                "agency": str(r.get("ctn_maintenance_agency") or ("TxDOT" if pd.notna(r.get("txdot_hwy")) else "City/Local")),
                "dist": _clean(r["council_district"]),
                "spd": _clean(r["effective_speed_mph"]),
                "obs": _clean(r["obs_allspeed"]),
                "lat": _clean(r["latent_demand_score"]),
                "comm": _clean(r["latent_commute_3mi"]),
                "ksi": _clean(r["vz_total_ksi"]),
                "ped_ksi": _clean(r["vz_ped_ksi"]),
                "hin": bool(r["is_hin_combined"]),
                "g": _geom_to_coords_list(r.geometry, 4),
            }
            for _, r in missed_wgs.iterrows()
        ],
        "bias_audit": pd.read_csv(ml_dir / "planning_bias_audit.csv").replace({np.nan: None}).to_dict(orient="records"),
        "top_arterial_corridors": pd.read_csv(ml_dir / "missed_offlimits_arterials_ranked.csv").head(25).replace({np.nan: None}).to_dict(orient="records"),
        "top_safety_corridors": pd.read_csv(ml_dir / "safety_speed_blindspots_ranked.csv").head(25).replace({np.nan: None}).to_dict(orient="records"),
    }

    bundle_path = pub_dir / "dashboard_bundle.json"
    bundle_path.write_text(json.dumps(bundle, separators=(",", ":")), encoding="utf-8")
    size_kb = bundle_path.stat().st_size / 1024
    print(f"  [saved] Public GeoJSONs + dashboard_bundle.json ({size_kb:.0f} KB) in {pub_dir}")
    return {
        "barriers_gj": hot_gj,
        "gaps_b_gj": gb_gj,
        "gaps_a_gj": ga_gj,
        "missed_gj": missed_gj,
        "bundle_json": bundle_path,
    }
