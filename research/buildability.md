# What it would take to make each street calm, and what SB 441 would stop

> **The numbers here are from before the street data was corrected.** The method holds. For current results see [README.md](README.md).

December 26, 2026. Code: `src/atx_bike/packages/buildability.py`. This is a screening of City and TxDOT records, not a design. The SB 441 part is a reading of a filed bill, not legal advice.

**Scale used throughout.** J is the average of two shares: short commutes, and everyday trips, that have a calm route less than 30% longer than the direct one. J is 52.4 once funded work is finished and 90.7 if the whole unfunded plan inside Austin (355 miles) is built. "Share of the payoff" means share of that 38.3-point gain. All scores are on the half of trips held back for testing.

## Findings

1. **Quick-build alone is a weak package by the mile.** Calming, posts on existing lanes, and narrower lanes cover 75 miles of the plan and deliver **16% of the payoff** (J 58.6). Random plan streets of the same length do as well (59.0, standard deviation 0.8 over 20 draws). The site ranking gets 43% from the same miles.
2. **Road diets are the hinge.** Adding them brings the package to 120 miles and **36%** (J 66.3). Adding parking conversions gives 127 miles and **40%** with no curb moved. The other 60% needs a path behind the curb, a rebuild, or a street record we do not have.
3. **By the dollar the answer flips.** In site-ranking order, $40M buys 72 miles and 33% of the payoff if limited to work with no curb moved, against 15 miles and 11% if the ranking is followed regardless of cost. The two meet at about $200M.
4. **SB 441 lands on the part that matters.** ("Miles" means the 355 miles of unfunded high-stress street. After review, the low end runs from 2% to 25% depending on lane widths, and it falls to about zero if everything is built as paths behind the curb.) If the plan were built as in-street retrofits, the bill would definitely block **19% of its miles and 29% of its newly unlocked trips**. Counting unclear cases as blocked: **51% of miles and 64% of trips**. For the package of classes 1 to 4, it is 56% to 78% of the trips gained.
5. **The bill blocks designs, not links.** A path behind the curb is outside it. Swapping the 54 definitely blocked miles to paths costs about $253M instead of $32M.
6. **The class totals are soft.** Under the tightest assumptions, classes 1 to 4 deliver 9% of the payoff; under the loosest, 86%. Changing one assumption at a time gives 20% to 47%. Road diets are the largest no-curb step in nearly every test. The exception is a rule that allows them only on four undivided lanes.

## 1. How good the street records are

Percentages are of the plan's 355 miles.

| Item | What we found |
|---|---|
| Street width and layout | 52% from the City's own record for that block; 26% from TxDOT's roadbed record; 5% borrowed from the same street within 300 m; 17% missing |
| A better field than the master file has | The City layer includes `CROSS_SECTION_DETAIL`, for example `P-T-CL-T-P` (parking, travel, center line, travel, parking). It is not in the master edge file, so it was matched again here |
| What the width means | Feet, both directions together, medians excluded. On divided streets drawn as two lines, both lines carry the full-street width and lane count |
| Implausible widths | 2.4 miles had under 8.5 ft per lane and were treated as missing |
| Cross-check | On 40 miles with both records, 77% of City widths fall between TxDOT's surface and full roadbed widths (4 ft tolerance) |
| Speed limits | **47 miles of streets have no recorded limit.** The site assumes one from the road type, usually 35 mph. Measured average speed is 30 mph or less on 15 of the 22 miles that have it |
| Traffic counts | 49 miles have none; on 20 of those TxDOT has filled in a stock number such as 195. Another 148 miles use 2020 values, a pandemic year |
| Lane counts | The City layout and the lane count used for stress scoring disagree on 7 of 183 miles |

**Check these before spending money.** 24 of the 35 class 1 miles are "high stress" only because of an assumed speed limit. Some may be calm already.

## 2. Treatment classes

Each street gets the first treatment on the list that both fits and scores as calm (LTS 1 or 2) under the site's own rules. A unit takes its hardest class, ignoring anything under a tenth of its length.

