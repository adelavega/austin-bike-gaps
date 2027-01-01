# Austin's Highest-Impact Neighborhood Bikeways

*Updated January 2027. All figures represent modeled riding comfort and access rather than observed ridership.*

## Overview

In City of Austin terminology, **Neighborhood Bikeways** (also known as bicycle boulevards or neighborhood greenways) are low-speed, low-volume residential streets enhanced with speed cushions, traffic diverters, safer arterial crossings, and wayfinding so people of all ages and abilities can comfortably share the roadway with local car traffic.

Using Austin's street network, Census commute data, and City traffic records, we evaluated more than 600 candidate residential corridors to find where Neighborhood Bikeways can deliver the most value—and how they compare with protected bike lanes on major arterials.

**Key takeaway:** Investing **$12.0M across 9 targeted Neighborhood Bikeways (21.5 miles)** opens comfortable, direct routes for roughly **3,900 additional commuters** (up from 25.1% to 28.2% of commutes under 5 miles). Neighborhood Bikeways work best as a high-value **complement** to protected bike lanes—not a replacement for them. Without slowing and diverting cut-through motor vehicles, **80% of the comfort gain disappears**.

---

## The 9 Priority Neighborhood Bikeways

| Priority | Corridor | Neighborhoods | Total Miles | Miles Needing Work | Planning Cost | New Easy Commuters | Detailed Plan |
|---:|---|---|---:|---:|---:|---:|---|
| 1 | **South 5th** (Barton Springs Rd to Banister Ln) | Bouldin Creek, Galindo | 2.70 | 2.70 | $1.95M | +1,260 | [Block-by-block traffic model](south_5th.md) |
| 2 | **Northwest Hills to Jefferson** (N Hills Dr at E Hill Dr to Gaston Ave at Wooldridge Dr) | Northwest Hills, Highland Park, Rosedale, Windsor Road | 4.88 | 2.43 | $2.70M | +790 | [Block-by-block calming plan](five_streets.md) |
| 3 | **Bluebonnet & Clawson** (Collier St at Kinney Ave to Saint Elmo Cir) | Zilker, South Lamar, South Manchaca | 3.04 | 1.60 | $1.14M | +400 | [Block-by-block calming plan](five_streets.md) |
| 4 | **East 2nd** (Waller St to Pleasant Valley Rd) | East Cesar Chavez, Holly | 1.28 | 1.28 | $0.92M | +340 | [Block-by-block calming plan](five_streets.md) |
| 5 | **Live Oak & Wilson** (S 5th St at W Live Oak St to S Congress Ave at Coleman St) | Bouldin Creek, Dawson | 1.51 | 1.51 | $1.60M | +180 | [Block-by-block calming plan](five_streets.md) |
| 6 | **Monroe** (S 5th St at W Monroe St to E Riverside Dr at Kenwood Ave) | Bouldin Creek, Travis Heights | 1.65 | 1.64 | $1.18M | +70 | [Block-by-block calming plan](five_streets.md) |
| 7 | **Medical Parkway to Woodrow** (Wabash Ave at W 31st St to Morrow St) | Rosedale, Brentwood, Crestview | 3.91 | 1.88 | $0.68M | +160 | [Block-by-block calming plan](five_streets.md) |
| 8 | **Woodhue** (Speer Ln to Matthews Ln) | Garrison Park, South Austin near Dittmar | 0.73 | 0.73 | $0.53M | +130 | [Block-by-block calming plan](five_streets.md) |
| 9 | **Merriwood & Lunar** (S Congress Ave at Ainsworth St to W Dittmar Rd) | Sweetbriar, South Austin near Dittmar | 1.80 | 1.80 | $1.30M | +60 | [Block-by-block calming plan](five_streets.md) |

*(Full geometries and notes are in [`routes.geojson`](routes.geojson), where `order` keeps the number each route had before Tisdale to Grover, number 3, and East 5th, number 6, came off. Four earlier candidates were removed: Avenue F and Comal, after checks found existing bike facilities and streets owned by UT; Tisdale to Grover, for the reason below; and East 5th, which is part of the Lance Armstrong Bikeway and has its own plans.)*

