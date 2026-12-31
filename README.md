# Austin Bike Gaps (`austin-bike-gaps`)

**A reproducible, open-data network analysis and interactive street-level map of Austin's bicycle network gaps, missing links, and prioritization opportunities.**

Built for public exploration, civic research, and transparent comparison against Austin's **All Ages and Abilities (AAA) Bicycle Priority Network**.

---

## Live Interactive Tools (GitHub Pages)

Once GitHub Pages is enabled for the `/docs` folder on `main`:

- **Central Hub & Overview:** `docs/index.html` — Landing page connecting the Bike Plan & Gaps analysis, Top-Priority Spending Plan, and Neighborhood Bikeways exploration.
- **Bike Plan & Gaps Report:** `docs/evaluation.html` — Empirical evaluation of Austin's 2023 Bike Plan and AAA pipeline, scoring methodology, plan-bias audit, and 10-1 Council District scorecard.
- **Interactive Street Map:** `docs/map.html` — **1,219 high-stress ~3-block city street segments** across Austin with live priority sliders, parallel-bypass detour testing, City AAA project layers, and full City of Austin street basemap.
- **From Your Door (Address Explorer):** `docs/front-door.html` — Client-side address-level routing tool showing calm destinations within 3 miles today, after construction, after the $40M Priority Plan, and under the Full Bike Plan, plus the highest-impact single missing link from any address.
- **Top-Priority Spending Plan:** `docs/spending-plan.html` — Interactive budget explorer ranking **144 protected-lane gaps and 11 Neighborhood Bikeways** together by impact per dollar ($5M–$67.8M), explaining how it builds on the Bike Plan & Gaps evaluation and featuring five broader strategies.
- **Neighborhood Bikeways Hub:** `docs/neighborhood-bikeways.html` — Interactive map and complete index of all **11 Neighborhood Bikeways** explored, plus an interactive comparison of speed cushions, short protected lanes, half closures, and full traffic diverters tested across five corridors (Tisdale–Grover, Bluebonnet–Clawson, Wilson, Woodhue, Merriwood–Lunar).
- **South 5th Street Diverter Plan:** `docs/south-5th/` — Block-by-block interactive curb-level map and browser traffic model testing twelve traffic-calming designs along South 5th Street (Barton Springs Rd to Banister Ln), including a build-your-own diverter tester.
- **Long Rides vs. Local Connectivity:** `docs/ride-roles.html` — Splits the 1,219 street segments and 298 completed city projects by long-ride vs. local-connectivity roles.
- **Searchable Data Tables & Open Downloads:** `docs/dashboard.html` and `docs/data/` (CSVs & GeoJSONs).

---

## Core Open-Data Findings

1. **Built-Today Reality (Dec 2026) vs. Unfunded Backlog:**
   - On today's built network (401 mi AAA complete), **46.5%** of short Austin commutes (<= 3 mi, 2024 Census LODES8) have a direct low-stress route, while **53.5%** are cut off or forced onto a >= 30% detour.
   - Completing the funded/in-construction pipeline (287 mi) brings that to **58.4%**; three quarters of the gain still to come sits in the **804-mile unfunded backlog** (which reaches **94.2%**). Five projects the City lists as active are counted as unfunded because they are only studies, held or cancelled (`moped_active_but_not_funded` in `config/study_area.yaml`).
2. **Two-Tier Plan Gap (`Bike Plan (Not AAA)`):**
   - Starting from Austin's entire high-stress street grid reveals **204 frontage-free city street segments (64.2 corridor miles)** where Austin's 2023 Bike Plan recommends protected bike lanes, yet the AAA network field is blank so they do not enter Austin's AAA prioritization or bond queue (e.g., `W Anderson Ln`, `S Lamar Blvd` at Ben White, `Oak Knoll Dr`, `N Ranch Rd 620`, `W Braker Ln`).
