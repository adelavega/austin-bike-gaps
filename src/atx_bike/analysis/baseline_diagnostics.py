"""Baseline network connectivity diagnostics across Graphs A (Existing), B (Planned), and C (Ideal).

Provides quick sanity checks of low-stress island fragmentation and destination reachability
before diving into deep missing-link discovery and Strava Metro comparison.
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

from atx_bike.config import StudyConfig
from atx_bike.network.graphs import NetworkBundle, load_network_bundle
from atx_bike.spatial import load_austin_boundary


def summarize_islands(
    bundle: NetworkBundle,
    *,
    austin_geom,
    blocks_gdf: gpd.GeoDataFrame,
    enforce_crossings: bool = False,
) -> pd.DataFrame:
    """Compare connected-component ("low-stress island") fragmentation across Graphs A, B, and C."""
    import shapely

    shapely.prepare(austin_geom)
    blocks_in = blocks_gdf[shapely.within(blocks_gdf.geometry.centroid.to_numpy(), austin_geom)].copy()
    node_idx, _ = bundle.snap_points(blocks_in, max_dist_m=500.0)
    blocks_in["node_idx"] = node_idx
    blocks_in = blocks_in[blocks_in["node_idx"] >= 0]

    total_pop = float(blocks_in["POP20"].sum())
    graphs = {
        "Graph A: Existing Low-Stress (LTS<=2)": bundle.graph_a_existing_low_stress(
            max_lts=2, enforce_crossings=enforce_crossings
        ),
        "Graph B: Planned Low-Stress (LTS<=2)": bundle.graph_b_planned_low_stress(
            max_lts=2, enforce_crossings=enforce_crossings
        ),
        "Graph C: Unconstrained Ideal (No Freeways)": bundle.graph_c_ideal(),
    }

    rows = []
    for label, g in graphs.items():
        comps = g.connected_components()
        membership = np.asarray(comps.membership)
        block_comp = membership[blocks_in["node_idx"].to_numpy()]
        pop_by_comp = (
            pd.Series(blocks_in["POP20"].to_numpy())
            .groupby(block_comp)
            .sum()
            .sort_values(ascending=False)
        )
        n_populated_islands = int((pop_by_comp >= 500).sum())
        largest_pop = float(pop_by_comp.iloc[0]) if len(pop_by_comp) else 0.0
        top5_pop = float(pop_by_comp.iloc[:5].sum()) if len(pop_by_comp) else 0.0
        rows.append(
            {
                "network": label,
                "active_edges": g.ecount(),
                "islands_pop_ge_500": n_populated_islands,
                "largest_island_pop": int(largest_pop),
                "largest_island_pop_pct": round(100.0 * largest_pop / max(total_pop, 1.0), 1),
                "top5_islands_pop_pct": round(100.0 * top5_pop / max(total_pop, 1.0), 1),
            }
        )
    return pd.DataFrame(rows)


def run_baseline_summary(cfg: StudyConfig) -> dict[str, pd.DataFrame]:
    bundle = load_network_bundle(cfg)
    austin = load_austin_boundary(cfg, include_limited_purpose=False)
    austin_geom = austin.geometry.iloc[0]
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)

    relaxed = summarize_islands(bundle, austin_geom=austin_geom, blocks_gdf=blocks, enforce_crossings=False)
    strict = summarize_islands(bundle, austin_geom=austin_geom, blocks_gdf=blocks, enforce_crossings=True)
    return {"relaxed_crossings": relaxed, "strict_signalized_crossings": strict}
