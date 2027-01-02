# When is a street too busy for a road diet?

*January 2027. A road diet takes out a car lane to make room for protected bike lanes. It costs about $1.3M a mile on average. A path behind the curb costs about $6M. Our list had road diets on some streets that carry far too many cars for one, like William Cannon. This page explains how we found them and what changed.*

## What was wrong

Our traffic counts came from the state's road file, and many of those are dated 2020, the pandemic year. Where a road diet would fit, those run at about half of what was counted at the same spots in 2015. Across all streets it is about 70%. A few are plainly wrong: East William Cannon at South Congress had 1,231 cars a day. Other sources say 30,000 to 39,000.

[`traffic_counts.csv`](traffic_counts.csv) has the best count we could find for each block, and every count behind it. In order, we use:

1. a City traffic camera beside the block (five of them, 2019 to 2024)
2. the state's count, if it is from 2022 or later
3. the middle of the 2015 count and a 2023 estimate
4. the old count, if it is higher than the middle of those two

Rebuild with `python -m atx_bike.packages.traffic`.

## What Austin has done before

- **Four car lanes to two and a turn lane is routine up to about 15,500 cars a day.** Manor (2021) carried about 14,000, East Dean Keeton (2021) about 15,500, and North Loop (2023) about 9,500.
- **Federal guidance** calls streets with 20,000 cars a day or fewer good candidates. We read that in summaries, not in the guide itself.
- **Barton Springs Road** is the busiest we know of. It had 26,000 to 28,000 cars a day in 2015, and the City took out car lanes as a pilot in 2023. We could not confirm whether it is permanent.
- **Six car lanes to four:** we found no finished example. The City's street plan calls for it on about 5 of its 56 miles of six-lane streets, mostly East Riverside and Airport. On West Braker the City narrowed the lanes and kept all six.

The City's 2015 report on its lane conversions could not be opened, so older examples may be missing.

## The rule

We do not count on a road diet where

- the street has six car lanes, or
- it would leave one car lane each way, and the street carries 18,000 cars a day or more.

One-way streets are not held to the second line, because they keep two or three lanes. Blocks that fail are priced as a path behind the curb (`no_diet` in `src/atx_bike/packages/corrections.py`). A few quieter blocks go with the rest of their street, because they would be built as one job.

## What moved

These 15 came off the list. Their old places are in front.

| Was | Street | Cars a day | |
|---:|---|---|---|
| 13 | W Anderson, Spicewood Springs to Shoal Creek | 29,000 (camera, 2024) | |
| 18 | E Stassney, at I-35 | 20,000 to 29,000 | |
| 30 | E Stassney, Mira to S Congress | about 19,000 | Borderline. Six lanes |
| 40 | E William Cannon, Rockridge to Pleasant Valley | 25,000 to 28,000 | Six lanes |
| 42 | E William Cannon, S Congress to I-35 | 30,000 to 39,000 | Six lanes |
| 74 | Enfield, Kent to Forest | 13,000 to 24,000 | Borderline |
| 80, 81 | W Braker, Jollyville to MoPac | 21,000 to 36,000 | Mostly six lanes |
| 98 | Menchaca, Redd to S Lamar | 13,000 to 29,000 | Borderline |
| 113, 116 | S 1st, south of William Cannon | 16,000 to 25,000 | Borderline |
| 120 | W William Cannon, Woodhue to Mount Carrell | about 26,000 | Six lanes |
| 125 | W 38th, West Ave to Avenue B | 21,000 to 24,000 (camera nearby, 2024) | Mostly borderline |
| 135 | Lakeline | 10,000 to 27,000 | Partly borderline, partly six lanes |
| 143 | N Lake Creek, by Lakeline Mall | about 15,000 | Borderline. Six lanes |

Borderline means a traffic study could well show that a road diet works. We count six-lane streets up to 25,000 cars a day, streets with a median up to 20,000, and other streets up to 28,000, about what Barton Springs Road carried.

Those that still help the most people are on the [high-cost list](high_cost_projects.csv), which has every project that would help at least 100 commuters and would make the first $40M at the lower price.

## Three we kept

All three are over the line, and all three say so on the map and the list.

- **South 1st, Riverside to Live Oak.** Estimates run from about 13,000 cars a day (a City camera at Oltorf, 2022) to 30,000. It is an urban street close to downtown, so we tentatively keep the road diet. If traffic is too high, the other choice is a path for about $6.6M. There is little room for one: the right of way is about 55 to 70 feet on most of it, and the City wants 80. South 5th may then be the better through route.
- **Jollyville, Arboretum to Taylor Draper.** Estimates run from about 23,000 to 34,000. A path would cost about $7M.
- **Windsor, Hartford to West 24th.** It had about 20,000 cars a day in 2015, and a 2023 estimate says 18,000, right at our line. It is only 0.2 miles and leads straight into West 24th. West 24th alone would help about 240 commuters, and the two together about 480. A path would cost about $1.3M.

A traffic count on each would settle it.

## Still open

- Other treatments still use the old counts. The limit for bike lanes that do not take out a car lane is 25,000 cars a day. Brodie from Harpers Ferry to Convict Hill would be over it, at about 28,000.
- Lanes in the street are now priced block by block ([`project_costs.md`](project_costs.md)). Paths behind the curb still use one price, $6M a mile.
