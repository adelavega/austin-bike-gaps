# What is the most N miles can unlock? Packages and a ceiling (`opt_mincut`)

> **The numbers here are from before the street data was corrected.** The method holds. For current results see [README.md](README.md).

Task: best sets of links to build at 10 to 200 miles from the 'plan' menu (unfunded Bike Plan links inside Austin,
2,343 units, 355 mi), and a number no package of that length can beat. Everything here is modeled. Nobody has
observed these trips change route.

J is the average of two shares: short commutes with a calm, direct route, and everyday trips with one. It starts at
52.4 (fold 1) once funded work is finished, and is 90.7 if the whole menu is built.

## Findings

1. **At every budget the package beats the site ranking by 6 to 10 points and the City's Scenario 3 by 8 to 15.**
   25 well-chosen miles reach J = 67.0. The site ranking gets there at about 65 miles, and to the 50-mile package's
   73.9 at about 114 miles (straight-line interpolation between tested budgets).
2. **There is almost nothing left to find in this model.** On the trips used to choose them, the packages are within
   0.01 to 0.10 points of the ceiling at every budget. A cleverer search cannot add more than that.
3. **Returns fall off fast.** 100 miles deliver 78% of what the full 355 miles would, and 200 miles deliver 97% (fold 1).
4. **The gain comes from finishing routes, often with short pieces.** Of the locked trips this menu can
   unlock, 52% (by weight) need one unit on their fewest-miles fix, and half need 0.37 miles or less. That is also the main weakness: the
   25-mile package is 123 separate pieces with a median length of 0.13 mi. See "Limits".
5. **The mile-for-mile list is not unique.** Choosing on the other half of the trips gives a 25-mile package that
   shares 62% of its miles, for 0.6 points of J. Many near-equal packages exist. Treat single links near the margin
   as interchangeable, not as verdicts.

## Results on trips not used to choose (fold 1)

| Miles | Package J | commute % | everyday % | Site ranking J | City Scenario 3 J | Random plan J (5 draws) | Lead over site ranking (95% range) |
|---|---|---|---|---|---|---|---|
| 10 | **61.7** | 64.7 | 58.6 | 55.5 | 53.7 | 53.1 (52.8 to 53.5) | +6.1 (5.0 to 7.7) |
| 25 | **67.0** | 70.3 | 63.8 | 58.6 | 56.2 | 54.3 (53.7 to 54.7) | +8.4 (7.0 to 10.0) |
| 50 | **73.9** | 76.1 | 71.8 | 64.5 | 61.8 | 56.4 (56.0 to 56.9) | +9.4 (8.2 to 10.7) |
| 75 | **78.8** | 80.0 | 77.7 | 68.8 | 64.4 | 58.9 (57.6 to 60.2) | +10.0 (8.8 to 11.3) |
| 100 | **82.3** | 82.8 | 81.7 | 72.5 | 67.1 | 61.4 (60.3 to 62.4) | +9.7 (8.6 to 10.9) |
| 150 | **86.9** | 86.7 | 87.1 | 77.7 | 73.1 | 66.7 (65.4 to 68.1) | +9.3 (8.3 to 10.3) |
| 200 | **89.4** | 88.7 | 90.1 | 82.5 | 77.6 | 72.3 (70.8 to 74.0) | +6.9 (6.2 to 7.8) |

The range comes from resampling trip start points (1,000 draws). It covers which trips were sampled, not whether the
model is right. The site's unweighted ranking does worse than the weighted one at every budget (57.1 at 25 mi,
67.9 at 100 mi).

Held-out check, percent of 2022 commutes with a calm direct route (never used to choose anything; same Census source
as the 2024 commutes, so this tests a different year, not a different kind of evidence):

| Miles | Package | Site ranking | City Scenario 3 |
|---|---|---|---|
| 10 | 65.1 | 55.7 | 53.6 |
| 25 | 70.3 | 58.8 | 56.7 |
| 50 | 75.9 | 66.5 | 64.3 |
| 75 | 79.9 | 70.0 | 66.5 |
| 100 | 83.1 | 73.4 | 69.0 |
| 150 | 86.9 | 78.1 | 74.4 |
| 200 | 89.0 | 81.4 | 77.5 |

## The ceiling

