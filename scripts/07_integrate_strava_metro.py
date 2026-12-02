#!/usr/bin/env python3
"""Integrate Strava Metro edge exports into Austin's scored network for Revealed vs. Latent Demand analysis.

Usage:
    Place Strava Metro edge geometry (.shp/.geojson/.gpkg) + activity rollup CSV(s) into
    data/raw/strava_metro/ and run:
        uv run python scripts/07_integrate_strava_metro.py
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

from atx_bike.config import load_config
from atx_bike.ingest.strava import discover_strava_metro_files, load_strava_edge_rollup


def main() -> None:
    cfg = load_config()
    strava_dir = cfg.raw_dir / "strava_metro"
    found = discover_strava_metro_files(strava_dir)

    if not found["geometries"] or not found["csvs"]:
        print(f"No unpacked Strava Metro edge geometry + CSV rollups found in {strava_dir}.")
        print(f"Found: { {k: [p.name for p in v] for k, v in found.items()} }")
        print("See data/raw/strava_metro/README.md for expected export files.")
        return

    edge_geom = found["geometries"][0]
    print(f"[strava] Loading geometry {edge_geom.name} + {len(found['csvs'])} rollup CSV(s)...")
    strava_gdf = load_strava_edge_rollup(
        edge_geom,
        found["csvs"],
        out_path=cfg.processed_dir / "strava_metro_edges.parquet",
    )

    master_path = cfg.outputs_dir / "missing_links" / "austin_master_scored_edges.parquet"
    master = gpd.read_parquet(master_path)

    # Primary join via exact osm_id (Strava Metro edges derive from OSM ways)
    if "osm_id" in strava_gdf.columns:
        strava_gdf["osm_id"] = pd.to_numeric(strava_gdf["osm_id"], errors="coerce")
        metric_cols = [
            c
            for c in (
                "total_trip_count",
                "commute_trip_count",
                "leisure_trip_count",
                "forward_people_count",
                "reverse_people_count",
                "ride_count",
            )
            if c in strava_gdf.columns
        ]
        by_osm = strava_gdf.groupby("osm_id", as_index=False)[metric_cols].max()
        for col in metric_cols:
            master[f"strava_{col}"] = master["osm_id"].map(by_osm.set_index("osm_id")[col]).fillna(0.0)
        matched_pct = 100.0 * (master["strava_total_trip_count"] > 0).mean() if "strava_total_trip_count" in master.columns else 0.0
        print(f"[strava] Matched Strava activity onto {matched_pct:.1f}% of Austin network edges via osm_id.")

        # Compute Revealed vs. Latent Suppression Index
        if "strava_total_trip_count" in master.columns and "latent_demand_score" in master.columns:
            fp = master["in_austin_fp"]
            s_p95 = max(float(np.percentile(master.loc[fp & (master["strava_total_trip_count"] > 0), "strava_total_trip_count"], 95)), 1.0)
            master["strava_revealed_score"] = 100.0 * np.clip(master["strava_total_trip_count"] / s_p95, 0.0, 2.0)
            master["suppressed_demand_gap"] = master["latent_demand_score"] - master["strava_revealed_score"]

    out_path = cfg.outputs_dir / "missing_links" / "austin_master_with_strava.parquet"
    master.to_parquet(out_path, index=False)
    print(f"[saved] {out_path}")


if __name__ == "__main__":
    main()
