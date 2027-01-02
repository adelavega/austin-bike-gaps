# Combined Spending Plan: Protected Bike Lanes and Neighborhood Bikeways

*Updated January 2027. This analysis ranks the [$40M protected-lane priority list](README.md) and the [9 Neighborhood Bikeways](greenways/README.md) on a single cost-effectiveness scale. All figures measure modeled riding comfort and access rather than observed ridership.*

## Core Recommendation

**Prioritize the first $15M of [`one_list.csv`](one_list.csv)**—a mix of **40 targeted protected-lane gap closures** and **3 high-impact Neighborhood Bikeways** (Bluebonnet/Clawson, South 5th, and East 2nd).

For $15M, this combined package gives roughly **13,500 additional Austin commuters** a comfortable, direct bike route—outperforming spending **$29.2M on protected lanes alone** (roughly 8,800 commuters on the same metric).

| Cumulative Budget | Total Projects | Protected Lanes | Neighborhood Bikeways | Miles | Comfort Gain Index | New Easy Commuters | Share of ≤ 5 mi Commutes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Completed + under construction only | — | — | — | — | — | — | 25.1% |
| Plus City projects likely funded already (the starting point) | 23 | 23 | 0 | 24 | — | — | 27.9% |
| **$5M** | 16 | 16 | 0 | 8 | 14,212 | 8,206 | 34% |
| **$10M** | 27 | 25 | 2 | 18 | 20,154 | 11,257 | 37% |
| **$15M (Recommended Phase 1)** | 43 | 40 | 3 | 24 | 24,215 | 13,543 | 38% |
| **$25M** | 71 | 67 | 4 | 35 | 30,110 | 16,300 | 41% |
| **$40M** | 98 | 91 | 7 | 60 | 35,868 | 19,019 | 43% |
| **Full List ($57.2M)** | 135 | 126 | 9 | 79 | 37,514 | 19,706 | 43% |

### How This Metric Differs from the Bike Plan Evaluation

- **Trip scope:** This combined ranking evaluates all **127,703 Austin commutes under 5 miles** plus everyday neighborhood trips. By contrast, the main Bike Plan evaluation and the protected-lane-only $40M list score the **76,913 commutes under 3 miles** on a pass/fail calm-route test (LTS ≤ 2).
- **Comfortable ("easy") route definition:** A trip counts as easy when the perceived riding effort—accounting for hills, turns, unsignalized crossings, and traffic volume—is no more than **30% higher** than the shortest direct path.
- **Comfort Gain Index ("Benefit"):** Total kilometers of lower-stress riding gained per 100,000 commutes and 100,000 everyday trips. Projects are ordered by comfort gain per dollar spent.
- **Baseline:** Completed bikeways, projects under construction, and 23 City projects that likely have money already count as built before anything is ranked. Projects listed only as "Active" in design or study are treated as open gaps.

## What likely has money already

The list should show what *new* money could buy, so streets the City is already paying for are left off it. [`funded_projects.csv`](funded_projects.csv) has the 23 City projects that count ([map lines](funded_projects.geojson)). On the site they are hidden behind a switch. A project counts when all three hold:

1. It builds protected lanes or a path along the street. Paint, signs, speed cushions, a single intersection or a study is not enough.
2. It is on the City's 2026 mobility plan, or has construction money from a bond or a grant.
3. It is not on hold or cancelled.

[`not_funded_projects.csv`](not_funded_projects.csv) has 14 City projects that failed, and why. Those streets stay on our maps. South 5th is one: it is on the City's plan for signs and markings only.

**If the City builds none of them,** 40 of the 43 projects in the first $15M would still be there, and two of the other three would make the first $20M. The third, a short gap on Woodward, only pays off once the City finishes St. Elmo. We tested that by ranking again without them (`python -m atx_bike.greenways.together order unfunded 0.25`).

Sources, read in December 2026: the 2026 mobility plan, the City's map of bond projects, its project tracker and its project pages. Three things to know:
- The sources disagree on whether Slaughter between South Congress and Bluff Springs is finished. It counts as built either way.
- The City's summary of FM 969 does not say what kind of bike lanes it will get.
- Off-street trails with money, like the Bergstrom Spur, are not in our model.