3. **Paired Monotonic Parallel-Bypass Test:**
   - Each ~3-block high-stress segment is evaluated together with its ~1-mile corridor stretch on the same outer carriageway trip (from up to 400 m before the ~1-mile stretch to 400 m past it, capturing both carriageways on divided boulevards) over Austin's Built-Today low-stress network, short signalized arterial crossings, open corridor neighbors, and non-touching 150 m approach access zones. Because the single-segment graph is a strict relaxation of the ~1-mile closure graph (`w_seg <= w_ride` edge-by-edge), `0 <= alt_extra_m <= ride_extra_m` holds across all 1,219 segments.
   - **28.6% (349 segments)** have a calm local way around within 0.25 mi, **23.5% (286)** within 0.25-0.7 mi, **9.3% (113)** within 0.7-1.3 mi, and **38.6% (471)** have no calm route within 1.3 extra miles, separating true chokepoints like `Brodie Ln (Convict Hill Rd to W William Cannon Dr)` (no calm route within 1.3 extra miles) and `N Lamar Blvd (W 45th St to W 46th St)` (+0.77 mi) from corridors with calm parallel alternatives like `Guadalupe St (W 28th St to W 30th St)` (+0.04 mi) or `N Lamar Blvd (W 47th St to W 51st St)` (+0.13 mi).
   - With the ~1-mile stretch closed (median **0.90 mi**), `Red River St (Duncan Ln to E 38th St)` steps from a +0.31 mi local zigzag to a +0.91 mi detour, and **54.8% (668 segments)** have no calm route within 1.3 extra miles.
4. **Long Rides vs. Local Connectivity (supplementary):**
   - Of the 810 unbuilt Bike Plan segments (Unfunded AAA + Bike Plan not AAA), **110** are in the top quarter for long rides only (arterials such as `Brodie Ln`, `W Parmer Ln`, `S 1st St`, `W William Cannon Dr`), **105** for local connectivity only (collectors such as `N Lake Creek Pkwy`, `Boulder Ln`, `Avery Ranch Blvd`, `La Crosse Ave`), and **116** for both (`RM 2222`, `W Parmer Ln`, `RM 620 N`, `Jollyville Rd`, `Dessau Rd`, `Crossing Pl`).
   - Only **4%** of core segments lack a calm route for a longer ride (vs. **72%** outside high-demand areas). Among **298 completed city projects**, long-ride workhorses cluster in the central high-demand areas, while single-link barrier crossings like `S Congress Ave` across Ben White / Williamson Creek (~204,000 residents + jobs) and `Steck Ave` across MoPac (~143,000) hold major parts of the calm network together even when signalized arterial crossings are allowed.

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
.venv/bin/python scripts/09_prioritize_built_network.py
.venv/bin/python scripts/06_district_scorecard.py         # after 09: it uses the same full plan
.venv/bin/python scripts/10_run_propensity_variant.py
.venv/bin/python scripts/12_run_segment_grid_scoring.py   # scores 1,219 segments & writes 204 corridor projects by segment
.venv/bin/python scripts/15_run_ride_roles.py             # supplementary: long rides vs. local connectivity (add --force to re-route trips)

# 4. Build map geometry payload (when segment geometry changes) & refresh all embedded data + exports under docs/
.venv/bin/python scripts/11_build_interactive_map.py
.venv/bin/python scripts/13_build_public_site.py          # invokes 14_refresh_site_data.py, syncs docs/data/, and runs node --check on all 5 pages
```

After changing the code or the raw data, rebuild from step 2 with `scripts/03_build_network.py --force`; later steps notice and re-route their trips. If your `data/raw/` was downloaded before the December 2026 fixes, delete `data/raw/transit/capmetro_stops_freq.parquet` and run step 1 again: bus departures are counted differently and two City layers are new (`moped_built_lines`, `ctn_speed_limits`).

Small tests for the fixes: `PYTHONPATH=src .venv/bin/python -m unittest discover tests`.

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
