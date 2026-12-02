#!/usr/bin/env python3
"""Build the unified Austin bicycle/street routing graph (Graphs A, B, and C) and verify LTS diagnostics."""

from __future__ import annotations

import argparse

import geopandas as gpd
import pandas as pd

from atx_bike.config import load_config
from atx_bike.network.builder import build_unified_network
from atx_bike.spatial import load_austin_boundary


def main() -> None:
    parser = argparse.ArgumentParser(description="Build unified Austin network GeoParquets")
    parser.add_argument("--force", action="store_true", help="Rebuild even if processed files exist")
    args = parser.parse_args()

    cfg = load_config()
    paths = build_unified_network(cfg, force=args.force)

    edges = gpd.read_parquet(paths["edges"])
    nodes = gpd.read_parquet(paths["nodes"])
    import shapely

    austin = load_austin_boundary(cfg, include_limited_purpose=False)
    austin_geom = austin.geometry.iloc[0]
    shapely.prepare(austin_geom)

    # Flag edges inside Austin Full Purpose city limits for clean city-level metrics
    in_austin = shapely.within(edges.geometry.centroid.to_numpy(), austin_geom)
    edges["in_austin_fp"] = in_austin
    edges.to_parquet(paths["edges"], index=False)

    sub = edges[edges["in_austin_fp"]].copy()
    sub["len_miles"] = sub["length_m"] / 1609.344

    print("\n=== Unified Austin Network Summary (Full Purpose City Limits) ===")
    print(f"Total metro edges: {len(edges):,} | Austin Full Purpose edges: {len(sub):,} ({sub['len_miles'].sum():,.1f} mi)")
    print(f"Total metro nodes: {len(nodes):,} | Signalized nodes: {int(nodes['is_signalized'].sum()):,}")

    print("\nMiles by Computed LTS — Existing (Graph A) vs Planned (Graph B):")
    lts_ex = sub.groupby("lts_existing")["len_miles"].sum()
    lts_pl = sub.groupby("lts_planned")["len_miles"].sum()
    comp = pd.DataFrame({"existing_mi": lts_ex, "planned_mi": lts_pl}).fillna(0.0)
    comp["delta_mi"] = comp["planned_mi"] - comp["existing_mi"]
    print(comp.round(1).to_string())

    print("\nMiles by Facility Tier — Existing vs Planned:")
    fac_ex = sub.groupby("facility_existing")["len_miles"].sum()
    fac_pl = sub.groupby("facility_planned")["len_miles"].sum()
    fcomp = pd.DataFrame({"existing_mi": fac_ex, "planned_mi": fac_pl}).fillna(0.0)
    fcomp["delta_mi"] = fcomp["planned_mi"] - fcomp["existing_mi"]
    print(fcomp.round(1).to_string())

    if "ctn_bike_level_of_comfort" in sub.columns:
        print("\nCross-tab: City of Austin BIKE_LEVEL_OF_COMFORT vs Our Computed lts_existing (miles):")
        ct = pd.crosstab(
            sub["ctn_bike_level_of_comfort"].fillna("(unrated)"),
            sub["lts_existing"],
            values=sub["len_miles"],
            aggfunc="sum",
        ).fillna(0.0)
        print(ct.round(1).to_string())


if __name__ == "__main__":
    main()
