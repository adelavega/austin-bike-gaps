# Crossings: are points cheaper than miles?

> **The numbers here are from before the street data was corrected.** The method holds. For current results see [README.md](README.md).

December 26, 2026. Modeled results, not counts of real riders. Code: `src/atx_bike/packages/crossings.py`.

## The answer

**No. A crossings-only package would do very little for bike access in Austin.** The idea came from a large gap in the calm-island figures. That gap is mostly an artifact of how the strict rule was written.

1. **Honest crossings cost the published numbers about 2 points.** Commutes with a calm direct route fall from 40.7% to 38.4% today, from 51.9% to 49.9% with the pipeline, and from 91.8% to 90.2% with the full plan. The site's headline survives.
2. **The best 100 crossings add 1.0 point.** The best 25 add 0.64 (95% interval 0.51 to 0.79), and every realistic crossing in the city, 2,369 of them, adds 1.2. Among rules that block only the act of crossing, none I tested puts the ceiling above 3.7 points.
3. **For the same money, lanes do far more.** At $300,000 a crossing, 25 crossings cost $7.5M. (Corrected after review: the City's 2026 estimate is about $575,000 a beacon, so 25 cost about $14.4M and the case for lanes is stronger. The $7.5M comparisons below are kept as first run.) The same money buys about 12.5 miles of quick-build protected lane, which adds 3.6 points in the site's own ranking order.
4. **Crossings pay better once miles are built.** After the first 100 miles of the site ranking, the best 25 crossings add 1.2 points, about what 11 more miles add at that stage. They belong inside a lane package, not in place of one.
5. **The best crossings for access are not the injury locations.** Seven of the top 100 have had a serious injury or death of someone walking, biking or on a scooter since 2021. A random 100 would have about 4 (range 1 to 8). Fixing all 99 such crossings on the menu adds 0.07 points of access.

"Points" means J: the average of the share of short commutes and the share of everyday trips that have a calm route under 1.30 times the direct one. Packages were chosen on one half of the trips. Gains are reported on the other half.

## The published numbers with honest crossings

| Share of trips with a calm direct route | Cross anywhere (site) | Honest rule | Range across rule versions | With crossings on the plan's own streets |
|---|---|---|---|---|
| Commute, today | 40.7% | **38.4%** | 37.0 to 39.3 | |
| Commute, pipeline | 51.9% | **49.9%** | 48.1 to 50.7 | |
| Commute, full plan | 91.8% | **90.2%** | 88.3 to 91.1 | 91.0% |
| Everyday, today | 40.1% | **38.3%** | 37.0 to 39.3 | |
| Everyday, pipeline | 53.2% | **51.5%** | 49.7 to 52.6 | |
| Everyday, full plan | 92.0% | **89.6%** | 87.1 to 91.7 | 91.4% |

- The site publishes 40.8, 52.2 and 90.8 for commutes. This model starts from 40.7, 51.9 and 91.8, so read the differences, not the levels.
- About 6% of the trips counted as calm today depend on the lenient crossing rule. For the pipeline it is 4%, and for the full plan 2%.
- The range covers posted speeds 5 mph higher or lower, one lane more or fewer, a looser reading of refuge islands, and letting riders leave a bikeway on either side.
- The full-plan row assumes lanes are built but no crossing is improved. If each project also fixed the corners on its own street, nearly all of the loss disappears.
- The site ranking keeps its value: its first 25 miles add 6.0 points with honest crossings, against 6.2 without. At 100 miles it is 19.0 against 20.2.

## Why the island figure exaggerated the problem

The largest calm island falls from 65% of residents to 29% under the repo's strict rule. I reproduced both (65.2% and 28.5%), then changed one thing at a time:

| Rule, today's network | Residents in the largest island | Commutes with a calm route |
|---|---|---|
| Cross anywhere | 65.2% | 40.7% |
| Repo strict rule: delete calm blocks that touch the corner | 28.5% | 23.0% |
| Same definition of a big street, but block only the act of crossing it | 56.9% | 36.6% |
| Published crossing standard, block only the crossing (main case) | 57.6% | 38.4% |

- **The rule deleted blocks, not crossings.** It removed every calm block touching an unsignalized corner on a stressful street, even for riders who never cross there. That accounts for about three quarters of the drop.
- **Island size is all or nothing.** Cutting one link can drop a whole neighborhood out of the largest island, though trips inside that neighborhood are unaffected.
- **Most blocked trips fail for another reason.** They have no calm way to go along a street. Crossings cannot fix that, so crossings alone can never beat the cross-anywhere figure.

## The crossing rule

A crossing without a signal counts as calm when it rates stress level 1 or 2 (LTS) in the Mineta tables (Mekuria, Furth and Nixon 2012). Lanes are counted across the whole street.

| Speed limit | Up to 3 lanes | 4 to 5 lanes | 6 or more |
|---|---|---|---|
| 25 mph or less | 1 (1) | 2 (1) | 4 (2) |
| 30 mph | 1 (1) | 2 (2) | 4 (3) |
| 35 mph | 2 (2) | 3 (3) | 4 (4) |
| 40 mph or more | 3 (3) | 4 (4) | 4 (4) |

Values in parentheses apply with a refuge at least 6 feet wide.

**How well this is sourced.** I could not open the report: its host is blocked in this session. The no-refuge values come from search extracts of the [report](https://transweb.sjsu.edu/sites/default/files/1005-low-stress-bicycling-network-connectivity.pdf) (Table 7). The refuge values come from extracts of [Montgomery County's adaptation](https://montgomeryplanning.org/wp-content/uploads/2017/11/Appendix-D.pdf), not the original Table 8. Check Table 8 before publishing.

**A refuge island alone almost never makes a crossing calm.** In this table it changes the outcome only on streets of 25 mph or less with six or more lanes. Lowering a four- or five-lane street from 35 to 30 mph would do it. That applies to 44 of the top 100 crossings.

How it is applied:

- **Movement, not deletion.** Each corner on a hard-to-cross street is split into its sides. A rider can turn or pass on their own side. Changing sides needs a signal, a pedestrian hybrid beacon, an all-way stop, or a built crossing.
- **Bikeways.** Riding through a finished bikeway's own corners is free. Riders stay on the side where they joined. This is the version that makes crossings matter most. If riders may leave on either side, the best 25 crossings add 0.37 instead of 0.64.
- **Divided streets.** The two roadways are paired, their lanes are added, and they count as one crossing.
- **Signals.** A corner within 30 m of a working signal or beacon is fine. Signals in design or construction count from the pipeline on.
- **Bridges and tunnels.** They share no corner with the street they pass, so they are never blocked.
- **T-intersections.** They need a crossing only to reach a bikeway on the far side.
- **Check.** With every corner open, all trip distances equal the base model's exactly.

There are 9,548 blocked crossings in the region and 5,567 in Austin. The menu is the 2,369 that are at least 300 feet from a signal, not on a highway frontage road, and not above 50 mph.

## Best crossings, with no new lanes

| Crossings added | Gain, pipeline start | Gain, today start | Cost at $300,000 each (nearly double at $575,000) |
|---|---|---|---|
| 5 | 0.33 | not run | $1.5M |
| 25 | 0.64 | 0.80 | $7.5M |
| 50 | 0.81 | 1.09 | $15M |
| 100 | 1.02 | 1.29 | $30M |
| 200 (173 and 147 were useful) | 1.14 | 1.38 | $52M and $44M |
| 100 at random | 0.04 to 0.12 | 0.04 to 0.11 | $30M |

- From the pipeline start, the best 25 unlock about 550 commutes (of 69,470) and 4,700 modeled everyday trips (of 819,107).
- Packages were chosen as sets, so pairs that only work together are counted.
- The picks also hold on commute years never used to choose them: the best 25 add 0.75 points of 2019 commutes and 0.80 of 2022 commutes, against 0.80 for 2024.

The five that matter most from the pipeline start: N Lamar at San Gabriel, W Anderson at Tisdale, W Oltorf at Wilson, West Gate at Brisbane, and Frate Barker at Jim Thorpe. The top one is worth 0.10 points. The full list is `data/outputs/packages/crossings/top_crossings.csv`.

## Break-even

| Package, pipeline start | Miles of site ranking with the same gain | Each crossing equals | Gain from quick-build lanes for the same money ($0.6M a mile) | Gain from arterial side path for the same money ($4.7M a mile) |
|---|---|---|---|---|
| Best 25 (0.64) | 0.4 miles | 85 feet | 3.6 | 1.3 |
| Best 50 (0.81) | 0.6 miles | 67 feet | 6.0 | 1.7 |
| Best 100 (1.02) | 1.2 miles | 63 feet | 11.9 | 2.5 |

- The site's first miles are unusually productive. At its slower rate between 25 and 50 miles, each of the best 25 crossings equals about 580 feet. On that basis crossings win only if lanes cost more than about $2.7M a mile.
- From today's network, the best 25 (0.80) beat the same money spent on $4.7M-a-mile side paths (0.62). That is the only case where crossings came out ahead.
- Before scoring, I set this test: crossings had to beat miles per dollar at $7.5M or more, from the pipeline start. They failed. I planned to compare against optimized miles too, but did not run that, because the site ranking already wins and better-chosen miles would only widen the gap.

**After lanes are built:**

| Site ranking already built | Best 25 crossings add | Best 100 add |
|---|---|---|
| 0 miles | 0.64 | 1.02 |
| 25 miles | 0.64 | 1.15 |
| 100 miles | 1.21 | 1.82 |
| 200 miles | 1.21 | 1.76 |

At 100 miles, 25 crossings and 12.5 quick-build miles cost the same and add about the same (1.2 and 1.3). Twelve of those 25 crossings are also in the best 25 for the pipeline start.

## Injuries, bus stops and money

| Set | Crossings | With a serious injury or death within 45 m | With a bus stop within 75 m |
|---|---|---|---|
| Whole menu | 2,369 | 99 (4%) | 502 (21%) |
| Menu, streets on both sides | 689 | 48 (7%) | 183 (27%) |
| Best 25 | 25 | 1 (4%) | 7 (28%) |
| Best 100 | 100 | 7 (7%) | 37 (37%) |

- Only 3 of the best 100 have both an injury record and a bus stop.
- The case for injury locations is safety. This model does not measure that, and nothing here argues against fixing them.
- The City listed $15M of 2020 Vision Zero bond money as not yet obligated in September 2026 (`research/costs_and_bond.md`). That would cover 50 beacons, worth about 0.8 points. The same file warns that "not obligated" does not mean available.

## A lead worth following: short offsets, not crossings

Many side streets meet a big street a few yards apart. The base model blocks those trips because the rider must travel a few feet along the big street. I let a project include up to 75 m (250 feet) of side path between offset corners, at $4.7M a mile, plus a beacon where one is needed.

- $7.5M buys 58 such fixes: 1.3 miles of path and only 3 new crossings. They add 2.9 points, about 4.5 times the best 25 crossings.
- That is still less than quick-build lanes for the same money (3.6), but more than side paths in the site's order (1.3).
- **One of them is a map artifact.** At W 6th and Blanco there is already a signal, but the two sides of Blanco are mapped a few feet apart, so the model says nobody can cross. That one spot hides about 700 commutes (0.5 points).
- Counting offsets of 10 m or less as passable raises today's commute share by 0.8 to 0.9 points, to 41.7% on the site's rule and 39.2% on the honest rule.
- I looked at the raw street data for 14 of these fixes but did not hand-check the list. Treat it as a lead.

## Hand-check

I compared 70 different crossings with the raw OpenStreetMap, City signal and City street records: two random draws of 25 (18 with streets on both sides, 7 with one) and the best 25, less 5 repeats.

- **Wrong or disputed rating: 3 of 70 (4%, 95% interval 1% to 12%).** S Pleasant Valley at a bike path (3 lanes or 4), Staked Plains Dr (the City says 40 mph, OpenStreetMap says 30), and Barbara Jordan Blvd (45 mph looks borrowed from the I-35 frontage road).
- **Missed signal or all-way stop: 0 of 70.**
- The first draw also exposed a speed-smoothing error and a wrong street name. I fixed both and rebuilt before producing any result here. The second draw was made after the fix.
- Two of the best 25, W Oltorf at Wilson and Airport at E 46th, are about 400 feet from an existing signal. A path to that signal may be the better project.
- City and OpenStreetMap data, used separately, agree on whether a street is a barrier for 92% of street pieces and 98% of street length.

This checks records against records. Nobody visited these corners or looked at imagery.

## Problems found in shared code

- `network/builder.py` treats any OpenStreetMap crossing with a `crossing:signals` tag as signalized, including those tagged `no`. Of 10,237 corners flagged as signalized, 3,974 are flagged only for that reason. This makes the repo's strict rule slightly too easy. The base package model does not use the flag.
- `graphs.py` applies the strict rule by deleting blocks, as described above. The 29% figure should not be quoted as the effect of unsafe crossings.
- Offset corners are blocked in the base network. Package optimizers may pick tiny units for this reason (one ranked piece of N Lamar is 25 feet long).

## Limits

- The rule uses posted speed and lanes only. It ignores traffic volume, sight lines, hills and turning traffic. A busy two-lane 35 mph street counts as easy to cross.
- The model allows crossing at the nearest signal at no cost, and assumes signals feel safe.
- 4% of residents are assigned to a blocked corner. Their trips may start on any side of it, which is generous.
- Everyday trips come from a model, not a survey.
- The intervals cover trip sampling only, not the rule or the street data.
- Costs are City planning figures, mostly in 2023 dollars.

**What would change my mind:** evidence that people avoid signalized corners or two-lane 35 mph streets, or observed trips that stop at big streets even where a signal is close.

## Files and how to reproduce

`.venv/bin/python -m atx_bike.packages.crossings [headline] [packages] [lanes] [table] [spots]` (all steps take about an hour on 2 threads). To score any mix of street units and crossings together, use `score_mix(load_honest(), units, crossings, start="pipeline")`.

Outputs are in `data/outputs/packages/crossings/`:

- `top_crossings.csv`: 195 crossings with location, speed, lanes, trips unlocked, injuries, bus stops and nearest signal
- `headline_by_rule.csv`: every rule version
- `opt_mineta.csv` and `.json`: the packages
- `lane_curves.csv`, `break_even.csv`, `crossings_after_lanes.csv`: comparisons with miles
- `overlap.csv`: injuries and bus stops
- `opt_spots.csv`, `spots_top.csv`, `micro_offsets.csv`: the offset-corner lead