*(Medical Parkway to Woodrow is priced as if Woodrow south of Koenig already had painted lanes, as our citywide data says. The City's bikeway map shows none there. The 0.9 miles of protected lane it needs are counted in its miles, but not in its price. They would add about $0.65M.)*

## Two Checks Every Route Has to Pass

A resident's review in December 2026 found two weak spots in how routes were picked. Both are now part of the search (`choose.py`, `network.py`), and `python -m atx_bike.greenways.checks` runs them on every published route ([`route_checks.csv`](route_checks.csv)).

**1. Does it add something the next street over doesn't have?** Our scores make a calmed street feel 15% easier than a protected lane. That is a fair way to compare a calmed street with a plain one, but beside a street that already has protected lanes it counts riders changing streets as a gain. So each route is scored again with protected lanes counted as just as good, and has to keep at least 60% of its benefit.

| Route | Benefit kept |
|---|---:|
| Bluebonnet & Clawson | 119% |
| East 2nd | 110% |
| South 5th | 107% |
| Woodhue | 107% |
| Merriwood & Lunar | 106% |
| Northwest Hills to Jefferson | 98% |
| Monroe | 87% |
| Medical Parkway to Woodrow | 87% |
| Live Oak & Wilson | 67% |
| **Tisdale to Grover (taken off)** | 50% |

**Tisdale to Grover fails.** Woodrow Avenue, about 1,000 feet west, got protected lanes from Koenig to Mullen in fall 2026 (City project 1836). The route and its plan are kept in [`dropped_routes.geojson`](dropped_routes.geojson) and [`five_streets.md`](five_streets.md). Live Oak & Wilson passes narrowly, because South Congress has protected lanes nearby.

**2. Do drivers have another way?** A shared street needs few cars, so some have to be turned away. A block with more than 3,000 cars a day passes only if the City classes it as a local street, or if a bigger street runs the same way within a quarter mile. Otherwise only protected lanes will do there.

- **West Mary fails.** It carries about 4,700 cars a day by 2023 estimates and carried up to 7,300 in 2015. It is the only street across the railroad between Barton Springs Road and West Oltorf, about a mile apart. Wilson and Monroe used to run along it from South Lamar. Both now start at South 5th, and Wilson is now called Live Oak & Wilson.
- **South 5th passes.** It is a local street, with South Lamar on one side and South 1st on the other.
- **Two busy stretches on Northwest Hills to Jefferson fail too:** Hancock Drive and Jefferson Street, with 5,000 to 7,000 cars a day. The route turns no cars away there. Their painted lanes need protection in time, and the block-by-block plan moves the route to Glenview where Jefferson has no lane.
- **Banister Lane by Ben White, on Bluebonnet & Clawson, fails as a shared street:** about 920 feet with 4,900 cars a day. The route already calls for protected lanes there, not a shared street.

With both checks on, a fresh citywide search of 1,411 candidates again put South 5th first. Tisdale to Grover and West Mary did not come back. Two routes we have not checked street by street scored better than some on the list: Parker Lane with Valley Hill Circle (1.5 miles), and a longer version of Woodhue that carries on along Emerald Forest, Vinson and James Casey to East Alpine (5.2 miles).

### Cross-Town Spine Opportunity (16 Miles)
Connecting **Medical Parkway & Woodrow**, the **Shoal Creek Trail**, the **Pfluger Pedestrian Bridge**, **Bluebonnet & Clawson**, and **Merriwood & Lunar** forms a continuous **16-mile north–south spine** from Crestview to Dittmar. More than half of this spine already exists; completing the remaining links beyond the 9 corridors adds about $1.3M (including short lane improvements on Vinson and Emerald Forest).

### Two Additional Candidates for Future Review
- **Buffalo Pass to Dittmar** (3.9 miles, ~$3.2M): High modeled demand, but requires a new path across private property and has not been verified on the ground.
- **UT Campus Spine (San Jacinto to Hemphill Park)** (1.7 miles, ~$0.3M): Strong commuter connectivity, but runs primarily on University of Texas property and requires campus partnership.

---

## Why Traffic Calming and Diverters Are Essential

| Scenario | Comfort Gain Index |
|---|---:|
| All 9 Neighborhood Bikeways — signs & speed cushions only | 4,764 |
| **All 9 Neighborhood Bikeways — with traffic diverters** | **7,344** |
| South 5th alone — signs & speed cushions only | 1,108 |
| **South 5th alone — with traffic diverters** | **2,535** |

- **Traffic diverters drive the biggest jump:** Across the 9 corridors, 28 estimated traffic diverters account for ~$1.7M of the $12.0M planning total but deliver a third of the overall gain—and more than half the gain on South 5th.
- **How much traffic diverters remove:** The citywide model assumes diverters halve cut-through motor vehicle volume, consistent with Portland's before-and-after results on SE Clinton Street (34%–75% reductions). Block-by-block neighborhood traffic models for South 5th and five other corridors confirm 40%–76% reductions on 2015 counts (and 24%–40% on lower 2023 estimates).
- **Major street crossings:** Most of the multi-lane arterials these corridors cross (4+ lanes or > 9,000 vehicles/day) already have a traffic signal where they cross. This plan adds a Pedestrian Hybrid Beacon on Balcones and one on West Oltorf, and a short path to the signal on RM 2222.
- **Policy gap:** While Austin's Bike Plan authorizes traffic diverters on Neighborhood Bikeways, the City currently lacks a standardized approval process for diverters, and its residential Speed Management program was paused in September 2026.

---

## Neighborhood Bikeways vs. Protected Bike Lanes

| Investment Scenario | Est. Cost | Easy Commutes (≤ 5 mi) | Easy Everyday Trips | Comfort Gain Index |
|---|---:|---:|---:|---:|
| Completed + under construction only | — | 25.1% | 28.9% | — |
| 9 Neighborhood Bikeways (with diverters) | $12.0M | 28.2% | 29.4% | 7,344 |
| 9 Neighborhood Bikeways (cushions & signs only) | ~$10.3M | 27.2% | 29.2% | 4,764 |
| Protected-lane priority list (first $15M) | $15.0M | 29.8% | 31.7% | 14,352 |
| Full $40M protected-lane list | $38.6M | 32.9% | 34.3% | 22,982 |
| Protected lanes + 9 Neighborhood Bikeways together | $50.6M | 35.8% | 34.8% | 29,310 |

This table starts from today's network. The [combined list](../one_list.md) starts from a better one, with the City's likely funded projects built. From there the nine routes alone would add about 4,100 commuters.

- **Where a Neighborhood Bikeway beats a protected lane:** South 5th reaches roughly **1,260 commuters for $1.95M** (planning estimate; ~$0.1M–$0.3M for diverters alone), compared with **~1,570 commuters for ~$10.0M** for protected lanes along parallel South 1st Street—nearly five times the impact per dollar.
- **Network ceiling (25% trip sample):** Calming every residential street in Austin reaches **42% of commutes** (53% with new neighborhood cut-through paths), whereas protected lanes on major arterials reach **95%**, and combining both reaches **99%**.

---

## Sensitivity Analysis (20% Trip Sample)

These runs used the earlier set of 11 routes, with Tisdale to Grover and with Wilson and Monroe starting at South Lamar.

| Assumption Variant | 11 Neighborhood Bikeways | Protected Lanes (Same $15.6M) |
|---|---:|---:|
| Baseline (diverters halve cut-through traffic) | 8,427 | 15,311 |
| Diverters cut traffic by 1/3 | 7,940 | 15,311 |
| Diverters cut traffic by 2/3 | 8,766 | 15,311 |
| Signs and speed cushions only (no diverters) | 5,550 | 15,311 |
| Wayfinding signs only (no calming or diverters) | 1,723 | 15,311 |
| Neighborhood Bikeways feel more pleasant (0.75×) & arterials worse (1.10×) | 11,969 | 13,712 |
| Protected arterial lanes feel 30% longer | 8,303 | 11,142 |
| Unprotected arterials penalized 4× instead of 7× | 8,792 | 14,917 |

Signs alone lose **80%** of the benefit. Protected lanes outperform Neighborhood Bikeways across every sensitivity scenario (by 1.1× to 1.9×), confirming that the two facility types work best when paired together in a [combined spending plan](../one_list.md).

---

## Method & Limitations

### How Corridors Were Selected
1. **Street & crossing graph:** Combined Austin's local residential streets, trails, existing bike lanes, candidate cut-through links, and every arterial crossing, penalizing hills, turns, and unsignalized crossings. Planning unit costs: $600k/mile for street treatments (City planning benchmark), $60k per traffic diverter, $575k per Pedestrian Hybrid Beacon, $150k per minor crossing improvement, and $1,000/foot for short off-street paths.
2. **Candidate generation & screening:** Scored over 600 candidate corridors (including corridors from earlier neighborhood bikeway exploration), selected routes sequentially by incremental comfort gain, and verified every route against City bikeway maps, traffic counts, signal records, and right-of-way ownership—removing private driveways, dead ends, and already-built corridors (such as Cherrywood).

### Limitations
- **Modeled access, not observed ridership.**
- **Desktop review:** Corridors were verified against City open data and street records rather than field visits.
- **Traffic data age:** Most local blocks rely on modeled traffic estimates calibrated to 2010–2015 City counts (median error ~27%) and 2023 TxDOT estimates. Fresh 1-week tube counts should precede construction on every corridor.
- **Diverted traffic modeling:** Neighborhood-level car diversion has been modeled block-by-block for all 9 corridors (`south_5th.md` and `five_streets.md`), but each one on its own. Neighboring routes built together could shift each other's traffic.
- **Cost benchmark note:** The citywide table above uses Austin's ~$600k/mile planning allowance; the detailed corridor plans in `five_streets.md` and `south_5th.md` use actual recent Austin speed-cushion installation costs (~$210k/mile, based on the North University / Heritage / Rosedale Neighborhood Bikeway).

### Companion Files
- [`routes.geojson`](routes.geojson) — Full geometries and metadata for all 9 Neighborhood Bikeways
- [`dropped_routes.geojson`](dropped_routes.geojson) — Tisdale to Grover, taken off the list
- [`route_checks.csv`](route_checks.csv) — The two checks above, route by route
- [`south_5th.md`](south_5th.md) — Detailed South 5th Street diverter & traffic-calming plan
- [`five_streets.md`](five_streets.md) — Detailed calming plans for the other eight corridors, and the dropped Grover plan
- [`vancouver_comparison.md`](vancouver_comparison.md), [`how_quiet.md`](how_quiet.md), [`links.md`](links.md), [`evidence.md`](evidence.md), [`greenway_costs.csv`](greenway_costs.csv)
