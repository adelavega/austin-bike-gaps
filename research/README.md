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

## Corrected data

The list uses a corrected street network (`src/atx_bike/packages/corrections.py`). **The published site does not.** Short commutes with a calm route:

| | Published | Corrected |
|---|---|---|
| Today | 41% | 45% |
| Funded work finished | 52% | 60% |
| Whole Bike Plan | 91% | 93% |

## Problems in the published pipeline, not yet fixed there

1. About 16 miles of funded or finished work still counts as a gap. `prioritize_existing.py:171` sorts by project phase, `spatial.py:117` sorts again and loses it, and curved projects fail the direction match.
2. About 47 miles are assumed to be 35 mph where the City posts 25 or 30. About 20 miles go the other way.
3. `ingest/transit.py` adds up every schedule period, a median of 8.7 times too many departures. Transit gets 51% of destination weight where it should get 41%.
4. `network/builder.py` reads `crossing:signals=no` as a signal. It is the only reason 3,974 of 10,237 corners are flagged as signalized.
5. Corners mapped a few feet apart are blocked, such as W 6th at Blanco. This lowers today's commute share by 0.8 to 0.9 points.
6. About 10% of commutes and 12% of everyday weight are dropped without a note, because their nearest corner is cut off from the network.
7. The full-plan share leaves out 597 funded or finished links (about 21 miles). 90.8% should be about 91.8%, before the fixes above.
8. The 65% to 29% calm-island figure is mostly an artifact of how the map is cut. Do not quote it.

The list corrects 1, 2 and 3. It does not correct 4, 5, 6 or 8.

## Which file has what

| File | What it covers | Status |
|---|---|---|
| `first_40M_list.csv` | The list, with costs, treatment and questions for the City | Current |
| `front_door.md` | The resident page and what 500 residents would see | Current |
| `red_team_model.md`, `red_team_built.md`, `red_team_facts.md` | Independent checks of the model, the streets and the facts | Current |
| `costs_and_bond.md`, `sb441_rules.md`, `unit_costs.csv` | Prices, bond timeline, SB 441 | Current |
| `val_metrobike.md`, `val_city.md` | Tests against real riding and crashes | Current; the evidence is weak |
| `opt_search.md`, `opt_dollars.md`, `opt_mincut.md`, `buildability.md`, `crossings.md` | How the list was found | Methods hold; numbers are from before the corrections |

To rebuild the list: `python -m atx_bike.packages.opt_final`, then `python -m atx_bike.packages.finalize`.
