# What Should Austin Build First with $40M?

*Updated December 2026. All accessibility figures are modeled network access rather than observed ridership.*

## Summary

To maximize the number of Austin residents with a safe, direct bike route on a limited budget, the highest-impact protected-lane package is the **143 street segments in [`first_40M_list.csv`](first_40M_list.csv)**, built in priority order. Together they total **58.6 miles** at an estimated **$38.6M**. Counting only completed bikeways and projects already under construction as the starting baseline, this package gives **11,305 additional short-distance commuters** a calm, direct route—lifting coverage from **38,169 (49.6%) to 49,474 (64.3%)** out of 76,913 Austin commutes under 3 miles.

| Budget Tier | Miles | Segments | Short Commuters with a Calm Route | Share of ≤ 3 mi Commutes | Combined Access Score |
|---|---:|---:|---:|---:|---:|
| Completed + under construction only | — | — | 38,169 | 49.6% | 48.8 |
| $5M | 10.2 | 25 | 42,757 | 55.6% | 53.3 |
| $10M | 18.2 | 44 | 44,580 | 58.0% | 55.8 |
| $15M | 26.5 | 63 | 46,060 | 59.9% | 58.0 |
| $25M | 42.7 | 98 | 47,826 | 62.2% | 60.6 |
| $40M ($38.6M total) | 58.6 | 143 | 49,474 | 64.3% | 63.0 |

The **Combined Access Score** averages two measures: (1) the share of commutes under 3 miles and (2) the share of nearby everyday destinations within 3 miles reachable on a low-stress route no more than 30% longer than the direct street route. To avoid overfitting, projects were selected on one half of trips and scored on the held-out half. For scale, building the entire unfunded Bike Plan reaches a score of **90.8** at an estimated cost of roughly **$1.5 billion**.

