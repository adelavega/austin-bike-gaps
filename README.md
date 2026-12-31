# Austin Bike Gaps (`austin-bike-gaps`)

**A reproducible, open-data network analysis and interactive street-level map of Austin's bicycle network gaps, missing links, and prioritization opportunities.**

Built for public exploration, civic research, and transparent comparison against Austin's **All Ages and Abilities (AAA) Bicycle Priority Network**.

---

## Live Interactive Tools (GitHub Pages)

Once GitHub Pages is enabled for the `/docs` folder on `main`:

- **Overview & Methodology Explainer:** `docs/index.html`
- **Empirical Plan & AAA Evaluation:** `docs/evaluation.html`
- **Interactive Street-Level Multi-Lens Map:** `docs/map.html`
  - **1,294 plan-blind ~3-4 block (~0.3 mi) high-stress city street segments** across Austin Full Purpose (excluding TxDOT highway frontage roads), automatically named by intersecting cross-streets (e.g., `N Lamar Blvd (W 45th St to W 46th St)`).
  - **Live Priority Switcher & Custom Weight Sliders:**
    - **No-Alt Gaps (Bike-First):** 20% Built-Today low-stress bypass detour around the segment, 15% paired bypass detour on a longer ride (about a mile of the same street closed), 35% short-trip demand, 20% island connectivity, 5% Bike/Ped-only crashes, 5% zero-car equity.
    - **Custom Live Sliders:** adjust every pillar weight live, plus toggle or scale the **1.5-mile Area Cycling Propensity** multiplier (0% = unweighted, 100% = standard 0.35x to 1.35x, up to 200%).
  - **Top / Bottom switch** on the percentile slider: inspect either the highest-ranked X% of matching segments or the lowest-ranked X%.
  - **1-click switcher to City AAA Projects** (Unfunded `Potential`, `Active` / In Design, and `Construction`) + full 5-tier City of Austin ASMP street basemap (including 15,500+ local residential street blocks when zoomed in).
- **Long Rides vs. Local Connectivity (supplementary):** `docs/ride-roles.html`
  - Splits the same 1,294 segments by the job they would do: a **long-ride score** (3-5 mile commutes that want the street x no calm way around for about a mile of it) and a **local-connectivity score** (commutes <= 1.5 mi and everyday trips x no calm way around these blocks / joins separate low-stress islands). Uses colorblind-safe Okabe-Ito hues paired with distinct marker shapes (circle, triangle, diamond) and line patterns (solid, dashed, bold).
  - Asks the mirror question of **275 completed city projects**: how many long and local trips have a calm route today that rides on each one, and how many residents + jobs would be cut off from their low-stress network (allowing short signalized crossings) without it.
- **5-Tab Data Tables:** `docs/dashboard.html`
  - Built Today vs. Funded Pipeline vs. Full Plan 4-stage connectivity & commute benchmarks, ranked ~3-block street segments, **212 corridor-specific city projects** summarized by their segments (corridor-mile-weighted average segment score, excluding citywide administrative umbrella buckets and `< 0.10 mi` overlap stubs) next to Austin's May 2026 Scenario 3 scores, deduplicated plain-English plan-bias audit, Area Demand Variant risers/droppers, and Austin 10-1 Council District scorecard.
- **Downloadable Open Outputs:** `docs/data/` (CSVs & GeoJSONs).
- **South 5th bikeway plan:** `docs/south-5th/`
  - Shows that South 5th carries more cars than NACTO allows on a shared street, and tests twelve ways to fix the route from Barton Springs Road to Banister Lane, from two half closures to nine full filters. The local traffic model runs in the browser. Method and results: `research/greenways/south_5th.md`. Rebuild with `scripts/18_build_south_5th_page.py`.

---

## Core Open-Data Findings

1. **Built-Today Reality (Nov 2026) vs. Unfunded Backlog:**
   - On today's built network (399 mi AAA complete), **40.8%** of short Austin commutes (<= 3 mi, 2024 Census LODES8) have a direct low-stress route, while **59.2%** are cut off or forced onto a >= 30% detour.
   - Completing the funded/in-construction pipeline (322 mi) brings that to **52.2%**; nearly half of the entire Bike Plan's connectivity payoff sits in the **773-mile unfunded backlog** (which reaches **90.8%**).
2. **Two-Tier Plan Gap (`Bike Plan (Not AAA)`):**
   - Starting from Austin's entire high-stress street grid reveals **236 frontage-free city street segments (73.8 corridor miles; 370 segments / 115.9 mi before frontage filtering)** where Austin's 2023 Bike Plan recommends protected bike lanes, yet the AAA network field is blank so they do not enter Austin's AAA prioritization or bond queue (e.g., `W 35th St`, `W Braker Ln`, `S Lamar Blvd`, `W Anderson Ln`, `N Lamar Blvd 38th-51st`).
