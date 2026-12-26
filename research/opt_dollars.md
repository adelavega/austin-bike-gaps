# What should a $40M bikeway bond buy first?

> **The numbers here are from before the street data was corrected.** The method holds. For current results see [README.md](README.md).

December 26, 2026. Code: `src/atx_bike/packages/opt_dollars.py`. Method: the search in `research/opt_search.md`, with dollars in place of miles. Costs come from `research/buildability.md`. Trips and costs are modeled, not observed.

**The score.** J is the average of two shares: commutes under 3 miles, and everyday trips, that have a calm route less than 30% longer than the direct one. It is 52.9 once funded work is finished and 90.9 if the whole unfunded plan is built ($1.06 billion). These figures use the corrected everyday trips, so they differ slightly from `opt_search.md`. The search used half of the trips. All J values are on the other half unless marked.

## Findings

1. **Chosen as a set, $40M takes J from 52.9 to 69.7.** That is 58 miles. The site ranking, followed in order until the money runs out, reaches 56.9 with 16 miles. City Scenario 3 reaches 55.5 with 17. Our first $15M does more than either does with $75M.
2. **Most of that gap is about price.** Dividing the site score by cost gets to 65.4 for the same $40M. Choosing streets as a set adds the last 4.3 points.
3. **SB 441 would take a third to three fifths of the gain at $40M**, even after re-planning around it: 4,300 to 8,100 commuters. Four fifths of the package's miles are blocked or unclear.
4. **A $25M core survives wrong prices.** It is 44.5 miles, stays in the best $40M package in at least 80% of price draws, and delivers 84% of the gain.
5. **The package is confetti, and tidying it costs a lot.** It is 194 separate stretches with a median of 0.23 miles. Requiring every project to be at least half a mile costs 5.6 points, a third of the gain.

## 1. Same money, different lists

| Budget | Our nested order: miles, J | Site ranking | City Scenario 3 | Random plan streets | Cheapest per mile first | Site score / cost |
|---|---|---|---|---|---|---|
| $15M | 28 mi, **64.4** | 55.3 | 53.9 | 53.3 | 56.9 | 60.1 |
| $40M | 58 mi, **69.7** | 56.9 | 55.5 | 54.0 | 61.4 | 65.4 |
| $75M | 75 mi, **73.4** | 59.9 | 57.6 | 54.8 | 68.6 | 69.3 |
| $150M | 109 mi, **78.9** | 66.1 | 63.0 | 57.2 | 70.7 | 72.8 |

- At $40M our order opens 70.5% of commutes and 68.8% of everyday trips. On 2022 commutes, never used in the search, it opens 70.2%, against 56.8% for the site ranking.
- Lead over site score / cost at $40M: 4.3 points (95% range 3.8 to 4.8). Over the site ranking: 12.7 (12.0 to 13.5). The ranges cover which trips were sampled, not model or price errors.
- Dividing the site score by cost per mile instead gives 65.2 at $40M. Random and cheapest-first are averages of five draws.
- **One order is enough.** A separate best package at each budget gains at most 0.15 points.
- **Little room left.** On the search half, our order scores 64.78, 70.07, 73.89 and 79.57. The computed ceilings are 64.79, 70.08, 73.95 and 79.61. The ceiling covers the routes our search knew. In the miles version, a fuller route list raised it by about 0.1 at the one budget checked.

**What $40M buys:** 24 miles of road diets, 9 of posts or curb on existing lanes, 8 of speed limits or calming, 6 of narrower lanes, 4 of parking conversion and 2 of path or rebuild. Another 6 miles have no usable street record. They are priced by a placeholder and take 10% of the money. The longest totals are S 1st, Jollyville, W Braker, W Gate, E Stassney, Brodie and Red River.

## 2. If SB 441 passes

By unit, 27.5 of the 58.3 miles are definitely blocked and 46.2 are blocked or unclear. J, and the trips lost against our $40M or $75M package:

| Rule | $40M: J | Commuters | Everyday trips | $75M: J | Commuters | Everyday trips |
|---|---|---|---|---|---|---|
| Our order, no bill | 69.7 | | | 73.4 | | |
| Drop definitely blocked streets, re-plan | 64.2 | 4,300 | 38,200 | 66.8 | 5,100 | 47,600 |
| Drop blocked and unclear streets, re-plan | 59.6 | 8,100 | 70,100 | 61.8 | 8,600 | 88,600 |
| Definitely blocked, but may be built as a path | 65.1 | 2,900 | 40,700 | 68.3 | 3,700 | 39,800 |
| Blocked and unclear, but may be built as a path | 62.1 | 4,400 | 71,400 | 65.2 | 5,000 | 75,100 |

Totals are 69,470 commuters and 818,000 modeled everyday trips. The path rows charge $4.7M a mile. They were added after the first results, because the bill blocks lane designs, not links. They do not check whether a path fits.

If the bill passes after the list is set and blocked streets are simply struck, the $40M list falls to 61.8 (definite) or 56.4 (all unclear). So **a second list, planned around the bill, is worth having ready.** Both are in `packages.json`.

## 3. If the prices are wrong

| Prices | What our $40M list would really cost | J if we follow our order until $40M is gone | J if we had known the prices |
|---|---|---|---|
| All low | $20M | 72.4 | 72.9 |
| All high | $82M | 65.4 | 65.6 |
| 20 random draws, each unit off by up to x2 | $43M ($40M to $46M) | 69.2 (68.9 to 69.7) | 69.7 on average |

- **Wrong prices change how far the money goes, not what to do first.** Knowing them in advance is worth 0.5 points on average, 0.9 at most.
- Independent errors mostly cancel. The all-high row is the real risk: the same money buys 32 miles, not 57.
- Membership is less stable than the score. In a typical draw, 81% of the best package's spending is on units we also chose.

