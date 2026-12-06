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
    - **No-Alt Gaps (Bike-First)** — 20% Built-Today low-stress bypass detour around the segment, 15% bypass detour on a longer ride (about a mile of the same street closed), 35% short-trip demand, 20% island connectivity, 5% Bike/Ped-only crashes, 5% zero-car equity.
    - **Original Balanced (Preserved)** — Island Connectivity (30%), Blocked Short-Trip Demand (35%), All Vision Zero Crashes & Speed (25%), and Zero-Car Equity (10%).
    - **Stroad Safety Urgency** — highlights the highest-speed, highest-crash arterials.
    - **Custom Live Sliders** — drag every pillar weight live, and set how strongly the **1.5-mile Area Cycling Propensity** weighting applies (0% = off, 100% = standard 0.35×–1.35×, up to 200%).
  - **Top / Bottom switch** on the percentile slider: show the highest-ranked X% of matching segments or the lowest-ranked X% (drawn on a blue scale).
  - **1-click switcher to City AAA Projects** (Unfunded `Potential`, `Active` / In Design, and `Construction`) + full 5-tier City of Austin ASMP street basemap (including 15,500+ local residential street blocks when zoomed in).
- **5-Tab Executive Dashboard:** `docs/dashboard.html`
  - Built Today vs. Funded Pipeline vs. Full Plan 4-stage connectivity & commute benchmarks, the ranked ~3-block street segments, city projects summarized by their segments (average segment score, so length earns nothing) next to Austin's May 2026 Scenario 3 scores, deduplicated plain-English plan-bias audit, Area Demand Variant risers/droppers, and Austin 10-1 Council District scorecard.
- **Long Rides vs. Local Connectivity (supplementary):** `docs/ride-roles.html`
  - Splits the same 1,294 segments by the job they would do: a **long-ride score** (3–5 mile commutes that want the street × no calm way around for about a mile of it) and a **local-connectivity score** (commutes ≤ 1.5 mi and everyday trips × no calm way around these blocks / joins separate low-stress islands). A segment is important for a role when it is in the top quarter on that score; the page maps, charts and ranks long-ride, local and both, with filters for plan status, council district and the high-demand areas.
  - Asks the mirror question of **275 completed city projects**: how many long and local trips have a calm route today that rides on each one, and how many residents + jobs would be cut off from their low-stress network without it.
- **Downloadable Open Outputs:** `docs/data/` (CSVs & GeoJSONs).

---

## Core Open-Data Findings

1. **Built-Today Reality (Nov 2026) vs. Unfunded Backlog:**
   - On today's built network (399 mi AAA complete), **40.8%** of short Austin commutes (≤ 3 mi, 2024 Census LODES8) have a direct low-stress route, while **59.2%** are cut off or forced onto a ≥ 30% detour.
   - Completing the funded/in-construction pipeline (322 mi) brings that to **52.2%**; nearly half of the entire Bike Plan's connectivity payoff sits in the **773-mile unfunded backlog** (which reaches **90.8%**).
2. **Two-Tier Plan Crack (`Bike Plan (Not AAA)`):**
   - Starting from Austin's entire high-stress street grid (instead of only city project lists) reveals **370 ~3-block street segments (115.9 corridor miles)** where Austin's 2023 Bike Plan recommends protected bike lanes (`Bike Lane - Protected One-Way`), yet **`REC_BICYCLE_AAANETWORK` is blank**—so they never enter Austin's AAA prioritization or bond queue (e.g., `S 1st St`, `N Lamar Blvd 38th–51st`, `W 45th St`, `W 38th St`, `W Braker Ln`).
3. **Empirical Parallel-Bypass Test:**
   - Each ~3-block high-stress segment is closed in turn and a trip along the street (from up to 400 m before the segment to 400 m past it, following the road through name changes) is routed over Austin's Built-Today low-stress network, short signalized arterial crossings, the rest of the same street, and up to 150 m of any street at each end. The extra distance is the bypass detour; nothing is snapped across blocks. **24.9% (322 segments)** have a calm way around within 0.25 mi, **23.0% (297)** within 0.7 mi, **10.0% (129)** within 1.3 mi, and **42.2% (546)** have no calm route within 1.3 extra miles—separating true chokepoints like `Brodie Ln (Convict Hill Rd to W William Cannon Dr)` (calm detour of about 3 mi) and `N Lamar Blvd (W 45th St to W 46th St)` (+0.89 mi) from corridors with calm parallel alternatives like `N Lamar Blvd (W 47th St to W 51st St)` (+0.12 mi).
   - Because riders stay on one street for more than three blocks, the test is repeated with a **longer ride** closed: the segment plus its neighbors on the same street (at least 500 m more on each side, median 0.83 mi in all). `Red River St (Duncan Ln to E 38th St)` can be stepped around with a +0.31 mi zigzag, but a mile of Red River has no calm route shorter than +0.88 mi. With the longer stretch closed, **54.0% (699 segments)** have no calm route within 1.3 extra miles.

4. **Long Rides vs. Local Connectivity (supplementary):**
   - Of the 817 unbuilt Bike Plan segments (Unfunded AAA + Bike Plan not AAA), **102** are in the top quarter for long rides only (outer arterials such as RM 2222, W Parmer Ln, S 1st St), **111** for local connectivity only (collectors such as Avery Ranch Blvd, Brodie Ln, Nuckols Crossing Rd) and **120** for both (W Parmer Ln, Jollyville Rd, Dessau Rd, Crossing Pl).
   - The core has the most long-trip demand, yet only **7%** of core segments lack a calm route for a longer ride (73% outside the high-demand areas), so few core streets qualify; the exceptions include E Riverside Dr, S 1st St, E Oltorf St, W Rundberg Ln and Northgate Blvd.
   - Among 275 completed city projects, the ones that mainly carry long calm trips are in the high-demand areas (UT, downtown, the Lance Armstrong Bikeway), while a few single links hold the network together: without S Congress Ave (Live Oak to Williamson Creek) about 185,000 residents + jobs would be cut off from the main low-stress island.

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
.venv/bin/python scripts/12_run_segment_grid_scoring.py   # also writes the city-projects-by-segment table
.venv/bin/python scripts/15_run_ride_roles.py             # supplementary: long rides vs. local connectivity (add --force to re-route trips)

# 4. Build interactive map payload & GitHub Pages site under docs/
.venv/bin/python scripts/11_build_interactive_map.py
.venv/bin/python scripts/13_build_public_site.py

# 5. After re-scoring: refresh the scores embedded in docs/ (map, dashboard, evaluation scatter, ride roles, downloads)
.venv/bin/python scripts/14_refresh_site_data.py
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
