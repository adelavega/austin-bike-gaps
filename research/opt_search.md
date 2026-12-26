# Which streets first, and in what order?

> **The numbers here are from before the street data was corrected.** The method holds. For current results see [README.md](README.md).

December 26, 2026. Code: `src/atx_bike/packages/opt_search.py`. Everything here is modeled, not observed.

**The score.** J is the average of two shares: commutes under 3 miles, and everyday trips, that have a calm route less than 30% longer than the direct one. J is 52.4 once funded work is finished. It is 90.7 if the whole unfunded plan inside Austin (355 miles) is built. The search used half of the 2024 trips. Every score below is on the other half, unless it says otherwise. 2022 commutes were never searched on.

## Findings

1. **The right 25 miles do more than the site ranking's 50.** They take J from 52.4 to 66.9. The site ranking reaches 58.6 with 25 miles and 64.5 with 50. City Scenario 3 reaches 56.2 and 61.8.
2. **One build order costs almost nothing.** Against a separate best package at each budget, a single nested order loses at most 0.15 points of J. Below 150 miles the loss is within the noise.
3. **Returns diminish from the first mile, if the order is right.** There is no S-curve for a well-chosen sequence. There is one for a poorly chosen one: random plan streets are worth twice as much per mile late as early.
4. **These packages are close to the best possible in this model.** At every budget they are within about 0.1 points of a computed ceiling (search half). The ceiling has a known gap, described below.
5. **A 5% floor for every council district is nearly free.** It costs 0.19 points at 10 miles (about 190 commuters) and nothing measurable from 25 miles on.
6. **As drawn, the package is confetti.** The first 25 miles is 131 separate pieces with a median length of 0.13 miles. It shows where the value is. It is not a project list.

## Scores by budget

| Miles | Our order: J | Commute % | Everyday % | 2022 commutes % | Site ranking: J | Commute / everyday / 2022 | City Scenario 3: J | Commute / everyday / 2022 | Random J |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 52.4 | 52.1 | 52.6 | 52.0 | | | | | |
| 10 | **61.6** | 64.4 | 58.8 | 64.8 | 55.5 | 56.0 / 55.0 / 55.7 | 53.7 | 53.8 / 53.6 / 53.6 | 52.9 |
| 25 | **66.9** | 69.7 | 64.1 | 70.0 | 58.6 | 59.1 / 58.1 / 58.9 | 56.2 | 56.7 / 55.7 / 56.7 | 53.7 |
| 50 | **73.7** | 76.0 | 71.3 | 75.8 | 64.5 | 66.4 / 62.7 / 66.5 | 61.8 | 64.3 / 59.2 / 64.3 | 56.0 |
| 75 | **78.8** | 80.1 | 77.4 | 80.1 | 68.8 | 70.2 / 67.4 / 70.0 | 64.4 | 66.5 / 62.3 / 66.5 | 58.4 |
| 100 | **82.3** | 82.9 | 81.6 | 83.0 | 72.5 | 73.9 / 71.2 / 73.4 | 67.1 | 68.9 / 65.2 / 69.0 | 60.9 |
| 150 | **86.7** | 86.6 | 86.9 | 86.9 | 77.7 | 78.4 / 76.9 / 78.1 | 73.1 | 74.7 / 71.4 / 74.4 | 65.7 |
| 200 | **89.3** | 88.7 | 89.9 | 89.0 | 82.5 | 81.7 / 83.3 / 81.4 | 77.6 | 77.9 / 77.3 / 77.5 | 70.8 |

- **Against the site ranking** at 25 miles: +8.3 points (95% range 7.6 to 9.1). That is about 7,400 of 69,470 commuters, and about 49,000 of 819,000 modeled everyday trips.
- **Against the City** at 25 miles: +10.8 points (10.0 to 11.6). The range covers which trips were sampled. It does not cover errors in the model.
- Neither rival was built to maximize this score. The site ranks streets one at a time. The City weighs other goals. So this measures what choosing streets as a set is worth, not whose judgment is better.
- **The bus-stop fix.** These searches used everyday trips that gave bus stops too much weight. Rescored on the corrected trips, the same order still leads: J 66.7, 73.1 and 81.1 at 25, 50 and 100 miles. The site ranking gets 58.8, 64.5 and 72.7. The City gets 56.5, 61.7 and 66.7.

## One order or separate packages?

J, separate best package minus the nested order: 0.01 at 10 miles, 0.00 at 25, -0.08 at 50, 0.02 at 75, 0.03 at 100, 0.11 at 150 and 0.15 at 200. Only the last two are distinguishable from zero. At every budget, about 96% or more of the miles are the same. A city can commit to the sequence without knowing its final budget.

## How value accumulates

J points gained per mile in each stretch of the order:

