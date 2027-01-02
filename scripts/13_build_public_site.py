#!/usr/bin/env python3
"""Refresh and validate the public GitHub Pages site under docs/.

The HTML pages under ``docs/`` are tracked directly in git as the canonical templates:
  - docs/index.html       — The spending map, then an overview of every part (map data built by script 20)
  - docs/front-door.html  — What is a calm ride from your home, and which link is missing (built by script 17)
  - docs/evaluation.html  — Empirical Bike Plan & AAA Network evaluation
  - docs/map.html         — Interactive street-level gap & bypass map
  - docs/ride-roles.html  — Long rides vs. local connectivity analysis
  - docs/city-projects/   — How much each City bikeway adds for its cost; a separate page that nothing links to (data by atx_bike.greenways.city_projects)
  - docs/bike-friendly/   — The most bike-friendly parts of Austin, by block and neighborhood (data by script 21)
  - docs/dashboard.html   — Searchable segment & corridor-project data tables
  - docs/spending-plan.html, docs/neighborhood-bikeways.html, docs/bikeways/*.html, docs/south-5th/ — built by script 19
  - docs/bikeways/data/   — traffic data for each bikeway report, built by script 18
  - docs/data/            — Curated downloadable CSV & GeoJSON datasets

Running this script is idempotent and portable (no external artifact directories required):
  1. Ensures ``docs/.nojekyll`` and ``docs/data/`` exist.
  2. Refreshes all embedded JSON payloads (``MAP_DATA``, ``SEG_DATA``, ``SCATTER_DATA``, ``ROLE_DATA``)
     from the latest outputs via ``14_refresh_site_data``.
  3. Copies all available curated CSV and GeoJSON exports from ``data/outputs/`` into ``docs/data/``.
  4. Validates inline JavaScript syntax (``node --check``) across every page.
"""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
DOCS_DATA = DOCS / "data"

SITE_PAGES = [
    "index.html",
    "evaluation.html",
    "map.html",
    "front-door.html",
    "ride-roles.html",
    "dashboard.html",
    "spending-plan.html",
    "neighborhood-bikeways.html",
    "south-5th/index.html",
    "city-projects/index.html",
    "bike-friendly/index.html",
    *sorted(f"bikeways/{p.name}" for p in (DOCS / "bikeways").glob("*.html")),
]


def _load_refresh_module():
    spec = importlib.util.spec_from_file_location(
        "refresh_site_data", Path(__file__).resolve().parent / "14_refresh_site_data.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load scripts/14_refresh_site_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    DOCS.mkdir(parents=True, exist_ok=True)
    DOCS_DATA.mkdir(parents=True, exist_ok=True)
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")

    refresh_mod = _load_refresh_module()

    seg_pq = ROOT / "data/outputs/segment_grid/austin_street_segments_scored.parquet"
    proj_csv = ROOT / "data/outputs/segment_grid/aaa_projects_by_segment.csv"
    if seg_pq.exists() and proj_csv.exists():
        refresh_mod.main()
    else:
        print("[PublicSite] Segment outputs not found in data/outputs/segment_grid/; skipping embedded payload refresh")

    exports = [
        ROOT / "data/outputs/segment_grid/austin_street_segments_scored.csv",
        ROOT / "data/outputs/public_map/austin_street_segments_top300.geojson",
        ROOT / "data/outputs/segment_grid/aaa_projects_by_segment.csv",
        ROOT / "data/outputs/ride_roles/segment_ride_roles.csv",
        ROOT / "data/outputs/ride_roles/completed_project_ride_roles.csv",
        ROOT / "data/outputs/propensity_variant/district_cycling_propensity.csv",
        ROOT / "data/outputs/propensity_variant/missed_arterials_propensity_variant.csv",
        ROOT / "data/outputs/public_map/neighborhood_cycling_propensity.geojson",
        ROOT / "data/outputs/prioritization/planning_bias_audit_v2_plain_english.csv",
        ROOT / "data/outputs/prioritization/four_stage_commute_detours.csv",
        ROOT / "data/outputs/prioritization/four_stage_islands.csv",
        ROOT / "data/outputs/missing_links/council_district_scorecard.csv",
    ]
    copied = 0
    for src in exports:
        if src.exists():
            shutil.copy2(src, DOCS_DATA / src.name)
            copied += 1

    sizes = []
    for page_name in SITE_PAGES:
        page_path = DOCS / page_name
        if not page_path.exists():
            raise SystemExit(f"Missing required public page: {page_path}")
        refresh_mod.verify_inline_js(page_path)
        sizes.append(f"docs/{page_name} ({page_path.stat().st_size / 1024.0:.1f} KB)")

    total_mb = sum(p.stat().st_size for p in DOCS.rglob("*") if p.is_file()) / (1024.0 * 1024.0)
    print("[PublicSite] Verified JS & refreshed: " + ", ".join(sizes))
    print(f"[PublicSite] Synced {copied} CSV/GeoJSON files in docs/data/ | Total docs/ size: {total_mb:.2f} MB")


if __name__ == "__main__":
    main()