| Miles | Package J, fold 0 | Ceiling, fold 0 | Gap | Site ranking J, fold 0 | Same package J, fold 1 | Ceiling, fold 1 | Gap |
|---|---|---|---|---|---|---|---|
| 10 | 61.99 | 62.00 | 0.01 | 55.66 | 61.65 | 61.89 | 0.24 |
| 25 | 67.58 | 67.64 | 0.06 | 58.71 | 67.04 | 67.80 | 0.76 |
| 50 | 74.74 | 74.81 | 0.07 | 64.75 | 73.93 | 74.69 | 0.75 |
| 75 | 79.72 | 79.82 | 0.09 | 69.16 | 78.84 | 79.68 | 0.83 |
| 100 | 83.35 | 83.40 | 0.05 | 72.97 | 82.28 | 83.17 | 0.89 |
| 150 | 88.04 | 88.09 | 0.04 | 78.04 | 86.91 | 87.70 | 0.79 |
| 200 | 90.38 | 90.41 | 0.02 | 83.05 | 89.43 | 89.86 | 0.43 |

Compare each package with the ceiling on the same trips. The fold-0 gap is how far the search is from the best
possible. The fold-1 gap is larger because it also includes the cost of choosing on a different sample of trips.

**What the ceiling covers.** Any set of whole units from the 'plan' menu adding up to N miles or less, and any route on
the modeled street network, not only the routes this method listed. It is computed separately for each fold's trips.

**What it does not cover.**
- Links outside the menu (streets not in the Bike Plan, already funded work, or links outside Austin).
- Building part of a unit.
- A different goal, a detour rule other than 1.30, or another starting network.
- Changes to the base model, such as making big-street crossings harder.
- Whether real people would ride.

**Why it holds.** Put a price on each unit, trip by trip, so that the prices charged to all trips never exceed the
unit's cost (any excess is added to the ceiling). A trip can then be worth at most its weight minus the cheapest
total price of a route that unlocks it. Adding this up gives a limit for any package, whatever the prices are. Good
prices come from a linear program over about 60,000 listed routes. The cheapest route is then found again over all
routes, and missing routes are added until the two agree. No search was cut short in the final runs.

