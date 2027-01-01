# Red team: do the modeling claims hold up?

December 26, 2026. Independent review of `opt_search.md` and `opt_dollars.md`. All scores are modeled. J is the average share of short commutes and everyday trips with a calm route under 1.30 times the direct one, on the held-back half of trips. Tests and failure rules were written first (`data/outputs/packages/red_team/model_prereg.md`).

## Verdicts

| Claim | Verdict | What to say instead |
|---|---|---|
| A. $40M takes J from 52.9 to 69.7; site ranking 56.9; score / cost 65.4; the set adds 4.3 | Numbers **hold** exactly. "Choosing as a set adds 4.3" is **weakened** | The set adds 2 to 5 points over score / cost, depending on assumptions. About 1 of those points needs a joint search |
| B. Best 25 miles beat the site ranking's 50 | **Weakened** | 25 miles do about as well as the ranking's 50. The lead is 2.2 points as published and 0.5 (-0.2 to 1.2) if tiny gaps are free |
| C. Most of the gain comes from scoring by trips opened | **Holds** | 7.2 of 8.1 points here. Even a fixed one-at-a-time list scored by trips gets 6.4 |
| D. One order is enough, and near a ceiling | **Holds**, but the "ceiling" is not one | Nested costs 0.15 points or less at the budgets tested. Do not say "ceiling": I found a package 0.002 points above it. Say "within 0.05 points of the best list any search found at $40M" |
| E. A $25M core keeps 84% of the gain | **Holds** as arithmetic, **weakened** as "robust" | It survives wrong prices, not failed road diets. It is no better than the first $25M of the plain order |

## 1. The arithmetic is right

I rebuilt the network, the commutes (from raw Census files), the everyday trips (from the written description), direct distances and scores with scipy, without the study's routing or scoring code. All 121,242 trip pairs matched, in weight and direct distance.

| List | Published J | Mine |
|---|---|---|
| Start | 52.94 | 52.94 |
| Best $40M | 69.66 | 69.66 |
| $25M core | 67.04 | 67.04 |
| Site ranking, $40M | 56.94 | 56.94 |
| Site score / cost, $40M | 65.41 | 65.41 |

**No leakage found.** The search uses only fold 0. The 2019 and 2022 commutes are only scored. Only 15% of 2022 commute weight sits on pairs in the search half, and the result still holds there. The two halves do share places: 92% to 99.6% of held-back trips have both ends in the search half. So this tests overfitting to a sample, not a wrong demand model.

**Three definitions need fixing in the text:**

- **"818,000 everyday trips" are residents, not trips.** The model gives each resident a weight of one and splits it over nearby destinations. Do not report "49,000 trips opened".
- **About 1 in 10 trips was dropped without a note:** 9.7% of commutes and 11.9% of everyday weight. Their nearest corner is on a scrap of street cut off from the network. This affects levels, not the ranking of methods.
- **Trips start and end at one exact corner.** Nearly half of the $40M gain is trips with an end in a calm pocket of fewer than 20 corners. Letting people walk 75 m to a better corner raises the starting score from 52.9 to 59.7. The best $40M then adds 14.0 points, not 16.7.

## 2. What "choosing as a set" is worth

At $40M, from J 52.9. Every list uses the same prices and the same spending rule.

| How the list is made | J | Step |
|---|---|---|
| Site ranking | 56.9 | |
| Site score / cost | 65.4 | price: +8.5 |
| Trips each unit serves or opens alone / cost, fixed list | 67.1 | a better score: +1.7 |
| Same, but recount after each pick | 68.6 | updating: +1.5 |
| Joint search | 69.7 | search: +1.0 (0.7 to 1.4) |

- **Most of the 4.3 needs no optimizer.** A better score and recounting get 3.2 of it.
- **Price explains most of the gap, but the split depends on the order of the steps.** Price first gives price 8.5 and set 4.2. Set first gives set 5.8 and price 6.9. Price is over half either way.
- **The rivals had a smaller menu.** The search could buy 1,459 small links and frontage pieces that the site never ranks. With the same 884 ranked segments, the lead falls from 4.2 to 3.4. Giving each ranked segment its touching short links did not help the site (65.1).
- **City Scenario 3 / cost was missing.** It reaches 61.9 at $40M, against 55.5 without price. It should be in the table, because dividing only our own score by cost is not even-handed.