| Class | Miles | On TxDOT roads | Central cost | Largest examples |
|---|---|---|---|---|
| 1 Speed limit or calming | 35 | 0 | $21M | City Park, Convict Hill, Boulder, Escarpment |
| 2 Posts or curb on a striped lane or shoulder | 19 | 4 | $6M | Burleson, S Congress, River Place, Davis |
| 3 Narrower travel lanes | 22 | 6 | $13M | Pond Springs, Harris Branch, E Cesar Chavez, Rutherford |
| 4 Road diet | 45 | 2 | $27M | S 1st, Jollyville, W Gate, E Stassney, W Braker |
| 5 Use a parking lane | 8 | 0 | $5M | Quicksilver, Westlake, Park Bend, Teri |
| 6 Path behind the curb, or rebuild | 204 | 116 | $957M | W Parmer, Research, RM 2222, Burnet, N Lamar |
| 7 Cannot tell | 24 | 1 | not priced | |

- Class 6 is mostly speed on state roads: 88 miles are posted above 45 mph. On City streets the usual cause is no spare width plus too much traffic to drop a lane (44 miles). Another 15 City miles have no spare width and no count, so a count could move some to class 4.
- State roads are 128 of the 355 miles but only 24% of the payoff if built alone. City-controlled streets alone give 76%.
- Confidence: high on 35 miles, medium on 242, low on 54, none on 24.

### The arithmetic (base case)

A street fits if: pavement width >= travel lanes x 10 ft (11 ft above 40 mph) + turn lanes x 10 + parking kept x 8 + 7 ft of protected bike space per direction (5 ft lane, 2 ft buffer). Example: 44 ft = 2 x 10 travel + 1 x 10 turn + 2 x 7 bike, which is a four-lane street converted to three.

Austin already builds to about this standard. With 10 ft travel lanes, 87% of its existing protected-lane mileage leaves 7 ft or more per side.

Other base limits: no in-street lanes above 45 mph; speed cuts of 10 mph at most; calming alone only up to 3,000 vehicles a day; four undivided lanes to three up to 20,000 a day. Diets from five, six or divided four lanes are capped at 7,500 a day per remaining lane. **That last cap is our own extension.** The FHWA figure covers only four-to-three conversions.

### How far the classes move