**The robust core.** 214 units were chosen in at least 80% of the draws at $40M. All are already in our $40M package. They cost $25M and reach J 67.0. We would start here. `robust_core_projects.csv` lists them in build order with cross streets, cost, treatment, district and SB 441 verdict. Of its 160 stretches, 75 are a quarter mile or longer and hold 38 of the 44.5 miles.

The core stretches of about 0.9 miles or more:

| Street | From, to | Miles | Cost | SB 441 |
|---|---|---|---|---|
| Red River St | E 45th to E Dean Keeton | 1.37 | $0.65M | blocked |
| River Place Blvd | Big View to Bonaventure | 1.20 | $0.09M | unclear |
| Jollyville Rd | Taylor Draper to Great Hills | 1.19 | $0.71M | blocked |
| W 6th St | W Cesar Chavez to Rio Grande | 1.16 | $0.43M | blocked |
| W Braker Ln | W Balcones Center to Burnet | 1.06 | $0.64M | blocked |
| S 1st St | W Live Oak to Barton Springs | 1.03 | $0.62M | blocked |
| W Gate Blvd | Cornish to Manassas | 1.03 | $0.62M | blocked |
| S 1st St | Elderberry to Eberhart | 0.99 | $0.59M | blocked |
| Balcones Dr | N Hills to Parkcrest | 0.97 | $0.58M | unclear |
| E Stassney Ln | Village to Teri | 0.95 | $0.57M | blocked |
| W Rundberg Ln | Collinfield to Northgate | 0.90 | $0.54M | blocked |
| S Congress Ave | Bridgeford to Circle S | 0.89 | $0.35M | not blocked |

Those 12 stretches are 12.7 miles and $6.4M. SB 441 would definitely block nine of them.

## 4. Corridors or confetti?

A stretch is touching pieces of one street. Short unnamed links join the stretch they touch.

| $40M package | Stretches | Median miles | Under 0.25 mi | Under 0.5 mi | J | Commuters lost | Everyday trips lost |
|---|---|---|---|---|---|---|---|
| Our order | 194 | 0.23 | 100 | 156 | 69.7 | | |
| Half a mile, or meets a calm street at both ends | 169 | 0.26 | 84 | 123 | 68.8 | 700 | 6,000 |
| Half a mile, no exceptions | 56 | 0.70 | 0 | 0 | 64.0 | 3,600 | 49,500 |
| Site ranking | 45 | 0.32 | 13 | 37 | 56.9 | | |
| Site score / cost | 199 | 0.27 | 93 | 161 | 65.4 | | |

- **The rule with the exception does not cure confetti.** In Austin most short pieces already meet a quiet street at both ends (129 of our 156), so 123 short projects still pass.
- **The strict rule gives a list a city could let:** 56 projects over 45 miles, still 7.1 points ahead of the site ranking. It includes E Stassney (I-35 to Teri, 2.2 miles), Spicewood Springs, Red River, Rutherford and Jollyville.
- The short pieces are where much of the value is. One option, not tested here, is to fund the strict list as projects and the short gaps as one citywide contract.
- Our prices have no fixed cost per site. With one, short pieces would lose ground.
- The practical packages came from a rougher search with no ceiling. Repeat runs of the strict version agreed within 0.15 points, including two more than three times as long.

## 5. One-way streets

The $40M package has 2.7 miles of City one-way streets (parts of W 6th, W 5th, E 7th and E 5th) priced for a single bike lane. The model lets people ride both ways on them. They cost only $1.3M but carry 1.9 of the 16.7 points: without them J is 67.7, with 2,400 fewer commuters. Budget a two-way lane, or a matching lane on the paired street.

## 6. Who controls the roads, and where the money goes

TxDOT roads are 5% of the miles and 5% of the money at $40M, 8% and 15% at $75M, and 13% and 29% at $150M. A $40M bond barely needs the state. A $150M one does.

Spending by council district at $40M, in $ million:

| 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|
| 1.0 | 5.5 | 3.6 | 1.9 | 2.4 | 3.3 | 6.8 | 3.3 | 7.4 | 4.4 |

District 1 gets 3% of the money and District 4 gets 5%. Nothing here enforces a share.

## Limits

- **The answer leans on cheap treatments.** Road diets are two fifths of the miles. The buildability work found that class the most sensitive to its assumptions. If many diets fail review, the same money buys much less.
- About 8 miles are speed limit or calming work. The stress rule accepts a lower posted limit as calm. Real traffic may not slow.
- Prices are per-mile averages from city plans and past contracts. No street was surveyed.
- Crossing a big street is free at any corner. If it is not, some short links lose their value.
- Trips are modeled demand, not riders.

**What would change the advice:** street surveys that rule out the road diets on S 1st, Jollyville, W Braker or E Stassney; a fixed cost per site; or passage of SB 441.

**Fixed before searching:** budgets, rivals, price-error rules, the 80% core rule, and both project rules. The path rows, the scores with struck streets, and the longer repeat of the strict search were added later.

## Reproduce

`OMP_NUM_THREADS=2 .venv/bin/python -m atx_bike.packages.opt_dollars` takes about an hour. Finished stages are kept in `data/outputs/packages/opt_dollars/work/`; delete that folder to start over.

Outputs in `data/outputs/packages/opt_dollars/`: `packages.json`, `projects_40M.csv`, `robust_core_projects.csv`, `practical_40M.csv` (with the exception), `practical_strict_40M.csv`, `scores.csv`, `bootstrap.csv`, `wrong_prices.csv`, `project_shape.csv`, `control_and_districts.csv`. In the project files, a stretch counts as blocked if any part of it is. "end" means no named cross street was found within 80 m. The strict package is under `practical_strict` in `packages.json`.