## 3. The same comparison in other worlds

"Search again" re-optimizes in each world. "As published" rescores the fixed lists; money freed in the tiny-gap world is not respent.

| World, $40M | Start | Best | Score / cost | Site | Lead, search again | Lead, as published | Core's share of the published gain |
|---|---|---|---|---|---|---|---|
| As published | 52.9 | 69.6 | 65.4 | 56.9 | 4.2 | 4.2 | 84% |
| Units of 0.10 mi or less free | 56.9 | 71.2 | 68.3 | 60.0 | **3.0** | 2.8 | 84% |
| Corners within 15 m merged | 55.0 | 70.7 | 66.4 | 58.7 | 4.3 | 4.0 | 83% |
| Stricter crossing rule | 51.0 | 67.3 | 63.2 | 54.9 | 4.1 | 3.9 | 84% |
| Only LTS 4 is a barrier | 67.6 | 77.8 | 75.5 | 70.5 | **2.3** | **1.6** | 79% |
| Commutes only | 52.1 | 71.9 | 66.9 | 57.2 | 5.0 | 3.7 | 85% |
| Everyday only | 53.7 | 69.4 | 63.9 | 56.7 | 5.5 | 4.8 | 83% |
| Random home to destination pairs | 64.1 | 79.9 | 74.8 | 67.1 | 5.1 | 3.4 | 87% |
| Weighted to zero-car households | 59.1 | 76.9 | 72.7 | 64.4 | 4.2 | 2.8 | 88% |
| Ends may walk 75 m | 59.7 | 73.7 | 69.6 | 63.1 | 4.1 | 3.5 | 84% |
| Parking-lot and service roads count double | 47.9 | 64.0 | 60.1 | 51.8 | 4.0 | 3.8 | 84% |
| Start from today, not the pipeline | 40.5 | 56.1 | 51.5 | 44.4 | 4.6 | 2.7 | 86% |

- **The order of methods never changed.** Joint beats score / cost beats site ranking in every row.
- By my own rule (3.0 or more), the re-optimized lead fails in two worlds: tiny gaps free, by a hair, and LTS 4 only. The published lists, not re-optimized, also fall just short with zero-car weights and with today's network.
- The crossing rule is the best news here. It costs every list 2.0 to 2.5 points. My version matches the scorer in `crossings.py` exactly.
- **The core is stable to prices and crossings, less so to who is riding.** Share of its dollars still chosen: 95% with stricter crossings, 71% to 72% for commutes only or zero-car weights, 55% if only LTS 4 blocks.

## 4. Tiny gaps

**I looked at 25 random units of 0.10 miles or less from the core (of 68). Five are real street gaps (20%; 95% range 9% to 39%).** This was done from map geometry and street tags, not imagery or a visit.

| What it is | Count | Examples |
|---|---|---|
| Real gap along a street | 5 | E Oltorf at Sunridge, Ohlen at Burnet, Fairfield under US 183 |
| Inside a junction: median opening, traffic circle, turn lane | 16 | W Braker median, Speedway circle, a 2 ft arc on Davis |
| Same street already calm on both sides, probably a missed data match | 4 | E Slaughter near Orchard Ridge, S MoPac at Barton Springs |

- One of them (unit 4812) is a car U-turn lane under I-35, priced at $32,000 as a bikeway.
- Many are places where a rider crosses a divided street. The model says crossing is free, then charges for the median. That is inconsistent.
- They matter. Units of 0.10 miles or less cost $3.4M of the $40M and supply 3.0 of the 16.7 points. The write-up tested only 0.02 miles.
- Making all 1,414 of them free lifts the start by 4.0 points before anything is built.
- **B in that world:** best 25 miles 68.8, site ranking's 50 miles 68.4. The published 25-mile list gets 67.8, just behind. With the stricter crossing rule B is safe: 65.0 against 62.2.

## 5. Prices and road diets