**Check of the key step.** For 200 trips, weighted toward the hard cases, the cheapest unlocking set was found a second way that shares no code
with the first (small integer programs plus the referee's router). All 200 matched to rounding error.

A first version of the ceiling let a rider use some small links for free when leaving and rejoining a street. It was
valid but loose (69.8 at 25 miles). The version reported here handles those cases exactly.

## What is in the packages

**25 miles (154 units).** Miles by street: Research Blvd frontage 1.9, W 6th St 1.2, Burnet Rd 1.1, Dessau Rd 1.0,
E 7th St 0.8, S 1st St 0.8, S Congress Ave 0.8, S Lamar Blvd 0.7, N Lamar Blvd 0.7, N MoPac frontage 0.6, W Gate Blvd
0.6, Brodie Ln 0.6, Metric Blvd 0.5, W 24th St 0.5, E Riverside Dr 0.5, Enfield Rd 0.5, Menchaca Rd 0.5, S MoPac
frontage 0.5, W 38th St 0.5, Convict Hill Rd 0.4, W 5th St 0.4, Old Manchaca Rd 0.4, Riata Trace Pkwy 0.4, Southwest
Pkwy 0.4, Red River St 0.4, plus 0.9 miles of short unnamed links and
7.6 miles across 48 other streets.

**50 miles (252 units)** keeps 97% of that and grows most on Research Blvd frontage (3.1), Brodie Ln (2.3), W Parmer Ln
(1.7), W Braker Ln (1.7), N MoPac frontage (1.6), E Braker Ln (1.3), W Rundberg Ln (1.3), E Stassney Ln (1.3),
Burnet Rd (1.2), Jollyville Rd (1.2), W 6th St (1.2), S 1st St (1.1), N Lamar Blvd (1.1) and W Gate Blvd (1.0).

**Core.** 66 units (9.3 mi) are in all seven packages. The largest: E 7th St, S 1st St, N MoPac frontage, S Lamar Blvd,
W 6th St, Menchaca Rd, W 5th St, Red River St, N Lamar Blvd (W 47th to W 51st), W 38th St, E 6th St, E Cesar Chavez St.

About 24% of the 25- and 50-mile packages is on TxDOT-maintained or TxDOT-designated road (site ranking: 19%), so the
City could not build it alone. Every link and its length is in `data/outputs/packages/opt_mincut/`.

## Against the site's ranking

Share of each package's miles by site rank:

| Miles | Unranked by the site | Ranked 1-100 | 101-400 | 401 and lower | Shared with the site's own pick at that budget |
|---|---|---|---|---|---|
| 10 | 19% | 30% | 41% | 11% | 16% |
| 25 | 18% | 21% | 41% | 20% | 25% |
| 50 | 17% | 24% | 37% | 22% | 45% |
| 75 | 17% | 19% | 35% | 29% | 50% |
| 100 | 16% | 17% | 34% | 33% | 55% |
| 150 | 18% | 13% | 31% | 39% | 63% |
| 200 | 18% | 10% | 27% | 46% | 75% |

**What the ranking misses**
- Frontage roads. The site excludes them by design. Research Blvd, MoPac, I-35 and Loop 360 frontage and unnamed
  links are about 17% of the 25-mile package.
- Links with a low rank that finish a route: Convict Hill Rd (US 290 to Shadowridge Run, rank 1,059), Southwest Pkwy
  near Mission Oaks Blvd (859), RM 2222 (Dry Creek Dr to Northland Dr, 896), Old Manchaca Rd (Menchaca Rd to Drew Ln,
  679), Jones Rd (1,238).

**What the ranking wastes**
- Built alone, the site's top 25 miles contain 1.9 miles that can be dropped without losing one commute or everyday trip. The figure is
  3.9 of 50 and 5.9 of 100. For these packages it is zero at each of those budgets.
- That dead mileage is only part of the shortfall. The rest is links that unlock few trips per mile. The site's top 50
  miles include these miles that the 50-mile package leaves out: N Ranch Rd 620 (2.4), Pond Springs Rd (1.3), Great
  Hills Trl (1.2), Montopolis Dr (0.9), W Anderson Ln (0.8) and Morado Cir (0.7). They may be good projects for reasons
  J does not count.

This is not a fair fight in one respect: the site scores links one at a time and for more goals than J. It was not
built to maximize J.

## Stability

| Miles | Share of this package kept in the next budget up | Fold-0 vs fold-1 package, shared miles | J lost on fold 1 by choosing on fold 0 |
|---|---|---|---|
| 10 | 99% | 81% | 0.23 |
| 25 | 97% | 62% | 0.57 |
| 50 | 98% | 82% | 0.69 |
| 75 | 98% | 86% | 0.78 |
| 100 | 99% | 86% | 0.84 |
| 150 | 99% | 89% | 0.75 |
| 200 |  | 92% | 0.43 |

Packages nest well, so building the 25-mile package first costs little if more money comes later. The choice between
folds is least stable at 25 miles.

## Limits

- **Counting only miles flatters short pieces.** If every separate piece were billed as at least 0.25 mi, the 25-mile
  package would be billed as 40 miles and the site's as 26. At equal billed miles the package still leads by about 5
  points (67.0 against about 62, interpolated), not 8. At 50 miles the same rule gives 68 against 52, and a lead of
  about 7 points. The package was not re-optimized for that rule. Real costs per project would change the list.
- Crossing a big street at any corner is allowed. Some gains, above all near frontage roads, may need a signal or
  crossing that is not priced here.
- 'Calm once built' takes the Bike Plan's design at face value, including on frontage roads.
- The everyday trips come from a gravity model, not from counts.
- The 'any' menu (streets outside the plan) was not run.

What would change this: a crossing rule or per-project costs that remove many of the short links, or evidence that
riders do not follow the 1.30 rule. Either would need a new run; the method would stay the same.

## How it works

1. Shrink the network to calm connectors plus units a rider pays to enter (68,544 nodes).
2. For each locked trip find the cheapest unlocking set at given unit prices (exact, 15 to 20 s for 23,000 trips).
3. With one fixed route per trip, "trips minus price x miles" is a minimum cut, as first proposed. With several routes
   per trip it becomes the linear program above, which was used instead because it also gives the ceiling.
4. Turn its nearly whole-number answer into a real package by simulated annealing, re-route trips around the result,
   and repeat. Then try the 25 closest swaps per budget with the referee's router.

The test and comparisons were written down before any package was scored on fold 1 or on 2022 commutes. The packages
were fixed on fold 0 before fold 1 was optimized for the ceiling and the stability check.

## Reproduce

```bash
.venv/bin/python -m atx_bike.packages.opt_mincut plan          # packages, ceilings, report (about 2 hours, 2 threads)
.venv/bin/python -m atx_bike.packages.opt_mincut plan resume   # reuse routes already found
.venv/bin/python -m atx_bike.packages.opt_mincut plan report   # scores and facts only
.venv/bin/python -m atx_bike.packages.opt_mincut plan check    # independent test of the cheapest-route step
```

Outputs in `data/outputs/packages/opt_mincut/`: `packages.json`, `results_plan.json` (both folds, ceilings),
`scores_plan.csv`, `streets_plan.csv`, `facts_plan.json`. A run from scratch may swap a few near-equal links, because
the reported run started from routes found in earlier tests. The ceilings do not depend on that beyond about 0.05
points.
