# Austin Bike Gaps (`austin-bike-gaps`)

**A reproducible, open-data network analysis and interactive street-level map of Austin's bicycle network gaps, missing links, and prioritization opportunities.**

Designed for Austin Bicycle Advisory Council (BAC) advocacy, public exploration, and transparent comparison against Austin's **All Ages and Abilities (AAA) Bicycle Priority Network**.

---

## Live Interactive Tools (GitHub Pages)

Once GitHub Pages is enabled for the `/docs` folder on `main`:

- **Overview & Methodology Explainer:** `docs/index.html`
- **Interactive Street-Level Multi-Lens Map:** `docs/map.html`
  - **1,294 plan-blind ~3–4 block (~0.3 mi) high-stress city street segments** across Austin Full Purpose (excluding TxDOT highway frontage roads), automatically named by intersecting cross-streets (e.g., `N Lamar Blvd (W 45th St to W 46th St)`).
  - **Live 4-Lens Priority Switcher & Custom Weight Sliders:**
    - **No-Alt Gaps (Bike-First)** — weights empirical Built-Today parallel low-stress bypass detours + Bike/Ped-only crashes (removing car-on-car stroad crash inflation).
    - **Original Balanced (Preserved)** — Island Connectivity (30%), Blocked Short-Trip Demand (35%), All Vision Zero Crashes & Speed (25%), and Zero-Car Equity (10%).
    - **Stroad Safety Urgency** — highlights the highest-speed, highest-crash arterials.
    - **Custom Live Sliders** — drag all 6 pillar weights live and toggle between the **Main Model** and the **1.5-mile Area Cycling Propensity Variant**.
  - **1-click switcher to City AAA Projects** (Unfunded `Potential`, `Active` / In Design, and `Construction`) + full 5-tier City of Austin ASMP street basemap (including 15,500+ local residential street blocks when zoomed in).
- **5-Tab Executive Dashboard:** `docs/dashboard.html`
  - Built Today vs. Funded Pipeline vs. Full Plan 4-stage connectivity & commute benchmarks, ranked unfunded AAA projects vs. Austin's May 2026 Scenario 3 scores, deduplicated plain-English plan-bias audit, Area Demand Variant risers/droppers, and Austin 10-1 Council District scorecard.
- **Downloadable Open Outputs:** `docs/data/` (CSVs & GeoJSONs).

---

## Core Open-Data Findings

1. **Built-Today Reality (Nov 2026) vs. Unfunded Backlog:**
   - On today's built network (399 mi AAA complete), **40.8%** of short Austin commutes (≤ 3 mi, 2024 Census LODES8) have a direct low-stress route, while **59.2%** are cut off or forced onto a ≥ 30% detour.
   - Completing the funded/in-construction pipeline (322 mi) brings that to **52.2%**; nearly half of the entire Bike Plan's connectivity payoff sits in the **773-mile unfunded backlog** (which reaches **90.8%**).
2. **Two-Tier Plan Crack (`Bike Plan (Not AAA)`):**
   - Starting from Austin's entire high-stress street grid (instead of only city project lists) reveals **370 ~3-block street segments (115.9 corridor miles)** where Austin's 2023 Bike Plan recommends protected bike lanes (`Bike Lane - Protected One-Way`), yet **`REC_BICYCLE_AAANETWORK` is blank**—so they never enter Austin's AAA prioritization or bond queue (e.g., `S 1st St`, `N Lamar Blvd 38th–51st`, `W 45th St`, `W 38th St`, `W Braker Ln`).
3. **Empirical Parallel-Bypass Test:**
   - Routing around every ~3-block high-stress segment on Austin's Built-Today low-stress network (allowing short signalized arterial crossings and searching 450 m laterally) shows **39.3% (509 segments)** already have a close low-stress parallel alternative (`≤ 1.5×` detour), while **23.3% (301 segments)** have no viable bypass—separating true chokepoints like `N Lamar Blvd (W 45th St to W 46th St)` (`5.0×` detour, #13 Bike-First) from corridors with calm parallel alternatives like `N Lamar Blvd (W 47th St to W 51st St)` (`2.0×` detour, #58).

---

## Reproducible Open-Data Pipeline

Requires Python 3.12 (`uv`) and `osmium-tool` (`sudo apt-get install osmium-tool`).

```bash
uv sync

# 1. Ingest all public open data (City of Austin ArcGIS & Socrata, TxDOT, OSM PBF, Census 2020/2024, CapMetro GTFS)
.venv/bin/python scripts/01_download_open_data.py
.venv/bin/python scripts/02_audit_data.py

# 2. Build unified conflated network graph (Graph A Built, Graph B Planned, Graph C Ideal) & LTS scores
.venv/bin/python scripts/03_build_network.py
.venv/bin/python scripts/04_baseline_diagnostics.py

# 3. Run missing-link analyses, Built-Today prioritization, 1.5-mi Area Propensity Variant, & ~3-block segment scoring
.venv/bin/python scripts/05_run_missing_link_analyses.py
.venv/bin/python scripts/06_district_scorecard.py
.venv/bin/python scripts/09_prioritize_built_network.py
.venv/bin/python scripts/10_run_propensity_variant.py
.venv/bin/python scripts/12_run_segment_grid_scoring.py

# 4. Build interactive map payload & GitHub Pages site under docs/
.venv/bin/python scripts/11_build_interactive_map.py
.venv/bin/python scripts/13_build_public_site.py
```

### Optional Strava Metro Integration
To layer proprietary Strava Metro ridership data onto the open-data baseline (measuring revealed vs. latent suppression without committing proprietary data), place exports into the git-ignored `data/raw/strava_metro/` folder (see [data/raw/strava_metro/README.md](data/raw/strava_metro/README.md)) and run:

```bash
.venv/bin/python scripts/07_integrate_strava_metro.py
```

---

## Open Data Sources

- **City of Austin Open Data / ArcGIS Online:** All Ages & Abilities (AAA) Bicycle Priority Network buildout tracker, CTN Bicycle Level of Comfort (with slope, posted speed, recommended facility), ASMP Street Network & Bike Plan, Urban Trails, Vision Zero Crashes (2021–2026) & High-Injury Networks, Parks, Creeks, Lakes, Railroads, Council Districts.
- **TxDOT Open Data:** Roadway Inventory (2024), AADT, Observed Operating Speeds (`ALLSPEED`).
- **U.S. Census Bureau:** 2024 LODES8 Origin-Destination (`OD`), Workplace (`WAC`), and Residence (`RAC`) job flows; 2020 Decennial Census Blocks; 2024 ACS 5-Year Block Group Summary Files.
- **OpenStreetMap & CapMetro GTFS:** Daily BBBike Austin extract & weekday transit stop departure frequencies.