- **The core rests on road diets.** They are 24.0 of the 58.3 miles in the $40M list and 18.7 of the 44.5 in the core, at about $0.6M a mile. They were screened on recorded widths and traffic counts only. Strike them and the $40M list falls from 69.7 to 62.2, losing 45% of the gain.
- If those streets need a path instead ($4.7M a mile), the $40M list costs $138M and the core $102M. A new search for $40M reaches 65.1, still 4.0 ahead of score / cost.
- **The price-error test runs the wrong way.** It asks what happens if true prices differ from ours. A search also picks the streets whose prices we guessed too low. Lists picked on noisy prices really cost $44.9M on average, not $40M ($42.5M to $47.5M).
- A fixed cost per site hurts every list. At $100,000 a site, $40M reaches 66.9, against 62.5 for score / cost. The lead survives. The core's 160 sites would cost $41M, not $25M.
- **The core is not special.** The first $25.2M of the plain order scores 67.2, against 67.0 for the core.
- Streets with no recorded speed limit are 9.5 miles of the list. Without them J is 66.5.

## 6. The strongest objection

**The score has not been tied to riding, and the study's own evidence points the other way.** `val_metrobike.md` found that the 1.30 rule did no better than fake networks, and that trip times fit about 7% of riders taking the calm way around. `val_city.md` found weak support for bike commuting and none for scooters.

I put that study's gradual curve (trips fall with detour to the power -0.4, detours capped at 3x) in place of the 1.30 rule:

| List | More trips than at the start | With the steeper -0.7 curve |
|---|---|---|
| Site ranking, $40M | 1.5% | 2.6% |
| Site score / cost, $40M | 5.1% | 8.6% |
| $25M core | 5.6% | 9.4% |
| Best $40M | **6.5%** | **11.0%** |
| Whole plan, $1.06B | 15.0% | 25.5% |

The order survives. The size does not: "17 more points of access" becomes about 6.5% more trips, and the set premium becomes 1.4%. That curve comes from e-bike riders near downtown. It cannot speak for people who do not ride today.

A City engineer would add a second point: **the money is concept pricing.** For example, the core lists E Stassney, Village to Teri, at $0.57M for 0.95 miles. The City's 2022 contract for Stassney, Burleson to Teri, was $7.3M for 1.34 miles (`costs_and_bond.md`). That was probably a fuller rebuild, but it is the comparison staff will reach for.

## What did not break it

- **The ratio rule on short trips.** Allowing any calm route with under 0.25 miles extra moves the start by 1.0 and the best list by 0.9.
- **The search.** A shorter run of my own landed at 69.6.
- **One nested order (claim D).** Three new searches at $40M, from a new seed and 8% more routes, beat the nested order by 0.02 points on the search half and 0.05 on the other. At $25M, a budget the study did not plan for, the order trails a fresh search by 0.09 (67.11 against 67.20). Repeating the linear program with more routes gave the same 70.08. But a real $39.997M package of mine scores 70.086 on the search half, above the published ceiling of 70.084, confirmed with my own scorer. The program misses some routes, so it is a good estimate and not a bound. The package is in `model_package_above_ceiling.csv`.

## Limits of this review

- Re-optimized worlds use the study's search code. Scores were checked against my own code first.
- Each world used one search with fewer steps than the original. In the published world it came within 0.04 points.
- Ranges cover which homes were sampled, not model error. The table in section 3 is the better guide to that.
- The road diet, walking and service road worlds and the step table were added after the first results.
- I did not test land, drainage, signals or politics.

## Reproduce

Scripts are saved as `data/outputs/packages/red_team/model_code_*.py`; they expect the scratch paths at the top of `lib.py`. Run `indep.py` for section 1, `w0.py` and `decomp.py` for 2, `worlds.py "<world>"` and `miles.py` for 3 and 4, `cls.py` for the sample, `checks*.py`, `diets.py` and `decay.py` for 5 and 6, `ceil.py` and `beat.py` for D.

Outputs in `data/outputs/packages/red_team/`: `model_independent_scores.csv`, `model_worlds.csv` (every list in every world), `model_summary.csv`, `model_decomposition.csv`, `model_fair_rivals.csv`, `model_short_unit_sample.csv`, `model_fixed_cost.csv`, `model_detour_rules.csv`, `model_gradual_response.csv`, `model_bootstrap.csv`.
