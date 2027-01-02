# Austin Bike Gaps (`austin-bike-gaps`)

**A reproducible, open-data network analysis and interactive street-level map of Austin's bicycle network gaps, missing links, and prioritization opportunities.**

Built for public exploration, civic research, and transparent comparison against Austin's **All Ages and Abilities (AAA) Bicycle Priority Network**.

---

## Live Interactive Tools (GitHub Pages)

Once GitHub Pages is enabled for the `/docs` folder on `main`:

- **Spending Map (landing page):** `docs/index.html` — Interactive map of where the next bike dollars go furthest: **124 protected-lane gaps and 9 Neighborhood Bikeways** ranked together once construction costs are counted, with budget buttons, switches for the top 10 high-cost, high-impact projects and for City projects that are likely funded already (neither is on the list), and an overview of every part below it.
- **1. Bike Plan Report:** `docs/evaluation.html` — Empirical evaluation of Austin's 2023 Bike Plan and AAA pipeline, scoring methodology, plan-bias audit, and 10-1 Council District scorecard, plus good projects missing from the City's AAA map.
- **2. Gap Map:** `docs/map.html` — **1,219 high-stress ~3-block city street segments** ranked by need, with no costs: live priority sliders, parallel-bypass detour testing, City AAA project layers, and full City of Austin street basemap. Each street also says where it stands on the spending map.
- **3. Neighborhood Bikeways:** `docs/neighborhood-bikeways.html` — Map and index of all **9 Neighborhood Bikeways**, led by South 5th. Each route has a report in `docs/bikeways/` that models car traffic block by block and compares speed cushions, short protected lanes, half closures, and full traffic diverters.
  - **South 5th:** `docs/south-5th/` — The same report with more designs to compare (Barton Springs Rd to Banister Ln), drive times from any block, and a build-your-own diverter tester that runs the traffic model in the browser.
- **4. Spending Details:** `docs/spending-plan.html` — A map of how each project would be built (in the street, off the street, or as a Neighborhood Bikeway) and why prices differ, then the full ranked list behind the landing map ($5M–$57.8M) with the 20 high-cost, high-impact projects at the bottom in orange (sort by most per dollar or most people, or show only the high-cost ones), how the plan compares with other ways to spend the money, five broader strategies, the City projects that likely have money already, and methods.
- **From Your Door (Address Explorer):** `docs/front-door.html` — Client-side address-level routing tool showing calm destinations within 1, 2, 3 or 5 miles today, after construction, after the first $40M of our list, and under the Full Bike Plan, plus the highest-impact single missing link from any address.
- **Long Rides vs. Local Connectivity:** `docs/ride-roles.html` — Splits the 1,219 street segments and 298 completed city projects by long-ride vs. local-connectivity roles.
- **Searchable Data Tables & Open Downloads:** `docs/dashboard.html` and `docs/data/` (CSVs & GeoJSONs).

### Standalone pages

Nothing on the website links to these two. Open them from here:

- **[The Most Bike-Friendly Parts of Austin](https://adelavega.github.io/austin-bike-gaps/bike-friendly/)** (`docs/bike-friendly/`) — The reverse of the gap map: how many places are already a calm ride away from every block with residents, today and once current construction is done, with 100 neighborhoods. It can also show [the share of nearby places](https://adelavega.github.io/austin-bike-gaps/bike-friendly/#share), which is the From Your Door score. Data: [`bike_friendly_neighborhoods.csv`](docs/data/bike_friendly_neighborhoods.csv).
- **[City Bike Projects, Scored](https://adelavega.github.io/austin-bike-gaps/city-projects/)** (`docs/city-projects/`) — How much each of 179 City bike projects, finished since 2015 or on the way, adds for its cost: 148 beat the bar for our own $40M list on at least one of two scores, and 15 fall below half of it on both. Methods: [`research/city_projects.md`](research/city_projects.md). Data: [`city_projects.csv`](docs/data/city_projects.csv) and [what was not ranked](docs/data/city_projects_not_ranked.csv).

---

## Core Open-Data Findings

1. **Built-Today Reality (Dec 2026) vs. Unfunded Backlog:**
   - On today's built network (401 mi AAA complete), **46.5%** of short Austin commutes (<= 3 mi, 2024 Census LODES8) have a direct low-stress route, while **53.5%** are cut off or forced onto a >= 30% detour.
   - Completing the funded/in-construction pipeline (287 mi) brings that to **58.4%**; three quarters of the gain still to come sits in the **804-mile unfunded backlog** (which reaches **94.2%**). Five projects the City lists as active are counted as unfunded because they are only studies, held or cancelled (`moped_active_but_not_funded` in `config/study_area.yaml`).
2. **Two-Tier Plan Gap (`Bike Plan (Not AAA)`):**
   - Starting from Austin's entire high-stress street grid reveals **204 city street segments (64.2 corridor miles)** where Austin's 2023 Bike Plan recommends protected bike lanes, yet the AAA network field is blank so they do not enter Austin's AAA prioritization or bond queue (e.g., `W 24th St`, `S Lamar Blvd` at Ben White, `Oak Knoll Dr`, `W Braker Ln`). 32 of the 204 are freeway frontage roads under an ordinary street name, like `E Anderson Ln`; the spending plan leaves those to TxDOT.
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
.venv/bin/python scripts/13_build_public_site.py          # invokes 14_refresh_site_data.py, syncs docs/data/, and runs node --check on every page

# 5. Rank protected lanes and Neighborhood Bikeways together with costs (after the lane list and the bikeway search: see research/README.md
#    and research/greenways/README.md), label every gap, & build the spending and bikeway pages
PYTHONPATH=src .venv/bin/python -m atx_bike.greenways.together  # the single ranked list (research/one_list.csv)
PYTHONPATH=src .venv/bin/python -m atx_bike.greenways.gaps measure 0 1 && PYTHONPATH=src .venv/bin/python -m atx_bike.greenways.gaps write  # where each of the 1,219 gaps stands
.venv/bin/python scripts/20_build_spending_map.py         # landing-page map data
.venv/bin/python scripts/18_build_bikeway_data.py         # block-by-block traffic data for each bikeway report
.venv/bin/python scripts/19_build_spending_and_bikeways.py
.venv/bin/python scripts/17_build_front_door.py
PYTHONPATH=src .venv/bin/python scripts/21_build_bike_friendly.py   # after 17 and 20: it runs the routing code in front-door.html; --check tests the ranking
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
