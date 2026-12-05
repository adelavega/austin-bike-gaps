#!/usr/bin/env python3
"""Run all 4 open-data missing-link analysis modules and build the interactive Austin explorer map.

Usage:
    uv run python -u scripts/05_run_missing_link_analyses.py
    uv run python -u scripts/05_run_missing_link_analyses.py --only barriers islands
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from atx_bike.analysis.barrier_circuity import run_barrier_circuity_analysis
from atx_bike.analysis.demand import build_everyday_destinations, build_short_trip_lodes_od
from atx_bike.analysis.island_gaps import run_island_gaps_analysis
from atx_bike.analysis.latent_flow import run_latent_flow_analysis
from atx_bike.analysis.safety_and_bias import run_safety_and_bias_analysis
from atx_bike.config import load_config
from atx_bike.network.graphs import load_network_bundle
from atx_bike.viz.export_public_layers import export_public_map_layers
from atx_bike.viz.missing_links_map import build_missing_links_map

ALL_STEPS = ("barriers", "islands", "latent", "safety", "map")


def print_top_findings(cfg) -> None:
    out_dir = cfg.outputs_dir / "missing_links"

    hot_csv = out_dir / "barrier_crossing_hotspots.csv"
    if hot_csv.exists():
        df = pd.read_csv(hot_csv)
        print("\n=== TOP 15 PHYSICAL BARRIER CROSSING HOTSPOTS (Blind Spots vs Planned) ===")
        cols = [
            "rank",
            "primary_barrier",
            "barrier_mechanism",
            "is_planning_blind_spot",
            "council_district",
            "n_severed_pairs",
            "median_euclid_m",
            "median_dist_b_m",
            "median_ratio_b",
        ]
        print(df[cols].head(15).round(1).to_string(index=False))

    gb_csv = out_dir / "island_gaps_remaining_after_plan.csv"
    if gb_csv.exists():
        df = pd.read_csv(gb_csv)
        print("\n=== TOP 15 SMALL ISLAND-BRIDGING GAPS REMAINING AFTER PLAN (Graph B) ===")
        cols = [
            "rank",
            "street_name",
            "maintenance_agency",
            "council_district",
            "length_m",
            "effective_speed_mph",
            "smaller_island_activity",
            "unlock_score_per_100m",
            "is_hin_combined",
        ]
        print(df[cols].head(15).round(1).to_string(index=False))

    art_csv = out_dir / "missed_offlimits_arterials_ranked.csv"
    if art_csv.exists():
        df = pd.read_csv(art_csv)
        print("\n=== TOP 15 MISSED 'OFF-LIMITS' ARTERIAL CORRIDORS (High Latent Demand, Unplanned) ===")
        cols = [
            "rank",
            "corridor_name",
            "council_district",
            "primary_agency",
            "unplanned_miles",
            "mean_latent_score",
            "max_commute_3mi",
            "median_speed_mph",
            "max_obs_speed_mph",
            "any_hin",
        ]
        print(df[cols].head(15).round(1).to_string(index=False))

    saf_csv = out_dir / "safety_speed_blindspots_ranked.csv"
    if saf_csv.exists():
        df = pd.read_csv(saf_csv)
        print("\n=== TOP 15 SAFETY & HIGH-SPEED BLIND SPOTS (Unplanned High-Stress Roads) ===")
        cols = [
            "rank",
            "corridor_name",
            "council_district",
            "unplanned_miles",
            "total_ksi",
            "ped_ksi",
            "bike_micro_ksi",
            "median_posted_speed",
            "max_obs_speed",
            "mean_latent_score",
            "any_hin",
            "pct_txdot",
        ]
        print(df[cols].head(15).round(1).to_string(index=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Austin bicycle missing-link analyses")
    parser.add_argument("--only", nargs="+", choices=ALL_STEPS, default=list(ALL_STEPS))
    args = parser.parse_args()

    cfg = load_config()
    need_bundle = any(s in args.only for s in ("barriers", "islands", "latent"))
    bundle = load_network_bundle(cfg) if need_bundle else None

    if "barriers" in args.only:
        run_barrier_circuity_analysis(cfg, bundle)
    if "islands" in args.only:
        run_island_gaps_analysis(cfg, bundle)
    if "latent" in args.only:
        # Demand inputs read by the latent-flow, prioritization and propensity steps (skipped if already built)
        build_short_trip_lodes_od(cfg)
        build_everyday_destinations(cfg)
        run_latent_flow_analysis(cfg, bundle)
    if "safety" in args.only:
        run_safety_and_bias_analysis(cfg)
    if "map" in args.only:
        build_missing_links_map(cfg)
        export_public_map_layers(cfg)

    print_top_findings(cfg)


if __name__ == "__main__":
    main()