| Miles | 0-10 | 10-25 | 25-50 | 50-75 | 75-100 | 100-150 | 150-200 |
|---|---|---|---|---|---|---|---|
| Our order | 0.92 | 0.36 | 0.27 | 0.20 | 0.14 | 0.09 | 0.05 |
| Site ranking | 0.31 | 0.21 | 0.24 | 0.17 | 0.15 | 0.10 | 0.10 |
| City Scenario 3 | 0.13 | 0.17 | 0.22 | 0.10 | 0.11 | 0.12 | 0.09 |
| Random plan streets | 0.05 | 0.06 | 0.09 | 0.10 | 0.10 | 0.10 | 0.10 |

Links do depend on each other. Built one at a time, the units in the 25-mile package would open 11.7 points. Built together they open 14.8. At 50 miles it is 14.6 against 21.7, and at 100 miles 18.5 against 30.4. The early miles pay most because thousands of trips are already one or two short links from working. Finishing those comes first; whole new corridors come later.

## Did the clever methods matter?

J on held-back trips:

| Method | 25 mi | 50 mi | 100 mi |
|---|---|---|---|
| One unit at a time, best per mile | 66.2 | 71.8 | 80.6 |
| Reverse deletion from the full plan | 66.2 | 72.5 | 81.4 |
| Whole missing routes, best per mile | 66.8 | 73.2 | 82.1 |
| Any of these plus local search | 66.9 | 73.6 | 82.3 |

- The gain over the site ranking comes mostly from **scoring trips by routing**, not from the method. The simplest routed method already gets 7.6 of the 8.3 points at 25 miles.
- Ranking one unit at a time does miss paired links: it is 1.8 points behind at 50 miles.
- After local search, all three starting points landed within 0.02 points of each other.

**The ceiling.** Letting units be built in fractions gives a linear program that no whole-unit package can beat. On the search half it gives 67.52 at 25 miles, 74.52 at 50 and 83.21 at 100. Our nested order scores 67.50, 74.43 and 83.16 there. The program only knows the routes our search found. For 25 miles we therefore listed every possible route for 98% of the blocked trips, by weight. That raised the ceiling to 67.63. The other 2% could add up to 0.8 points in the worst case. The other budgets did not get that check.

## The order, by street

Within each block, streets are in the order they first appear. The number is miles. "TX" means mostly TxDOT road. The full list with cross streets is `order_streets.csv`.

**Miles 0 to 10:** S Congress 0.16; S MoPac frontage 0.32 TX; W Slaughter 0.21; Duval Rd 0.14 TX; W 6th 0.52; Barton Springs 0.14; E Slaughter 0.12; Westbank 0.09; W 5th 0.43; N MoPac frontage 0.62 TX; Red River 0.39; E 7th 0.80; W Howard 0.23; S 1st 0.79; E Riverside 0.19; S Pleasant Valley 0.20; E Braker 0.27; E Cesar Chavez 0.32 TX; S Lamar 0.71 TX; W 24th 0.28; Lake Creek 0.17; E 6th 0.32; Metric 0.21; I-35 frontage 0.09 TX; Menchaca 0.47; Jones 0.16; W 38th 0.33. Another 1.3 miles is short links and pieces under 0.08 miles.

**Miles 10 to 25:** Research 1.57 TX; Oak Knoll 0.37; Dessau 0.98; S Capital of Texas 0.30 TX; Enfield 0.49; N Lamar 1.10; Riata Trace 0.40; Old Manchaca 0.41; Harrisglenn 0.36; E Koenig 0.13 TX; W 24th 0.26; E 5th 0.17; W 6th 0.64; Barrington 0.23; E Oltorf 0.30; Park Bend 0.34; Thompkins 0.30; W Anderson 0.32; W William Cannon 0.29; S Congress 0.61 TX; Brodie 0.70; W Gate 0.32; Northland 0.40 TX; E Riverside 0.62; E Stassney 0.33; Convict Hill 0.44; Greystone 0.36; Southwest Pkwy 0.40; Thaxton 0.30; Metric 0.34; E MLK 0.19 TX; W Parmer 0.29 TX. Plus short pieces.

**Miles 25 to 50:** W Parmer 1.45 TX; Research 1.86 TX; Monterey Oaks 0.56; E Ben White 0.28 TX; Brodie 1.56; Balcones Woods 0.32; W Braker 2.01; Jollyville 1.19; Arboretum 0.44; Great Hills 0.84; N Capital of Texas 0.64; E Braker 1.05; La Crosse 0.68; Ohlen 0.28; W Rundberg 1.29; Hunters Trace 0.29; Nuckols Crossing 0.31; E Stassney 0.95; I-35 frontage 0.47 TX; Fireoak 0.32; Burnet 0.92; N Hampton 0.30; S 1st 0.29; S Capital of Texas 0.32 TX; E Oltorf 0.30; Rutherford 0.32; Elmont 0.32; W Gate 0.71; Staked Plains 0.37; Avery Ranch 0.67; Stonelake 0.37; W 38th 0.29; City Park 0.38. Plus shorter pieces.

