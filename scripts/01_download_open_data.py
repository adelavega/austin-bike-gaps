#!/usr/bin/env python3
"""Download all public open datasets for the Austin Bicycle Network Analysis.

Usage:
    uv run python scripts/01_download_open_data.py
    uv run python scripts/01_download_open_data.py --only coa_arcgis txdot
    uv run python scripts/01_download_open_data.py --only osm --force
"""

from __future__ import annotations

import argparse
from pathlib import Path

from atx_bike.config import load_config
from atx_bike.ingest.arcgis import download_arcgis_layer
from atx_bike.ingest.census import (
    download_acs_block_groups,
    download_lodes,
    download_tiger_blocks,
)
from atx_bike.ingest.osm import download_and_extract_osm
from atx_bike.ingest.socrata import download_socrata_table
from atx_bike.ingest.transit import download_capmetro_gtfs

ALL_GROUPS = ("coa_arcgis", "coa_socrata", "txdot", "transit", "census", "osm")


def run_coa_arcgis(cfg, *, force: bool) -> None:
    print("\n=== [1/6] City of Austin ArcGIS GIS Layers ===")
    base = cfg.datasets["coa_arcgis_base"]
    out_dir = cfg.raw_dir / "coa"
    for name, spec in cfg.datasets["coa_arcgis_layers"].items():
        download_arcgis_layer(
            base,
            spec["service"],
            int(spec["layer_id"]),
            out_dir / f"{name}.parquet",
            bbox=cfg.bbox,
            out_fields=spec.get("out_fields", "*"),
            force=force,
        )


def run_coa_socrata(cfg, *, force: bool) -> None:
    print("\n=== [2/6] City of Austin Socrata Tables (Vision Zero & MetroBike) ===")
    out_dir = cfg.raw_dir / "coa"
    soc = cfg.datasets["coa_socrata"]

    download_socrata_table(
        soc["vision_zero_crashes"]["dataset_id"],
        out_dir / "vision_zero_crashes.parquet",
        where=soc["vision_zero_crashes"]["where"],
        lon_col="longitude",
        lat_col="latitude",
        force=force,
    )
    download_socrata_table(
        soc["metrobike_kiosks"]["dataset_id"],
        out_dir / "metrobike_kiosks.parquet",
        where=soc["metrobike_kiosks"]["where"],
        force=force,
    )
    download_socrata_table(
        soc["metrobike_trips"]["dataset_id"],
        out_dir / "metrobike_trips.parquet",
        where=soc["metrobike_trips"]["where"],
        force=force,
    )


def run_txdot(cfg, *, force: bool) -> None:
    print("\n=== [3/6] TxDOT GIS Layers (Roadway Inventory, AADT, Speeds) ===")
    base = cfg.datasets["txdot_arcgis_base"]
    out_dir = cfg.raw_dir / "txdot"
    for name, spec in cfg.datasets["txdot_arcgis_layers"].items():
        download_arcgis_layer(
            base,
            spec["service"],
            int(spec["layer_id"]),
            out_dir / f"{name}.parquet",
            bbox=cfg.bbox,
            out_fields=spec.get("out_fields", "*"),
            force=force,
        )


def run_transit(cfg, *, force: bool) -> None:
    print("\n=== [4/6] CapMetro GTFS Transit Feed ===")
    download_capmetro_gtfs(
        cfg.raw_dir / "transit",
        gtfs_url=cfg.datasets["transit"]["capmetro_gtfs_url"],
        force=force,
    )


def run_census(cfg, *, force: bool) -> None:
    print("\n=== [5/6] U.S. Census LEHD LODES8, TIGER 2020 Blocks, ACS 5-Year ===")
    c_cfg = cfg.datasets["census"]
    out_dir = cfg.raw_dir / "census"
    download_lodes(
        out_dir,
        lodes_base_url=c_cfg["lodes_base_url"],
        year=int(c_cfg["lodes_year"]),
        county_geoids=cfg.county_geoids,
        force=force,
    )
    download_tiger_blocks(
        out_dir,
        tiger_url=c_cfg["tiger_blocks_2020_url"],
        bbox=cfg.bbox,
        county_fips=cfg.county_fips,
        force=force,
    )
    download_acs_block_groups(
        out_dir,
        year=int(c_cfg["acs_year"]),
        state_fips=cfg.state_fips,
        county_fips=cfg.county_fips,
        force=force,
    )


def run_osm(cfg, *, force: bool) -> None:
    print("\n=== [6/6] OpenStreetMap (BBBike Austin PBF -> Clipped Austin PBF & GeoParquet) ===")
    download_and_extract_osm(
        cfg.raw_dir / "osm",
        geofabrik_url=cfg.datasets["osm"]["pbf_url"],
        bbox=cfg.bbox,
        keep_texas_pbf=False,
        force=force,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Download open data for Austin bicycle network analysis")
    parser.add_argument(
        "--only",
        nargs="+",
        choices=ALL_GROUPS,
        default=list(ALL_GROUPS),
        help="Subset of dataset groups to download",
    )
    parser.add_argument("--force", action="store_true", help="Re-download even if files already exist")
    args = parser.parse_args()

    cfg = load_config()
    runners = {
        "coa_arcgis": run_coa_arcgis,
        "coa_socrata": run_coa_socrata,
        "txdot": run_txdot,
        "transit": run_transit,
        "census": run_census,
        "osm": run_osm,
    }
    for group in args.only:
        runners[group](cfg, force=args.force)

    print("\nDone! Next step: uv run python scripts/02_audit_data.py")


if __name__ == "__main__":
    main()