**For the combined priority plan that ranks both protected bike lanes and Neighborhood Bikeways together, see [`one_list.md`](one_list.md)** (also published interactively on the site's **Spending Map**, its landing page).

---

## Why Only Construction Projects Count as Built Here

The City of Austin's project tracker labels many corridors as "Active," a category spanning everything from early corridor studies to final engineering design. Because only about 1% of Active bikeway entries currently list an expected completion date, this spending analysis treats **only completed bikeways and projects already under construction** as part of the starting network. Active projects in design or study are evaluated as open gaps alongside unfunded corridors.

The City's 2026 Local Mobility Annual Plan is a sharper test: only about 11% of the tracker's active miles are on it. [`mobility_plan_2026.md`](mobility_plan_2026.md) compares it with our list.

The combined list goes one step further. It counts 23 City projects that likely have money as built and leaves them off ([`one_list.md`](one_list.md#what-likely-has-money-already)). The list on this page does not: 13 of its 143 segments, $3.0M in all, belong to those City projects. The combined list also leaves off freeway frontage roads, which are TxDOT's to plan. Two segments here are frontage roads, on US 290 and on East Koenig beside it ($0.4M). And 17 segments ($5.3M) are road diets on streets that turned out to carry too many cars for one, like William Cannon ([`road_diets.md`](road_diets.md)). The combined list prices those as a path behind the curb, which takes them off it.

- This stricter baseline removes 68 miles of high-stress arterials—including stretches of North Lamar, East Riverside, US 290, South Lamar, and South 1st—from the assumed starting network.
- Baseline short-commute coverage shifts from **58.4%** (used in the site's Bike Plan evaluation, which counts Active City projects as part of the funded pipeline) down to **49.6%** (after resolving a handful of minor map-stitching links).
- Thirty-three of the 143 priority segments (15.5 miles, $9.0M) overlap an Active City project; those are flagged in the `active_city_project` column of `first_40M_list.csv`.
- Roughly 18 miles of corridors slated for full reconstruction under Project Connect light rail or the I-35 Capital Express program (such as East Riverside) are excluded from the candidate pool so near-term bike funds are not spent ahead of major highway or rail excavation. That includes all of Guadalupe up to North Lamar, and North Lamar from there to Crestview, because that stretch is the first planned extension of the line. North Lamar south of Guadalupe stays in the pool.

---

## Why Cost-Aware Selection Makes Such a Large Difference

Gain in Combined Access Score for the same $40M budget across different selection strategies:

| Selection Method | Access Score Gain (Points) |
|---|---:|
| **Cost-aware network optimization (`first_40M_list.csv`)** | **+14.3** |
| Site gap score divided by segment cost | +11.7 |
| Site gap score divided by cost per mile | +11.0 |
| City of Austin Scenario 3 score divided by cost | +7.4 |
| Cheapest segments first | +6.7 |
| Site gap ranking top-down (ignoring cost) | +3.8 |
| City Scenario 3 ranking top-down (ignoring cost) | +2.2 |
| Random Bike Plan segments | +0.8 |

*(The cost-aware list gave up 0.3 points after a street-by-street City-records verification removed already-built or invalid segments; the comparison baselines were not screened the same way.)*

---

## Sensitivity Checks & Risks

Share of the $40M gain retained when the spending list is re-selected under stricter real-world constraints:

| Constraint Scenario | Share of $40M Gain Retained |
|---|---:|
| High-end unit costs across all projects (original list rises to ~$82M) | 75% |
| Minimum project length of 0.5 miles (excluding short gap closures) | 71% |
| No road diets allowed (building shared-use paths behind the curb instead) | 64% |

Key caveats to keep in mind before moving to design:

- **19 segments (7.0 miles, $3.8M)** carry open technical questions that require City confirmation (for example, parking relocation or coordination with transit construction). Excluding them leaves the $40M score at 61.3.
- **18 segments ($4.1M)** use placeholder planning costs because street-width records were incomplete.
- **Geographic balance:** Purely maximizing citywide access per dollar allocates roughly $1.0M to Council District 1 versus over $6M each in Districts 6 and 7. Real bond packages typically balance cost-effectiveness with geographic equity.
- **Short gap projects:** 106 of the 143 segments are under half a mile long, reflecting how frequently a single short bottleneck disconnects otherwise calm neighborhood networks.

---

## Verification & Pipeline Accuracy Fixes

- **Independent routing check:** Running an independent routing script (`python -m atx_bike.packages.recheck`) against the site's network files yields 11,272 additional short commuters (49.3% to 63.9%), matching the 11,305 figure above within 0.3%.
- **Alternate commute year:** Re-scoring against 2022 Census LODES commutes produces virtually identical results (49.4% to 64.0%).
- **City record screening:** Every selected segment was cross-checked against City bikeway maps, the Moped project tracker, posted speed limits, and traffic counts. Three entries were removed during screening (Escarpment south of SH 45 where buffered lanes were completed in January 2026, a completed section of Slaughter Lane, and a highway ramp). Field visits have not yet been conducted.

### Eight Data-Pipeline Fixes Applied Across the Site

While validating this spending plan, eight accuracy bugs were uncovered and fixed in the core network pipeline:

| Short Commutes (≤ 3 mi) with a Calm Route | Previous Pipeline | Corrected Pipeline |
|---|---:|---:|
| Built today | 40.8% | 46.5% |
| Funded / active City pipeline | 52.2% | 58.4% |
| Full 2023 Bike Plan | 90.8% | 94.2% |

1. **Curved & overlapping projects:** City Moped projects are now matched piece-by-piece rather than by overall bearing, recovering ~16 miles of previously missed funded bikeways and including projects outside the standalone AAA layer.
2. **City posted speed limits:** Official City posted speed limits are now checked before assuming a default speed from road class, correcting ~47 miles assumed to be 35 mph (actually 25–30 mph) and ~20 miles in the opposite direction.
3. **Weekday bus frequency:** CapMetro GTFS departures now count a single typical Wednesday instead of summing across overlapping seasonal schedules (previously overcounted by a median factor of 8.7x). Rail station detection in `ingest/transit.py` has also been updated to include light rail (`route_type=0`, used by the Red Line) alongside commuter rail.
4. **Crossing signal tags:** OpenStreetMap `crossing:signals=no` tags are no longer misread as signalized intersections (removing 3,974 false signal flags).
5. **Offset intersections:** Cross-street intersections mapped within 15 meters of each other (such as W 6th at Blanco) now count as a single crossing rather than forcing a synthetic arterial jog.
6. **Connected commute origins:** Commutes whose nearest street node sat on a disconnected cul-de-sac or private stub are now snapped to the main connected network rather than silently dropped (restoring ~7,500 commutes, from 69,390 to 76,913).
7. **Consistent Full-Plan accounting:** Finished and funded facilities not listed in older plan layers are now preserved in both the Full-Plan benchmark and the Council District scorecard.
8. **Directional unsignalized crossings:** Under the strict signalized-crossing rule, unsignalized arterial intersections now block only crossing the busy street rather than disconnecting calm streets on the same side of the arterial (raising strict largest-island population coverage from 29.0% to 48.2%).

In addition, five projects listed as "Active" in the City tracker that are currently only studies or on hold (Loop 360, Brodie Ln, YBC Trail, Menchaca Rd, and William Cannon Dr) are treated as unfunded via `moped_active_but_not_funded` in `config/study_area.yaml`.

---

## Guide to Research Files

| File | Scope |
|---|---|
| [`one_list.md`](one_list.md), `one_list.csv`, `one_list_added.csv` | Combined priority ranking of protected lanes and Neighborhood Bikeways by impact per dollar, plus five strategic extensions |
| [`greenways/README.md`](greenways/README.md) | Citywide evaluation of 9 Neighborhood Bikeway corridors and comparison with protected lanes |
| [`greenways/south_5th.md`](greenways/south_5th.md) | Block-by-block traffic model and diverter plan for South 5th Street (Barton Springs Rd to Banister Ln) |
| [`greenways/five_streets.md`](greenways/five_streets.md) | Block-by-block traffic-calming plans for the other eight Neighborhood Bikeways, plus the dropped Grover plan |
| `first_40M_list.csv` | Segment-by-segment $40M protected-lane priority list with costs at the older flat prices, treatments, and City confirmation notes |
| `high_cost_projects.csv` | Left-out projects with a big impact that only their price keeps off the list (`python -m atx_bike.greenways.gaps big`) |
| [`road_diets.md`](road_diets.md), `traffic_counts.csv` | When a street is too busy for a road diet, which ones came off the combined list, and the best traffic count for each block |
| [`project_costs.md`](project_costs.md), `project_costs.csv`, `project_costs_check.csv`, `project_costs_known.csv`, `unit_prices.csv` | Costs built up street by street, checked against 27 City projects. The combined list uses them for lanes and Neighborhood Bikeways |
| `gap_status.csv` | Where each of the 1,219 street gaps stands on the combined list, and why the rest were left out (`python -m atx_bike.greenways.gaps`) |
| [`city_projects.md`](city_projects.md), `city_project_facts.csv` | How much each finished, funded or planned City bikeway adds for its cost, scored two ways, and what was not ranked |
| `off_aaa_map.csv` | Projects that are mostly missing from the City's AAA map (`python -m atx_bike.greenways.city_maps`) |
| [`front_door.md`](front_door.md) | Methodology and 500-resident evaluation of the interactive "From Your Door" access tool |
| `red_team_model.md`, `red_team_built.md`, `red_team_facts.md` | Independent stress tests of the network model, City project status, costs, and legislative context |
| `costs_and_bond.md`, `sb441_rules.md`, `unit_costs.csv` | Austin unit construction costs, bond timeline, and analysis of Texas SB 441 |
| `val_metrobike.md`, `val_city.md` | Empirical comparisons against MetroBike ridership and Austin crash records |
| `opt_search.md`, `opt_dollars.md`, `opt_mincut.md`, `buildability.md`, `crossings.md` | Optimization methodology notes (methods remain current; numeric tables predate the December 2026 pipeline fixes) |

To reproduce the $40M list from local data outputs: run `python -m atx_bike.packages.problem`, follow the steps at the top of `src/atx_bike/packages/opt_final.py`, and run `python -m atx_bike.packages.finalize`.