| Assumptions | Classes 1-3: miles, payoff | Classes 1-4: miles, payoff |
|---|---|---|
| All tight at once | 31 mi, 7% | 32 mi, 9% |
| **Base** | **75 mi, 16%** | **120 mi, 36%** |
| All loose at once | 257 mi, 60% | 315 mi, 86% |
| 11 ft travel lanes | 63 mi, 14% | 108 mi, 32% |
| 6 ft bike space per side | 89 mi, 20% | 134 mi, 41% |
| Calming at any traffic volume (the site's rule as written) | 96 mi, 23% | 140 mi, 43% |
| In-street lanes at any speed | 135 mi, 23% | 190 mi, 46% |
| Diets only from four undivided lanes, up to 15,000 a day | 75 mi, 16% | 82 mi, 20% |
| Diets up to 25,000 a day | 75 mi, 16% | 145 mi, 46% |
| Unit takes the class of most of its length | 91 mi, 22% | 152 mi, 47% |

The all-loose case allows posts on 60 mph frontage roads, so treat it as an outer limit. Only 61 miles keep the same class in all three sets.

**A check that came out weak.** Streets the City lists for protected lanes should land in classes 2 to 5 more often than streets it lists for paths. They do overall (43% against 21% of miles), but only narrowly on City streets (44% against 35%). The City also lists protected lanes on 52 miles of City streets where our base arithmetic finds no fit, so the base case may be too cautious.

## 3. Quick-build packages for a 2028 bond

| Package | Miles | Commute % | Everyday % | J | Payoff |
|---|---|---|---|---|---|
| Start, funded work done | 0 | 52.1 | 52.6 | 52.4 | 0% |
| **Classes 1-3** | 75 | 57.6 | 59.6 | 58.6 | 16% |
| Random plan streets, same miles | 75 | 59.3 | 58.6 | 59.0 | 17% |
| City Scenario 3, same miles | 75 | 66.5 | 62.3 | 64.4 | 31% |
| Site ranking, same miles | 75 | 70.2 | 67.5 | 68.9 | 43% |
| **Classes 1-4** | 120 | 66.4 | 66.1 | 66.3 | 36% |
| Random plan streets, same miles | 120 | 63.6 | 62.7 | 63.1 | 28% |
| City Scenario 3, same miles | 120 | 71.6 | 67.9 | 69.7 | 45% |
| Site ranking, same miles | 120 | 75.6 | 73.8 | 74.7 | 58% |
| Classes 1-5, no curb moved | 127 | 68.1 | 67.5 | 67.8 | 40% |
| Whole plan | 355 | 89.7 | 91.7 | 90.7 | 100% |

Without TxDOT roads, classes 1-3 are 64 miles and 15%, and classes 1-4 are 108 miles and 34%. Streets outside the plan add little: classes 1-4 over every high-stress street reach 169 miles and 45%.

**What is still missing.** The easy streets are scattered between hard ones. After classes 1-4, the biggest single-street additions are Research Blvd (+2.0 points for 12.0 miles), N MoPac service road (+0.9), W Parmer (+0.9), N Lamar (+0.7), Burnet (+0.7), Dessau (+0.65), S 1st (+0.6) and Brodie (+0.6). The first three are state roads. W 6th St is the bargain: +0.5 for a third of a mile of parking conversion.

**What a dollar buys**, taking units in site-ranking order at central cost:

| Budget | Classes 1-3 | Classes 1-4 | Classes 1-5 | Any class |
|---|---|---|---|---|
| $15M | 30 mi, 11% | 27 mi, 19% | 27 mi, 20% | 7 mi, 7% |
| $40M | 64 mi, 14% | 72 mi, 31% | 72 mi, 33% | 15 mi, 11% |
| $100M | used up at $33M | 105 mi, 35% ($58M) | 113 mi, 39% ($62M) | 35 mi, 24% |
| $200M | same | same | same | 71 mi, 41% |

A ranking that weighs cost would mix cheap and expensive links and should beat every column. The "any class" column follows the ranking without looking at price.

**How fast (our judgment, not a sourced finding).** Classes 1 to 3 and 5 need no right-of-way and can be paired with resurfacing: months to about two years. Diets add traffic study and signal work. Class 6 needs design, utilities and often land: several years.

### What the dollar figures leave out

- Crossings: signals, beacons, refuge islands and bridges. The model also assumes riders can cross a big street at any corner, so this gap makes packages look both cheaper and better than they are.
- Signal changes for road diets. Class 4 is priced as an ordinary quick-build lane; the City's Barton Springs pilot, a diet, came in at the top of that range.
- Resurfacing, land, and inflation. The price list mixes 2023 to 2026 dollars and was not adjusted. City prices do not all state whether design is included.
- Class 7 has no price. `cost_central_filled` prices it by the facility the City lists there, which is a placeholder.
- Class 6 assumes a path on one side at $4.7M a mile. The high case rises to a full rebuild where right-of-way is short or unknown.
- For class 2, central assumes posts up to 35 mph and concrete curb above.

## 4. What SB 441 would block

Rules are in `research/sb441_rules.md`. "Definite" means at least half the unit's length is clearly covered. "Definite plus unclear" means more than a tenth is covered or in doubt. The main reading uses the facility type on the City's list. The second uses our cheapest design.

| Set | Reading | Miles blocked | Share of its newly unlocked trips lost |
|---|---|---|---|
| Whole unfunded plan, 355 mi | City's list | 68 to 181 (19% to 51%) | 29% to 64% |
| Whole unfunded plan | Cheapest design | 72 to 147 (20% to 41%) | 30% to 55% |
| Classes 1-3, 75 mi | Cheapest design | 10 to 32 (14% to 43%) | 11% to 50% |
| Classes 1-4, 120 mi | Cheapest design | 51 to 75 (43% to 63%) | 56% to 78% |
| Funded, not under construction, 82 mi | City's list | 0.4 to 24 (0.5% to 29%) | 0.3% to 39% |

- **Two conditions sit under "definite."** The project is an in-street retrofit, and our width arithmetic correctly guesses that it needs a lane or narrower lanes. The bill's text decides neither.
- **TxDOT-maintained roads are outside the bill** (128 miles). TxDOT's own approval still controls them. On the other 227 miles, the definite share is 30%.
- **Largest unclear groups:** streets listed for bike lanes where no in-street design fits (about 46 miles), missing street records (31), posts on striped lanes (9), and parking (6).
- **Timing:** without a two-thirds vote in each house, the bill would take effect September 1, 2027, before any 2028 bond money. It has no exemption for work under way.

### Corridors most affected

Sorted by the points of J the full plan loses when that street's blocked and unclear units are removed.

| Street | Definite mi | Definite + unclear mi | J lost | Main reason |
|---|---|---|---|---|
| W 6th St | 0.7 | 1.6 | 0.9 | lane removal |
| Brodie Ln | 0.3 | 4.9 | 0.7 | no in-street design fits |
| W Braker Ln | 2.7 | 3.9 | 0.65 | lane removal |
| N Lamar Blvd | 0.8 | 3.8 | 0.6 | no in-street design fits |
| Avery Ranch Blvd | 1.9 | 3.2 | 0.6 | lane removal |
| S 1st St | 1.5 | 2.8 | 0.6 | lane removal |
| W 5th St | 0.8 | 1.0 | 0.6 | lane removal |
| Jollyville Rd | 3.3 | 3.4 | 0.6 | lane removal |
| Spicewood Springs Rd | 2.4 | 3.5 | 0.5 | lane removal |
| E Cesar Chavez St | 1.5 | 2.1 | 0.5 | narrower lanes |
| W Gate Blvd | 1.5 | 3.8 | 0.4 | lane removal |
| Great Hills Trl | 1.2 | 1.5 | 0.4 | lane removal |

The full list of 200 streets is in `sb441_streets.csv`. No single street carries the effect; the loss comes from many links going at once.

### Funded projects

For most funded projects the City's list does not say whether the lane is raised behind the curb or in the street, so almost nothing counts as definite. If every such project is an in-street retrofit, 11 miles would be blocked, costing 28% of what these projects unlock. The largest are the Project Connect Blue Line on Riverside (1.9 of 3.2 miles; unclear in any case because another body builds it), Montopolis (1.8 of 1.9), the Orange Line (1.6 of 1.8), Oltorf from Willow Creek to Montopolis (1.1), Stassney (0.7), William Cannon east of IH-35 (0.6) and Walsh Tarlton (0.6). **City staff can settle this** by saying which projects move a lane line.

### Routing around the bill

| Units with a no-curb design that are | Miles | As designed | As a path on one side |
|---|---|---|---|
| Definitely blocked | 54 | $32M ($11M to $70M) | $253M ($216M to $377M) |
| Blocked or unclear | 83 | $46M ($15M to $96M) | $389M ($331M to $579M) |

About 10 of the 54 miles appear to have under 20 ft of spare right-of-way, so a path may not fit there without land.

## 5. Limits

- Modeled, not observed: every J score, every fit, every SB 441 verdict. Observed: recorded widths, layouts, limits and counts, with the gaps above.
- A posted limit does not slow traffic by itself. The site's stress rule uses the posted limit, so class 1 is optimistic unless calming comes with it.
- The stress rule counts any protected lane as calm at any speed. Posts beside 45 mph traffic may not feel that way.
- Fit is judged mid-block. Intersections, driveways, bus stops and drainage are not checked.
- On one-way City streets (5 miles in classes 2 to 5, W 5th and W 6th among them) we fit one bike lane, but the trip model lets riders go both ways. Their gains are overstated unless a two-way lane or the paired street is built.
- Short unnamed links (24 miles) take the easiest class and verdict of the streets they touch.

**What was fixed in advance and what changed.** Class order, three assumption sets, unit rule, SB 441 counting and checks were written down before any class or trip totals. Two repairs followed a first look at class tables, before scoring: diets may also drop parking, and a turn lane may be removed only from a street with one through lane each way. A third came after seeing SB 441 miles for funded projects: those with no protection type on record moved from definite (12 miles) to unclear. The dollar-budget table was added later.

**What would change these conclusions:** surveyed widths on City arterials; current counts, especially on the 15 City miles with no spare width and no count; the City's own threshold for removing a lane; or an official reading of "vehicular roadway space."

## Reproduce

```
.venv/bin/python -m atx_bike.packages.buildability          # about an hour on 2 threads, cached afterwards
.venv/bin/python -m atx_bike.packages.buildability --money  # price list and dollar budgets
```

In `data/outputs/packages/buildability/`: `units_buildability.parquet` (one row per unit), `unit_costs_by_unit.csv` (class, cost, SB 441 low and high), `packages.csv`, `sensitivity.csv`, `sb441.csv`, `sb441_streets.csv`, `sb441_funded_projects.csv`, `sb441_path_swap.csv`, `dollar_budgets.csv`, `mix_of_rankings.csv`, `missing_after_1-3.csv`, `missing_after_1-4.csv`.