3. **Paired Monotonic Parallel-Bypass Test:**
   - Each ~3-block high-stress segment is evaluated together with its ~1-mile corridor stretch on the same outer carriageway trip (from up to 400 m before the ~1-mile stretch to 400 m past it, capturing both carriageways on divided boulevards) over Austin's Built-Today low-stress network, short signalized arterial crossings, open corridor neighbors, and non-touching 150 m approach access zones. Because the single-segment graph is a strict relaxation of the ~1-mile closure graph (`w_seg <= w_ride` edge-by-edge), `0 <= alt_extra_m <= ride_extra_m` holds across all 1,294 segments.
   - **30.1% (389 segments)** have a calm local way around within 0.25 mi, **23.6% (306)** within 0.25-0.7 mi, **8.3% (107)** within 0.7-1.3 mi, and **38.0% (492)** have no calm route within 1.3 extra miles, separating true chokepoints like `Brodie Ln (Convict Hill Rd to W William Cannon Dr)` (no calm route within 1.3 extra miles) and `N Lamar Blvd (W 45th St to W 46th St)` (+0.77 mi) from corridors with calm parallel alternatives like `Guadalupe St (W 28th St to W 30th St)` (+0.04 mi) or `N Lamar Blvd (W 47th St to W 51st St)` (+0.13 mi).
   - With the ~1-mile stretch closed (median **0.82 mi**), `Red River St (Duncan Ln to E 38th St)` steps from a +0.31 mi local zigzag to a +0.91 mi detour, and **52.6% (681 segments)** have no calm route within 1.3 extra miles.
4. **Long Rides vs. Local Connectivity (supplementary):**
   - Of the 817 unbuilt Bike Plan segments (Unfunded AAA + Bike Plan not AAA), **101** are in the top quarter for long rides only (arterials such as `S 1st St`, `RM 2222`, `W Gate Blvd`, `W Parmer Ln`), **108** for local connectivity only (collectors such as `Brodie Ln`, `Boulder Ln`, `Avery Ranch Blvd`, `Nuckols Crossing Rd`), and **124** for both (`W Parmer Ln`, `RM 2222`, `RM 620 N`, `Jollyville Rd`, `Dessau Rd`, `Crossing Pl`).
   - Only **6%** of core segments lack a calm route for a longer ride (vs. **72%** outside high-demand areas). Among **275 completed city projects**, long-ride workhorses cluster in the central high-demand areas, while single-link barrier crossings like `Steck Ave` across MoPac (~241,000 residents + jobs) and `S Congress Ave` across Ben White / Williamson Creek (~197,000) hold major parts of the calm network together even when signalized arterial crossings are allowed.

---

## Reproducible Open-Data Pipeline

Requires Python 3.12 (`uv`), Node.js (for `node --check` inline JS verification), and `osmium-tool` (`sudo apt-get install osmium-tool`).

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
.venv/bin/python scripts/12_run_segment_grid_scoring.py   # scores 1,294 segments & writes 212 corridor projects by segment
.venv/bin/python scripts/15_run_ride_roles.py             # supplementary: long rides vs. local connectivity (add --force to re-route trips)

# 4. Build map geometry payload (when segment geometry changes) & refresh all embedded data + exports under docs/
.venv/bin/python scripts/11_build_interactive_map.py
.venv/bin/python scripts/13_build_public_site.py          # invokes 14_refresh_site_data.py, syncs docs/data/, and runs node --check on all 5 pages
```

### Optional Strava Metro Integration
To layer proprietary Strava Metro ridership data onto the open-data baseline (measuring revealed vs. latent suppression without committing proprietary data), place exports into the git-ignored `data/raw/strava_metro/` folder (see [data/raw/strava_metro/README.md](data/raw/strava_metro/README.md)) and run:

```bash
.venv/bin/python scripts/07_integrate_strava_metro.py
```

---

## Open Data Sources

- **City of Austin Open Data / ArcGIS Online:** All Ages & Abilities (AAA) Bicycle Priority Network buildout tracker, CTN Bicycle Level of Comfort (with slope, posted speed, recommended facility), ASMP Street Network & Bike Plan, Urban Trails, Vision Zero Crashes (2021-2026) & High-Injury Networks, Parks, Creeks, Lakes, Railroads, Council Districts.
- **TxDOT Open Data:** Roadway Inventory (2024), AADT, Observed Operating Speeds (`ALLSPEED`).
- **U.S. Census Bureau:** 2024 LODES8 Origin-Destination (`OD`), Workplace (`WAC`), and Residence (`RAC`) job flows; 2020 Decennial Census Blocks; 2024 ACS 5-Year Block Group Summary Files.
- **OpenStreetMap & CapMetro GTFS:** Daily BBBike Austin extract & weekday transit stop departure frequencies.