About a quarter of the first 25 miles, 22% of the first 50 and 26% of the first 100 are on TxDOT roads.

## By council district

J for trips that start in each district:

| District | 0 mi | 50 mi | 100 mi | Whole plan | Our miles in it at 50 / 100 |
|---|---|---|---|---|---|
| 1 | 57.5 | 75.7 | 78.5 | 88.8 | 2.8 / 5.6 |
| 2 | 49.7 | 66.5 | 83.2 | 92.2 | 3.5 / 12.8 |
| 3 | 63.3 | 79.1 | 85.7 | 90.0 | 2.4 / 7.4 |
| 4 | 66.7 | 84.4 | 89.8 | 97.8 | 4.6 / 6.7 |
| 5 | 60.3 | 82.4 | 85.6 | 92.8 | 4.2 / 5.2 |
| 6 | 18.6 | 45.1 | 68.4 | 80.1 | 4.8 / 17.3 |
| 7 | 45.0 | 70.8 | 83.1 | 92.0 | 5.4 / 12.9 |
| 8 | 42.4 | 62.1 | 67.2 | 78.9 | 4.3 / 6.7 |
| 9 | 69.2 | 88.5 | 94.5 | 97.6 | 7.7 / 11.7 |
| 10 | 40.4 | 69.2 | 77.4 | 94.9 | 9.7 / 13.2 |

Every district gains at least 15 points by mile 50. District 6 gains 26 but is still last. District 9 gets 42% of the first 10 miles and 15% of the first 50.

**The 5% floor.** We rebuilt the order so that every district has at least 5% of the miles at each of the seven budgets.

| Miles | Cost in J (95% range) | Commuters | Everyday trips |
|---|---|---|---|
| 10 | 0.19 (0.03 to 0.35) | 190 | 850 |
| 25 | -0.05 (-0.21 to 0.09) | 4 | none |
| 50 | 0.02 (-0.03 to 0.08) | 95 | none |
| 100 | 0.00 (-0.04 to 0.04) | 24 | none |

At 10 miles the unconstrained order gives Districts 1, 2, 4 and 6 less than 5% each. By mile 25 only Districts 4 and 6 fall just short. A floor on miles is not a floor on results: at 100 miles, District 8 commuters are still at 54%.

## Limits

- **Confetti.** Our 25 miles is 131 pieces, 85 of them under a quarter mile. Mobilizing crews for that many sites is not priced here. `opt_dollars` takes this up.
- **Downtown one-way streets.** The first 25 miles includes 2.2 miles of one-way City streets (W 5th, W 6th, E 5th, E 6th, E 7th). The model lets people ride both ways on them. Without them, J at 25 miles falls by 1.9 points, still far above the rivals. They need a two-way lane or a matching street to deliver what is shown.
- **Miles are not dollars.** A mile of path behind a curb costs about eight times a mile of posts.
- **Crossings are free in this model.** Any corner can be used to cross a big street. If that is wrong, short mid-block links are worth less than shown.
- **Very short pieces may be map artifacts.** Units of 0.02 miles or less supply 0.4 of the 14.8 points at 25 miles, so they do not drive the result.
- **The held-out trips are not a different world.** The two halves come from the same places. 2022 commutes share most homes and jobs with 2024. These checks catch overfitting to a sample, not errors in how people choose routes.
- Trips are modeled demand, not counted riders. Opening a trip does not mean anyone will take it.

**What would change the conclusion:** evidence that riders avoid these routes for reasons the model leaves out, or a crossing rule strict enough to break the short links.

**Fixed before searching:** halves, methods, the nested objective (average J over the seven budgets), the S-curve test, the bootstrap and the floor. The ceiling was added later, when the program proved easy to solve.

## Reproduce

`OMP_NUM_THREADS=2 .venv/bin/python -m atx_bike.packages.opt_search` takes about 80 minutes on a busy machine. Finished stages are kept in `data/outputs/packages/opt_search/work/`; delete that folder to start over. The full route listing for 25 miles was a one-off; its scripts are in the same folder (`allways.py`, `allrun.py`, `lpfull.py`) and are not part of `run()`.

Outputs in `data/outputs/packages/opt_search/`: `packages.json` (plan packages and the nested order), `order_streets.csv`, `order_district_floor.json`, `scores.csv`, `bootstrap.csv`, `districts.csv`, `synergy.csv`, `ceiling.csv`.