Rebuild with `python -m atx_bike.greenways.funded`.

## Road diets that came off the list

In January 2027 we found that many of our traffic counts were far too low, so some streets on the list were too busy for the road diet we had priced. Fifteen projects came off, including William Cannon, West Anderson, West Braker and the south end of South 1st. They need a path behind the curb at about ten times the price. Those that still help the most people are on the [high-cost list](#left-off-for-their-price-alone).

Four road diets stay, marked borderline: South 1st from Riverside to Live Oak, Jollyville from Arboretum to Taylor Draper, Windsor from Hartford to West 24th, and East Stassney from South Congress to Jacaranda. East Stassney was among the fifteen and came back later that month. It ranks #13, for about $0.8M and 660 commuters. [`road_diets.md`](road_diets.md) has the counts, what Austin has done before, and the rule.

## South Congress at Williamson Creek

Mockingbird to Ramble ranks #17, for about $0.7M and 570 commuters. It was #61 at $1.4M, priced as a path behind the curb. The creek bridge turned out to be wide enough for protected lanes, and only about 500 feet south of it needs a path. [`road_diets.md`](road_diets.md#south-congress-at-williamson-creek) has the measurements.

## Freeway frontage roads are left out

Freeway frontage roads are planned by TxDOT along with their freeways, so none are on the list or counted as gaps for Austin's bike budget. A block is a frontage road when both hold: it is a state road, and it runs within 100 m of a freeway's main lanes, in the same direction, for most of its length. The street's name does not matter.

That took four projects off in January 2027: East Anderson beside US 183 (it was on the high-cost list, 2.3 miles at $13.8M for about 440 commuters), a piece of the South MoPac service road, a piece of the US 290 frontage, and East Koenig beside US 290. It did not change the first $15M. A few near-ties further down traded places.

The high-cost list also leaves out state highways posted at 60 mph or more along most of a project. That keeps East Parmer off it.

State roads that are ordinary streets stay, like South Congress from Mockingbird to Ramble, West Koenig, West Parmer and East MLK. The rule is `frontage` in `src/atx_bike/greenways/city_maps.py`.

## Missing from the City's AAA map

The City plans its next bike projects from its All Ages and Abilities (AAA) map. 120 of our 135 projects are mostly or fully on it. [`off_aaa_map.csv`](off_aaa_map.csv) lists the 15 that are not, and 4 of the high-cost projects below.

Three stand out:
- **South 1st, Riverside to Live Oak (#5).** $0.7M for about 870 commuters, and about 90% of it is missing. South 5th, a few blocks west, is on the map. With South 5th built first, South 1st still adds about 690 commuters (`python -m atx_bike.greenways.city_maps south5th`).
- **West 24th, Windsor to Guadalupe (#30).** $0.5M for about 240 commuters. Only the west end is on the map.
- **North Lamar, West 34th to where Guadalupe joins it.** High cost, at $7.3M for about 540 commuters. None of it is on the map.

"On the map" means the City's AAA project tracker or its May 2026 map of AAA streets without money has a line along the street, within 22 m and in the same direction. A project is listed when less than half of its length has one. Rebuild with `python -m atx_bike.greenways.city_maps`.

---

## Comparison Against Single-Mode Lists

| Strategy | New Easy Commuters ($15M) | New Easy Commuters ($40M) | Comfort Index ($15M) | Comfort Index ($40M) |
|---|---:|---:|---:|---:|
| **Combined Priority Plan (`one_list.csv`)** | **13,500** | **19,000** | **24,215** | **35,868** |
| Protected lanes + Neighborhood Bikeways merged without new gaps | 10,100 | 12,800 | 19,306 | 25,413 |
| Protected-lane $40M list in its own order | 6,400 | 8,800 *($29.2M of it still fits and needs money)* | 14,449 | 19,015 |
| Neighborhood Bikeways alone | 4,100 | 4,100 *(all 9 = $12.0M)* | 7,103 | 7,103 |

Two factors drive the improvement:
1. **Each tool works where it fits best:** Protected lanes close irreplaceable arterial bottlenecks (bridges, highway crossings, short commercial gaps), while Neighborhood Bikeways open long parallel residential corridors at a fraction of arterial construction cost.
2. **35 newly identified short gaps:** Re-running the search under the comfort-weighted model uncovered 35 additional high-return street gaps (10.2 miles, $15.6M), cataloged in [`one_list_added.csv`](one_list_added.csv). Two more were added by hand in January 2027, East Highland Mall and East St. Elmo, after the City's records showed that lanes fit inside the street. Then 11 more joined. Far West has room for bike lanes in the street (see below). The others earn a place now because funded City projects no longer use up the first $40M, and some connect to those projects, like East Oltorf from Schriber to I-35. One more, the middle block of East Stassney, joined with its road diet. Three more joined when we tested blocks that had [no traffic count](road_diets.md#streets-with-no-count-at-all) again: Morado Circle, Great Hills by Rain Creek, and Monterey Oaks. Some of the 52 have since turned out to have City money and are left off.

*(Note: The comparison slightly favors this combined list because the earlier protected-lane-only $40M list was optimized for the pass/fail ≤ 3 mi metric rather than this comfort-weighted ≤ 5 mi metric.)*

---

## Where the 9 Neighborhood Bikeways Land

| Combined Rank | Neighborhood Bikeway | Cumulative Spend | Appears in First $20M Across 6 Sensitivity Tests |
|---:|---|---:|---:|
| 26 | Bluebonnet & Clawson | $8.1M | 6 of 6 |
| 27 | South 5th | $10.0M | 5 of 6 |
| 32 | East 2nd | $12.4M | 5 of 6 |
| 62 | Woodhue | $20.7M | 3 of 6 |
| 72 | Live Oak & Wilson | $26.3M | 3 of 6 |
| 85 | Medical Parkway to Woodrow | $33.0M | 2 of 6 |
| 92 | Northwest Hills to Jefferson | $38.2M | 0 of 6 |
| 101 | Merriwood & Lunar | $41.6M | 0 of 6 |
| 107 | Monroe | $43.9M | 0 of 6 |

East 5th came off the list in January 2027. It is part of the Lance Armstrong Bikeway, which has its own plans.

South 5th misses the top $20M in one sensitivity test. If traffic diverters are omitted, it drops to roughly $22M down the list.

Across six sensitivity tests—the baseline model plus variants removing traffic diverters, favoring Neighborhood Bikeways, reducing protected-lane comfort, doubling protected-lane costs, and doubling Neighborhood Bikeway costs—the overall ordering stays highly consistent (Spearman rank correlation 0.89 to 0.97), and **42 projects totaling $12.0M appear in the first $20M under every single scenario**.

### Far West: bike lanes where the right-turn lanes are now
Far West from Hart to MoPac ranks #2, priced as bike lanes in place of its right-turn lanes. The City's width records show 64 feet, with a right-turn lane along both curbs and two through lanes each way. OpenStreetMap shows the same layout on nearly every block. Taking the two turn lanes frees up about 24 feet, and we need 14. All four through lanes stay, for about 16,000 cars a day. The cost is about $0.3M, against $3.2M for a path behind the curb.

It is the only stressful 30 mph street in our data with that layout on both curbs. The City's street plan also calls for protected one-way lanes there, inside the street as it is. The City's tracker lists the project as "Active", but we found no construction money for it.

Two things need a check on the street. Cars would turn right from the through lane, or from short pockets at the big corners, so someone has to count those turns. And there are many driveways.

### Left off for their price alone
[`high_cost_projects.csv`](high_cost_projects.csv) lists 20 projects that are not on the list but would help at least 100 commuters each, and would make the first $40M if they fit inside the street. They need a separate path behind the curb (about $6M a mile, against about $0.6M for lanes in the street). High cost means the price keeps a project out of the first $40M. A few shorter paths are good enough value to make the list itself, like East Oltorf (#70) and Duval (#29 and #82). To find them, the left-out gaps on one street are joined into whole projects and measured together on top of the first $15M (`python -m atx_bike.greenways.gaps big`).

They are numbered by how many commuters each would help. Burnet is first, then Menchaca, South 1st south of Live Oak, North Lamar and West Parmer. The landing map shows the top 10 with a switch. Spending Details has all 20 and can also sort them by commuters per dollar or per mile. West MLK comes first either way.

**North Lamar from Parmer to US 183 is here for safety.** It is 4.5 miles, $25.2M and about 330 commuters. Even at a quick-build price it adds 6% less per dollar than the last projects into the first $40M, so on price alone it would just miss this list. But since 2021, 31 people walking, biking or scootering have been killed or seriously hurt within 30 meters of it, 16 of them killed. The next highest project on this list has 12. Safety is not in our scores, so we keep it by choice (`SAFETY` in `gaps.py`). `high_cost_projects.csv` has the same count for every project.

**Four of the 20 are borderline.** They could fit inside the street, for about a tenth of the price, with one small step past our rules:
- **West Oltorf (South Lamar to South Congress)** is 40 feet wide with four car lanes and about 14,000 cars a day. Two car lanes and a turn lane would leave about 10 feet. We ask for 14 feet, a 7-foot protected lane on each side. A two-way bike lane on one side needs about 10 or 11, and we only assume one where the Bike Plan names it.
- **Metric (Braker to Rutland)** has the room. Taking out a car lane would leave about 8,500 cars a day in each lane that stays, and our limit there is 7,500.
- **West MLK (Rio Grande to Guadalupe) and most of East MLK (E M Franklin to US 183)** have room for a two-way bike lane on one side if the car lanes get narrower. No car lane would go away. West MLK has painted bike lanes now.

**Parts of two more are borderline:** about 1.2 miles of Menchaca and 1.0 of South 1st. They have room for a road diet, but more cars than we count on for one ([`road_diets.md`](road_diets.md)).

These come from City width records and need an engineer's look before anyone relies on them.

---

## Five Complementary Strategies Worth Considering

These exploratory scenarios use the same underlying network model to test broader policy ideas. Because they select candidate links automatically without street-by-street engineering review, real-world budgets and coverage would differ.

### 1. After the First $15M, Complete One Concentrated Area Network
Spending an additional ~$10M–$17M to finish a continuous network inside a single 1.5-mile-radius zone can unlock more citywide commuters than continuing down the citywide list in central Austin:

| Focus Area (1.5-mi radius) | Additional Spend | Easy Commutes Inside Area (After $15M → After Area Plan) | New Commuters Citywide (Area Plan) | Same Spend Down Citywide List |
|---|---:|---|---:|---:|
| Downtown & UT | $9.8M | 33% → 69% | 7,800 | 2,600 |
| Central East | $12.8M | 43% → 80% | 6,500 | 3,400 |
| Inner South | $12.3M | 33% → 59% | 4,600 | 3,400 |
| Hyde Park to Mueller | $10.2M | 43% → 64% | 3,500 | 2,700 |
| Crestview | $11.1M | 51% → 82% | 2,000 | 2,800 |
| Riverside & Montopolis | $17.4M | 28% → 75% | 1,400 | 3,800 |
| South Austin | $12.1M | 15% → 51% | 1,300 | 3,300 |
| Rundberg | $14.0M | 47% → 72% | 800 | 3,400 |
| Govalle | $14.2M | 63% → 87% | 800 | 3,600 |
| Northwest | $12.1M | 27% → 80% | 700 | 3,400 |

*(Citywide figures estimated on a 15% trip sample, with the December 2026 list, before East 5th and the funded City projects came off. Hyde Park to Mueller lifts commuter counts strongly, though everyday non-commute trips gain slightly less than continuing down the citywide list.)*

### 2. Pilot Traffic Diverters on South 5th First
Targeted traffic diverters (~$0.1M–$0.3M) deliver roughly 40% of the South 5th corridor's total benefit (~590 commuters) before full corridor reconstruction. Detailed block-by-block plans are available in [`greenways/south_5th.md`](greenways/south_5th.md) (recommending seven half closures, or a three-closure starter trial) and [`greenways/five_streets.md`](greenways/five_streets.md) (where speed cushions should come first on the other eight corridors).

### 3. Coordinate Bike Lanes with Scheduled Street Repaving
City resurfacing schedules for FY 2025–2027 cover roughly **30 miles** of high-stress Bike Plan streets that currently lack protected lanes. The FY 2027 paving plan (subject to change) overlaps major listed stretches of East Oltorf, West 12th (Colorado to North Lamar), Meadow Lake, and Ridgeline. Federal Highway Administration (FHWA) case studies indicate that installing bike facilities during scheduled resurfacing can cut standalone installation costs dramatically.

### 4. Safe Routes Around Public Elementary Schools
Roughly **612,000 residents** live within 1.5 miles of one of Austin's **99 open public elementary schools** (excluding closed AISD campuses):

| Scenario | Est. Cost | Residents with Easy Route to Nearest School | Schools Where > 50% of Neighbors Have an Easy Route |
|---|---:|---:|---:|
| Today | — | 38% | 34 |
| Combined older protected-lane + bikeway lists | $58M | 44% | — |
| School-focused plan (small) | $5.0M | 48% | — |
| School-focused plan (medium) | $15.7M | 55% | 53 |
| School-focused plan (large) | $41.6M | 65% | — |

A dedicated $15.7M school-access program delivers about one-third the citywide commute benefit of the main $15M list—making it a distinct community priority rather than a substitute for the commuter plan.

### 5. Partner with UT Austin on Two Campus Neighborhood Bikeways
Two university-adjacent corridors—**San Jacinto to Hemphill Park** and **21st Street / Clyde Littlefield / Manor** (3.6 miles, ~$0.8M)—would connect roughly **555 commuters** today (or ~290 after the first $15M is built), pending partnership with UT Austin.

*(Two other ideas tested did not move the needle: modeling e-bikes conservatively left easy-commute share nearly unchanged at 24.0% vs. 25.4%, and installing diverters on every residential street citywide would cost roughly $527M.)*

---

## Ranking Method & Key Limitations

### How the Combined Order Was Built
1. **Backward elimination (preserving linked pairs):** Start with all 135 candidate projects built, on top of the funded City projects, then iteratively drop whichever project reduces comfort gain per dollar the least. The last projects remaining rank first—preserving complementary pairs that only unlock trips when built together.
2. **Local sequence refinement:** Re-order adjacent complementary projects on a 25% trip sample so paired links appear consecutively.
3. **Full-sample scoring:** Score every project sequentially across all trips. Contiguous stretches of the same street are combined into single projects (segments from the $40M list plus the added segments form 126 protected-lane projects, after leaving out the funded ones and the road diets on streets too busy for one), and shared crossings or streets are budgeted only once.

### Limitations
- **Field verification needed:** The first 48 added segments and the top 18 projects were checked against City records (none shows a completed protected lane), but none has been walked or inspected in the field.
- **Short gap sensitivity:** Several top-ranked items are gaps of a few hundred feet; if underlying map tags are inaccurate at one of those spots, its rank will shift.
- **Traffic-diverter assumption:** Citywide scoring assumes Neighborhood Bikeway diverters halve cut-through motor vehicle volume; actual reductions depend on block-level design (modeled in detail, one route at a time, for all nine corridors).
- **Planning-level costs:** Budgets reflect typical per-mile planning rates rather than project-specific engineering estimates.
- **One route priced low:** Medical Parkway to Woodrow is scored as if Woodrow south of Koenig already had painted lanes, as our citywide data says. The City's bikeway map shows none there. The 0.9 miles of protected lane it needs would add about $0.65M.
- **Exclusions:** Private Domain streets (`Kramer Ln` and `Esperanza Crossing`) are excluded from `one_list.csv`, and ~18 miles slated for Project Connect light rail or I-35 reconstruction are omitted, including Guadalupe up to North Lamar and North Lamar from there to Crestview. The 23 City projects that likely have money already are out too, East 51st from Cameron to Berkman among them. Freeway frontage roads are omitted because TxDOT plans them (see [above](#freeway-frontage-roads-are-left-out)).

To rebuild the combined ranking from local pipeline data, follow the commands documented at the top of `src/atx_bike/greenways/together.py`.
