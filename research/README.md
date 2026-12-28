# What should Austin build first with $40M?

December 26, 2026. This is the current answer. Where another file here gives a different number, use this one. Everything is modeled access, not observed riding.

## The answer

**Build the 113 stretches in [`first_40M_list.csv`](first_40M_list.csv), in that order.** They total 50.6 miles and $38.3M. After the City finishes work it has already funded, they would give about 8,800 more short commuters a calm route: 41,325 to 50,129, out of 69,470.

| Spend | Miles | Stretches | Short commuters with a calm route | Share | Score |
|---|---|---|---|---|---|
| Funded work only | | | 41,325 | 59.5% | 59.7 |
| $5M | 9.8 | 20 | 45,503 | 65.5% | 63.9 |
| $10M | 17.8 | 35 | 46,873 | 67.5% | 66.2 |
| $15M | 26.3 | 54 | 47,481 | 68.4% | 67.8 |
| $25M | 42.7 | 90 | 48,731 | 70.2% | 70.0 |
| $40M | 50.6 | 113 | 50,129 | 72.2% | 71.7 |

The **score** averages two shares: commutes under 3 miles, and nearby places residents could ride to, that have a calm route less than 30% longer than the direct one. The list was chosen on half of the trips and scored on the other half. The whole unfunded plan reaches 91.2, for about $1.2 billion.

**Counting cost matters most.** Points gained for the same $40M:

| List | Points |
|---|---|
| This list | +11.9 |
| Site score divided by cost per mile | +10.1 |
| Site score divided by cost | +9.8 |
| City Scenario 3 score divided by cost | +6.7 |
| Cheapest first | +6.4 |
| Site ranking, top down | +1.9 |
| City Scenario 3 ranking, top down | +1.9 |
| Random plan streets | +0.6 |

This list lost 0.4 points in the street-by-street check. The others were not checked that way.

## What could shrink it

Share of the $40M gain that is left, after choosing the list again under each rule:

| Setback | Left |
|---|---|
| Only projects of half a mile or more | 76% |
| Every price at the high end (this list would then cost $88M) | 74% |
| No road diets, paths built instead | 67% |
| SB 441 passes, clear cases only, paths built instead | 66% |
| SB 441 passes, unclear cases too, paths built instead | 48% |
| SB 441 passes, unclear cases too, no paths | 34% |

- SB 441 was filed November 19, 2026, with no action since. By our reading it clearly blocks 28.4 of the 50.6 miles, and 43.5 if every unclear case goes against the City. Not legal advice. The list's `sb441` column marks a whole stretch as blocked if any part is, so its miles add up to more.
- 23 stretches (8.2 miles, $9.6M) carry a question only the City can answer. Without them the score is 69.2.
- 17 stretches have placeholder prices, $3.0M in all.
- Spending is uneven: about $1.4M in District 1 and $1.5M in District 4, against $6.9M in District 7 and $6.5M in District 9.
- 77 of the 113 stretches are under half a mile.

## Does the list still work on the fixed site network?

**Yes, with a slightly smaller gain.** The list was chosen before the site's own pipeline was fixed (next section). Scored on the fixed network, which also counts more commutes:

| Spend | Short commuters with a calm route | Share of 76,913 |
|---|---|---|
| Funded work only | 44,899 | 58.4% |
| $5M | 48,401 | 62.9% |
| $10M | 49,773 | 64.7% |
| $15M | 50,440 | 65.6% |
| $25M | 51,783 | 67.3% |
| $40M | 53,206 | 69.2% |

That is about 8,300 more commuters, against 8,800 above. 96% of the list's miles are still stressful and unfunded. The list has not been chosen again on the fixed network, and the other lists have not been compared on it. To repeat this: `python -m atx_bike.packages.recheck`.

## Problems found in the published pipeline, fixed on this branch

The live site still has all eight until this branch is merged. Short commutes with a calm route:

| | Live site | Fixed on this branch | Used to choose the list |
|---|---|---|---|
| Today | 40.8% | 46.5% | 45% |
| Funded work finished | 52.2% | 58.4% | 60% |
| Whole Bike Plan | 90.8% | 94.2% | 93% |

1. About 16 miles of funded or finished work counted as a gap. Projects are now matched piece by piece, so curved and overlapping ones are found.
2. About 47 miles were assumed to be 35 mph where the City posts 25 or 30, and about 20 miles went the other way. The City's posted limit now comes first.
3. Bus departures were added up over every schedule period, a median of 8.7 times too many. Now one ordinary weekday counts.
4. `crossing:signals=no` was read as a signal. It was the only reason 3,974 of 10,237 corners were flagged as signalized.
5. Corners mapped a few feet apart were blocked, such as W 6th at Blanco. They now count as one crossing.
6. About 10% of commutes were dropped without a note, because their nearest corner was cut off from the network. They now start from the nearest connected corner.
7. The full-plan share left out funded or finished links that are not in the plan layers.
8. The share of residents in the largest calm island fell from 65.9% to 29.0% once crossings needed a signal, mostly because of how the map was cut. It is now 72.2% and 48.2%.

Five projects the City's tracker calls active are counted as unfunded, because the City's pages describe only a study or a hold: Loop 360, Brodie Ln, the YBC Trail, Menchaca Rd and William Cannon Dr. They are listed under `moped_active_but_not_funded` in the config.

One small error is left: the bus feed calls the Red Line light rail, and `ingest/transit.py` looks for commuter rail, so its stations get no extra weight.

The list itself was chosen with an overlay on the older network (`src/atx_bike/packages/corrections.py`), which corrects 1, 2 and 3 and not the rest. Commit `e45b9ab` has everything as it was then.

## Which file has what

| File | What it covers | Status |
|---|---|---|
| [`greenways/README.md`](greenways/README.md) | A separate question: the best bikeways on quiet streets, and how they compare with this list | Current |
| `first_40M_list.csv` | The list, with costs, treatment and questions for the City | Current |
| `front_door.md` | The resident page and what 500 residents would see | Current |
| `red_team_model.md`, `red_team_built.md`, `red_team_facts.md` | Independent checks of the model, the streets and the facts | Current |
| `costs_and_bond.md`, `sb441_rules.md`, `unit_costs.csv` | Prices, bond timeline, SB 441 | Current |
| `val_metrobike.md`, `val_city.md` | Tests against real riding and crashes | Current; the evidence is weak |
| `opt_search.md`, `opt_dollars.md`, `opt_mincut.md`, `buildability.md`, `crossings.md` | How the list was found | Methods hold; numbers are from before the corrections |

To rebuild the list, use commit `e45b9ab`: `python -m atx_bike.packages.opt_final`, then `python -m atx_bike.packages.finalize`.
