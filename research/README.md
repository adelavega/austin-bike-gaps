# What should Austin build first with $40M?

December 28, 2026. This is the current answer. Where another file here gives a different number, use this one. Everything is modeled access, not observed riding.

## The answer

**Build the 144 stretches in [`first_40M_list.csv`](first_40M_list.csv), in that order.** They total 59.0 miles and $38.8M. Once the bikeways now under construction are finished, they would give about 11,300 more short commuters a calm route: 38,169 to 49,507, out of 76,913.

| Spend | Miles | Stretches | Short commuters with a calm route | Share | Score |
|---|---|---|---|---|---|
| Work under construction only | | | 38,169 | 49.6% | 48.8 |
| $5M | 10.2 | 25 | 42,757 | 55.6% | 53.3 |
| $10M | 18.2 | 44 | 44,580 | 58.0% | 55.8 |
| $15M | 26.5 | 63 | 46,060 | 59.9% | 58.0 |
| $25M | 42.7 | 98 | 47,826 | 62.2% | 60.6 |
| $40M | 59.0 | 144 | 49,507 | 64.4% | 63.1 |

The **score** averages two shares: commutes under 3 miles, and nearby places residents could ride to, that have a calm route less than 30% longer than the direct one. The list was chosen on half of the trips and scored on the other half. The whole unbuilt plan reaches 90.8, for about $1.5 billion.

**To compare these stretches with quiet-street routes, use [`one_list.md`](one_list.md).** It ranks both by how easy trips feel, not by whether a calm route exists, so its order differs from this one.

## What counts as built

**Only finished bikeways and ones under construction.** The City's tracker also calls projects "active", from a first study to a finished design. Just 1% of active bikeway projects show a finish date. So an active project is treated like any other gap. The same goes for trails still in design.

- This takes 68 miles of busy streets out of what we had assumed. The largest are N Lamar, E Riverside, US 290, S Lamar and S 1st.
- The starting share falls from 58.4% to 49.3%, before a few tiny map links are opened (49.6%).
- 33 of the 144 stretches (15.5 miles, $9.0M) have an active project. The `active_city_project` column names it.
- **Left off the list:** 15 miles that light rail or the I-35 project are due to tear up, such as E Riverside. They are not counted as done either. Allowing them would raise the gain by about 5%.
- The site's own ranking is separate. It still counts active projects as funded.

## Counting cost matters most

Points gained for the same $40M:

| List | Points |
|---|---|
| This list | +14.3 |
| Site score divided by cost | +11.7 |
| Site score divided by cost per mile | +11.0 |
| City Scenario 3 score divided by cost | +7.4 |
| Cheapest first | +6.7 |
| Site ranking, top down | +3.8 |
| City Scenario 3 ranking, top down | +2.2 |
| Random plan streets | +0.8 |

This list lost 0.3 points in the street-by-street check. The others were not checked that way.

## What could shrink it

Share of the $40M gain that is left, after choosing the list again under each rule:

| Setback | Left |
|---|---|
| Every price at the high end (this list would then cost $82M) | 75% |
| Only projects of half a mile or more | 71% |
| No road diets, paths built instead | 64% |

- 19 stretches (7.0 miles, $3.8M) carry a question only the City can answer. Without them the score is 61.3.
- 18 stretches have placeholder prices, $4.1M in all.
- Spending is uneven: $1.0M in District 1, against more than $6M each in Districts 6 and 7.
- 107 of the 144 stretches are under half a mile.

## Checks

- **A second count.** `python -m atx_bike.packages.recheck` routes the same trips with different code, on the site's own network files. It finds 11,305 more commuters (49.3% to 64.0%), against 11,338 above.
- **Other trips.** On 2022 commutes the share goes from 49.4% to 64.1%.
- **City records.** Every stretch was compared with the City's bike map, project tracker, speeds and traffic. Three came off: Escarpment south of SH 45, where buffered lanes were finished in January 2026, a finished piece of Slaughter, and a highway ramp. Nobody has checked the streets on the ground.

## Problems found in the published pipeline, fixed on this branch

The live site still has all eight until this branch is merged. The list uses the fixed version. Short commutes with a calm route:

| | Live site | Fixed on this branch |
|---|---|---|
| Today | 40.8% | 46.5% |
| Work the site counts as funded, which includes active projects | 52.2% | 58.4% |
| Whole Bike Plan | 90.8% | 94.2% |

1. About 16 miles of City projects were not matched to their streets. Projects are now matched piece by piece, so curved and overlapping ones are found.
2. About 47 miles were assumed to be 35 mph where the City posts 25 or 30, and about 20 miles went the other way. The City's posted limit now comes first.
3. Bus departures were added up over every schedule period, a median of 8.7 times too many. Now one ordinary weekday counts.
4. `crossing:signals=no` was read as a signal. It was the only reason 3,974 of 10,237 corners were flagged as signalized.
5. Corners mapped a few feet apart were blocked, such as W 6th at Blanco. They now count as one crossing.
6. About 10% of commutes were dropped without a note, because their nearest corner was cut off from the network. They now start from the nearest connected corner.
7. The full-plan share left out finished links and City projects that are not in the plan layers.
8. The share of residents in the largest calm island fell from 65.9% to 29.0% once crossings needed a signal, mostly because of how the map was cut. It is now 72.2% and 48.2%.

In the site's own ranking, five active projects are already counted as unfunded, because the City's pages describe only a study or a hold. They are listed under `moped_active_but_not_funded` in the config.

One small error is left: the bus feed calls the Red Line light rail, and `ingest/transit.py` looks for commuter rail, so its stations get no extra weight.

## Which file has what

| File | What it covers | Status |
|---|---|---|
| [`greenways/README.md`](greenways/README.md) | A separate question: the best bikeways on quiet streets, and how they compare with this list | Current |
| [`greenways/five_streets.md`](greenways/five_streets.md) | Block-by-block plans for five quiet streets: Grover, Clawson, Wilson, Woodhue and Lunar | Current |
| [`one_list.md`](one_list.md), `one_list.csv`, `one_list_added.csv` | This list and the quiet-street routes ranked together by benefit per dollar, plus five bigger ideas | Current |
| `first_40M_list.csv` | The list, with costs, treatment and questions for the City | Current |
| `front_door.md` | The resident page and what 500 residents would see | Current |
| `red_team_model.md`, `red_team_built.md`, `red_team_facts.md` | Independent checks of the model, the streets and the facts | Current |
| `costs_and_bond.md`, `sb441_rules.md`, `unit_costs.csv` | Prices, bond timeline, background on SB 441 | Current |
| `val_metrobike.md`, `val_city.md` | Tests against real riding and crashes | Current; the evidence is weak |
| `opt_search.md`, `opt_dollars.md`, `opt_mincut.md`, `buildability.md`, `crossings.md` | How the list was found | Methods hold; numbers are from before the corrections |

To rebuild the list, run `python -m atx_bike.packages.problem`, then the steps at the top of `opt_final.py`, then `python -m atx_bike.packages.finalize`. The version of December 26, which counted active projects as done, is in commit `179db6f`.
